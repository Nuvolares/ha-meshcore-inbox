"""MeshCore Messenger: keeps the messages your MeshCore radio receives, counts the unread ones and serves a message center card.

Works on top of the MeshCore integration (meshcore-dev/meshcore-ha), which talks to the radio.
This integration listens to its ``meshcore_message`` events and stores every conversation in
.storage/meshcore_messenger, so the history survives restarts.

Entities: sensor.meshcore_messenger_unread_messages (number of new messages),
switch.meshcore_messenger_remote_control and sensor.meshcore_messenger_remote_control_status.
Remote control: allowed people control chosen device types by direct message (see remote.py).
Services: meshcore_messenger.mark_read, meshcore_messenger.clear_conversation.
Cards (served by this integration): custom:meshcore-messenger-card (notification tile)
and custom:meshcore-messenger-center-card (button that opens the message center).
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers import llm
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_AUTO_ADD,
    CONF_KEEP,
    CONF_MESHCORE_ENTRY,
    CONF_NOTIFY,
    CONF_PROTECT_FIRMWARE,
    DEFAULT_AUTO_ADD,
    DEFAULT_PROTECT_FIRMWARE,
    DEFAULT_KEEP,
    DOMAIN,
    EVENT_CHANGED,
    EVENT_DELIVERY,
    EVENT_MESSAGE,
    FRONTEND_FILE,
    FRONTEND_URL,
    ISSUE_CONTACTS,
    MESHCORE_DOMAIN,
    OLD_STORAGE_KEY,
    PLATFORMS,
    STORAGE_KEY,
    STORAGE_VERSION,
    VERSION,
)
from .contacts import all_contacts, coordinator_for, prefix_of, unsaved_people
from .inbox import NOTIFY_PRIVATE, Inbox
from .radio import RadioError, contact_capacity, firmware_update_entity, keep_firmware_update_off
from .remote_control import RemoteAPI, RemoteControl
from .websocket import async_register_websocket, save_contact

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
SIGNAL_UPDATE = f"{DOMAIN}_update"
SAVE_DELAY = 5
SAVE_PEOPLE_EVERY = timedelta(minutes=1)
CHECK_RADIO_EVERY = timedelta(minutes=15)
FIRST_CHECK_DELAY = 60  # seconds: give the MeshCore integration time to connect


class InboxController:
    """The inbox of one config entry plus its storage."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.inbox = Inbox()
        self.revision = 0
        self._tried: set[str] = set()
        self._saving = False
        self.contacts: dict[str, Any] = {"saved": None, "max": None, "percent": None, "state": "unknown"}
        self._max_contacts: int | None = None
        self.remote = RemoteControl(hass, entry.data.get(CONF_MESHCORE_ENTRY), dict(entry.options))
        self.remote.on_change = lambda: async_dispatcher_send(hass, SIGNAL_UPDATE)

    @property
    def meshcore_entry_id(self) -> str | None:
        return self.entry.data.get(CONF_MESHCORE_ENTRY)

    async def async_load(self) -> None:
        data = await self.store.async_load()
        if data is None:
            data = await self._take_over_old_inbox()
        opts = self.entry.options
        self.inbox = Inbox.from_dict(
            data, keep=int(opts.get(CONF_KEEP, DEFAULT_KEEP)), notify=opts.get(CONF_NOTIFY, NOTIFY_PRIVATE)
        )

    async def _take_over_old_inbox(self) -> dict[str, Any] | None:
        """Version 0.4 and older were called MeshCore Inbox: carry their stored conversations over once."""
        old = Store(self.hass, STORAGE_VERSION, OLD_STORAGE_KEY)
        data = await old.async_load()
        if data:
            await self.store.async_save(data)
            await old.async_remove()
            _LOGGER.info("Took over %s conversations from MeshCore Inbox", len(data.get("conversations") or {}))
        return data

    @callback
    def changed(self) -> None:
        """Save soon, refresh the sensor and tell open message centers to reload."""
        self.revision += 1
        self.store.async_delay_save(self.inbox.to_dict, SAVE_DELAY)
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)
        self.hass.bus.async_fire(EVENT_CHANGED, {"revision": self.revision})

    def _ours(self, event: Event) -> bool:
        want = self.meshcore_entry_id
        return not want or event.data.get("entry_id") in (None, want)

    @callback
    def handle_message(self, event: Event) -> None:
        if not self._ours(event):
            return
        if self.inbox.add_event(dict(event.data), time.time()) is not None:
            self.changed()
        self.remote.handle(dict(event.data))

    @callback
    def handle_delivery(self, event: Event) -> None:
        if not self._ours(event) or not event.data.get("outgoing"):
            return
        if self.inbox.update_delivery(dict(event.data)):
            self.changed()

    async def async_save_people(self, _now: Any = None) -> None:
        """Save people the radio heard on the radio, so their direct messages can be read.

        Each person is tried once per start: a radio whose contact table is full refuses, and
        retrying every minute would only fill the log.
        """
        if self._saving:
            return
        coordinator = coordinator_for(self.hass, self.meshcore_entry_id)
        if coordinator is None or not getattr(getattr(coordinator, "api", None), "connected", False):
            return
        if self.contacts.get("state") in ("nearly_full", "full"):
            return  # keep room for the people you write to; a repair tells you
        self._saving = True
        try:
            for contact in unsaved_people(all_contacts(coordinator), self._tried):
                prefix = prefix_of(contact)
                self._tried.add(prefix)
                err = await save_contact(self.hass, prefix)
                name = contact.get("adv_name") or prefix
                if err:
                    _LOGGER.warning("Could not add %s to the radio: %s", name, err)
                else:
                    _LOGGER.info("Added %s to the radio, so you can message each other", name)
        finally:
            self._saving = False


    async def async_check_radio(self, _now: Any = None) -> None:
        """The safeguards: keep a custom firmware build from being replaced, watch the contact list."""
        self.guard_firmware()
        coordinator = coordinator_for(self.hass, self.meshcore_entry_id)
        if coordinator is None or not getattr(getattr(coordinator, "api", None), "connected", False):
            return
        try:
            state = await contact_capacity(self.hass, self._max_contacts)
        except RadioError as ex:
            _LOGGER.debug("Contact check skipped: %s", ex)
            return
        self._max_contacts = state["max"] or self._max_contacts
        if state != self.contacts:
            self.contacts = state
            async_dispatcher_send(self.hass, SIGNAL_UPDATE)
        self.update_contacts_issue()

    @callback
    def update_contacts_issue(self) -> None:
        from homeassistant.helpers import issue_registry as ir

        state = self.contacts
        if state.get("state") in ("nearly_full", "full"):
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_CONTACTS,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_CONTACTS,
                translation_placeholders={
                    "saved": str(state["saved"]),
                    "max": str(state["max"]),
                    "percent": str(state["percent"]),
                },
            )
        elif state.get("state") == "ok":
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_CONTACTS)

    @callback
    def guard_firmware(self, _event: Any = None) -> None:
        """With "keep the radio's firmware update off": turn the update entity off whenever it is on."""
        if not self.entry.options.get(CONF_PROTECT_FIRMWARE, DEFAULT_PROTECT_FIRMWARE):
            return
        entity_id = keep_firmware_update_off(self.hass, self.meshcore_entry_id)
        if entity_id is None:
            return
        _LOGGER.warning("Turned %s off: your radio runs a custom firmware build", entity_id)
        self.hass.async_create_task(
            self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "notification_id": f"{DOMAIN}_firmware",
                    "title": "MeshCore firmware update kept off",
                    "message": (
                        f"{entity_id} was turned on and has been turned off again. Your radio runs a custom "
                        "firmware build; installing the stock firmware from Home Assistant would replace it. "
                        "To allow it, turn off \"Keep the radio's firmware update off\" in "
                        "MeshCore Messenger > Configure > Inbox."
                    ),
                },
            )
        )


def get_controller(hass: HomeAssistant) -> InboxController:
    ctl = hass.data.get(DOMAIN)
    if ctl is None:
        raise ServiceValidationError("MeshCore Messenger is not set up")
    return ctl


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the cards, register the websocket API and the services (once per HA start)."""
    path = Path(__file__).parent / "frontend" / FRONTEND_FILE
    await hass.http.async_register_static_paths([StaticPathConfig(FRONTEND_URL, str(path), False)])
    add_extra_js_url(hass, f"{FRONTEND_URL}?v={VERSION}")
    async_register_websocket(hass)
    # The assistant tool set must exist before conversation agents load their settings.
    try:
        llm.async_register_api(hass, RemoteAPI(hass))
    except Exception as ex:  # noqa: BLE001 - already registered after a reload
        _LOGGER.debug("Remote control tools not registered: %s", ex)

    async def mark_read(call: ServiceCall) -> None:
        ctl = get_controller(hass)
        if ctl.inbox.mark_read(call.data.get("conversation")):
            ctl.changed()

    async def clear_conversation(call: ServiceCall) -> None:
        ctl = get_controller(hass)
        if ctl.inbox.remove(call.data["conversation"]):
            ctl.changed()

    hass.services.async_register(
        DOMAIN, "mark_read", mark_read, vol.Schema({vol.Optional("conversation"): cv.string})
    )
    hass.services.async_register(
        DOMAIN, "clear_conversation", clear_conversation, vol.Schema({vol.Required("conversation"): cv.string})
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ctl = InboxController(hass, entry)
    await ctl.async_load()
    hass.data[DOMAIN] = ctl
    entry.async_on_unload(hass.bus.async_listen(EVENT_MESSAGE, ctl.handle_message))
    entry.async_on_unload(hass.bus.async_listen(EVENT_DELIVERY, ctl.handle_delivery))
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    if entry.options.get(CONF_AUTO_ADD, DEFAULT_AUTO_ADD):
        entry.async_on_unload(async_track_time_interval(hass, ctl.async_save_people, SAVE_PEOPLE_EVERY))
        entry.async_create_background_task(hass, ctl.async_save_people(), f"{DOMAIN}_save_people")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    ctl.remote.update_issue()
    _start_safeguards(hass, entry, ctl)
    return True


def _start_safeguards(hass: HomeAssistant, entry: ConfigEntry, ctl: InboxController) -> None:
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers.event import async_call_later

    ctl.guard_firmware()
    entity_id = firmware_update_entity(hass, ctl.meshcore_entry_id)

    @callback
    def registry_changed(event: Event) -> None:
        if event.data.get("entity_id") == entity_id or event.data.get("action") == "create":
            ctl.guard_firmware()

    entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, registry_changed))
    entry.async_on_unload(async_track_time_interval(hass, ctl.async_check_radio, CHECK_RADIO_EVERY))
    entry.async_on_unload(
        async_call_later(
            hass,
            FIRST_CHECK_DELAY,
            lambda _now: entry.async_create_background_task(hass, ctl.async_check_radio(), f"{DOMAIN}_check_radio"),
        )
    )


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    ctl: InboxController | None = hass.data.get(DOMAIN)
    if ok and ctl is not None:
        await ctl.store.async_save(ctl.inbox.to_dict())
        hass.data.pop(DOMAIN, None)
        from homeassistant.helpers import issue_registry as ir

        from .const import ISSUE_REMOTE_AGENT

        ir.async_delete_issue(hass, DOMAIN, ISSUE_REMOTE_AGENT)
        ir.async_delete_issue(hass, DOMAIN, ISSUE_CONTACTS)
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Deleting the integration also deletes the stored messages."""
    await Store(hass, STORAGE_VERSION, STORAGE_KEY).async_remove()


def public_state(ctl: InboxController) -> dict[str, Any]:
    """What the message center card loads."""
    radio_name = None
    coordinator = (ctl.hass.data.get(MESHCORE_DOMAIN) or {}).get(ctl.meshcore_entry_id or "")
    if coordinator is not None:
        api = getattr(coordinator, "api", None)
        radio_name = getattr(api, "node_name", None) or getattr(coordinator, "name", None)
    return {
        "revision": ctl.revision,
        "meshcore_entry_id": ctl.meshcore_entry_id,
        "radio_name": radio_name if isinstance(radio_name, str) else None,
        "notify": ctl.inbox.notify,
        "contacts": ctl.contacts,
        "conversations": ctl.inbox.summaries(),
    }
