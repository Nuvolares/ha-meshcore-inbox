"""The unread messages sensor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, VERSION

NOTIFY_TEXT = {
    "all": "Direct messages and every group",
    "private": "Direct messages and every group except Public",
    "none": "Direct messages only",
}


def device_info(entry: ConfigEntry) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="MeshCore Messenger",
        manufacturer="Nuvolares",
        model="Message inbox",
        sw_version=VERSION,
        entry_type=DeviceEntryType.SERVICE,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    ctl = hass.data[DOMAIN]
    async_add_entities([UnreadMessagesSensor(ctl, entry), RemoteStatusSensor(ctl, entry), RadioContactsSensor(ctl, entry)])


class UnreadMessagesSensor(SensorEntity):
    """Number of new messages. Its attributes describe them for cards and automations."""

    _attr_has_entity_name = True
    _attr_translation_key = "unread_messages"
    _attr_icon = "mdi:message-badge-outline"
    _attr_native_unit_of_measurement = "messages"
    _attr_should_poll = False

    def __init__(self, ctl, entry: ConfigEntry) -> None:
        self._ctl = ctl
        self._attr_unique_id = f"{entry.entry_id}_unread"
        self._attr_device_info = device_info(entry)
        self.entity_id = "sensor.meshcore_messenger_unread_messages"

    async def async_added_to_hass(self) -> None:
        from . import SIGNAL_UPDATE

        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> int:
        return self._ctl.inbox.total_unread()

    @property
    def icon(self) -> str:
        return "mdi:message-badge" if self.native_value else "mdi:message-outline"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        inbox = self._ctl.inbox
        newest = inbox.newest_unread()
        unread = [
            {"conversation": s["key"], "name": s.get("name") or s["key"], "type": s["type"], "unread": s["unread"]}
            for s in inbox.summaries()
            if s["unread"] and s["notifies"]
        ]
        return {
            "conversations_with_new_messages": unread[:10],
            "latest_from": (newest or {}).get("from") or (newest or {}).get("conversation_name"),
            "latest_conversation": (newest or {}).get("conversation_name"),
            "latest_text": ((newest or {}).get("text") or "")[:160] or None,
            "notifies_for": NOTIFY_TEXT.get(inbox.notify, inbox.notify),
            "stored_conversations": len(inbox.conversations),
            "revision": self._ctl.revision,
        }


class RemoteStatusSensor(SensorEntity):
    """Whether remote control over direct messages is off, ready, or needs attention, and why."""

    _attr_has_entity_name = True
    _attr_translation_key = "remote_control_status"
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["off", "ready", "needs_attention"]

    def __init__(self, ctl, entry: ConfigEntry) -> None:
        self._ctl = ctl
        self._attr_unique_id = f"{entry.entry_id}_remote_status"
        self._attr_device_info = device_info(entry)
        self.entity_id = "sensor.meshcore_messenger_remote_control_status"

    async def async_added_to_hass(self) -> None:
        from . import SIGNAL_UPDATE

        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        remote = self._ctl.remote
        if not remote.settings.enabled:
            return "off"
        return "needs_attention" if remote.problem() else "ready"

    @property
    def icon(self) -> str:
        return {"off": "mdi:remote-off", "ready": "mdi:remote", "needs_attention": "mdi:alert-circle-outline"}[self.native_value]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        remote = self._ctl.remote
        s = remote.settings
        names = remote.names()
        return {
            "problem": remote.problem(),
            "allowed_people": [names.get(p, p[:6]) for p in s.users],
            "device_types": s.domains,
            "assistant": s.agent,
            "command": s.prefix,
            "session_minutes": s.session_minutes,
            "confirm_within_seconds": s.confirm_seconds,
            "requests_per_hour": s.hourly_limit,
            "last_event": remote.last_event,
        }


class RadioContactsSensor(SensorEntity):
    """How many contacts are saved on the radio, and how many it can hold."""

    _attr_has_entity_name = True
    _attr_translation_key = "radio_contacts"
    _attr_icon = "mdi:card-account-details-outline"
    _attr_native_unit_of_measurement = "contacts"
    _attr_should_poll = False

    def __init__(self, ctl, entry: ConfigEntry) -> None:
        self._ctl = ctl
        self._attr_unique_id = f"{entry.entry_id}_radio_contacts"
        self._attr_device_info = device_info(entry)
        self.entity_id = "sensor.meshcore_messenger_radio_contacts"

    async def async_added_to_hass(self) -> None:
        from . import SIGNAL_UPDATE

        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self.async_write_ha_state))

    @property
    def native_value(self) -> int | None:
        return self._ctl.contacts.get("saved")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self._ctl.contacts
        return {"capacity": c.get("max"), "used_percent": c.get("percent"), "status": c.get("state")}
