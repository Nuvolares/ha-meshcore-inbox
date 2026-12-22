"""The remote control on/off switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_REMOTE_ENABLED, DOMAIN
from .sensor import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([RemoteControlSwitch(entry)])


class RemoteControlSwitch(SwitchEntity):
    """On: allowed people can control the home by direct message. The rest is in the integration's settings."""

    _attr_has_entity_name = True
    _attr_translation_key = "remote_control"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_remote_control"
        self._attr_device_info = device_info(entry)
        self.entity_id = f"switch.{DOMAIN}_remote_control"

    @property
    def is_on(self) -> bool:
        return bool(self._entry.options.get(CONF_REMOTE_ENABLED, False))

    @property
    def icon(self) -> str:
        return "mdi:remote" if self.is_on else "mdi:remote-off"

    async def _set(self, on: bool) -> None:
        # Saving the option reloads the integration, which applies it.
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_REMOTE_ENABLED: on})

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
