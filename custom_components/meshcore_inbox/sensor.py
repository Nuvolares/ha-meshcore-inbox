"""The unread messages sensor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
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


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([UnreadMessagesSensor(hass.data[DOMAIN], entry)])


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
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="MeshCore Inbox",
            manufacturer="Nuvolares",
            model="Message inbox",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
        )
        self.entity_id = "sensor.meshcore_inbox_unread_messages"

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
