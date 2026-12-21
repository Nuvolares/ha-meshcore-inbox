"""Config and options flow for MeshCore Inbox."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_AUTO_ADD,
    CONF_KEEP,
    CONF_MESHCORE_ENTRY,
    CONF_NOTIFY,
    DEFAULT_AUTO_ADD,
    DEFAULT_KEEP,
    DOMAIN,
    MESHCORE_DOMAIN,
)
from .inbox import NOTIFY_CHOICES, NOTIFY_PRIVATE


def _options(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_NOTIFY: user_input[CONF_NOTIFY],
        CONF_KEEP: int(user_input[CONF_KEEP]),
        CONF_AUTO_ADD: bool(user_input.get(CONF_AUTO_ADD, DEFAULT_AUTO_ADD)),
    }


def _options_schema(current: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NOTIFY, default=current.get(CONF_NOTIFY, NOTIFY_PRIVATE)): SelectSelector(
                SelectSelectorConfig(options=list(NOTIFY_CHOICES), translation_key="notify", mode=SelectSelectorMode.LIST)
            ),
            vol.Required(CONF_KEEP, default=current.get(CONF_KEEP, DEFAULT_KEEP)): NumberSelector(
                NumberSelectorConfig(min=10, max=1000, step=10, mode=NumberSelectorMode.BOX)
            ),
            vol.Required(CONF_AUTO_ADD, default=current.get(CONF_AUTO_ADD, DEFAULT_AUTO_ADD)): BooleanSelector(),
        }
    )


class MeshCoreInboxConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        radios = self.hass.config_entries.async_entries(MESHCORE_DOMAIN)
        if not radios:
            return self.async_abort(reason="no_meshcore")
        if user_input is not None:
            return self.async_create_entry(
                title="MeshCore Inbox",
                data={CONF_MESHCORE_ENTRY: user_input[CONF_MESHCORE_ENTRY]},
                options=_options(user_input),
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_MESHCORE_ENTRY, default=radios[0].entry_id): SelectSelector(
                    SelectSelectorConfig(
                        options=[{"value": e.entry_id, "label": e.title} for e in radios],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        ).extend(_options_schema({}).schema)
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MeshCoreInboxOptionsFlow()


class MeshCoreInboxOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_options(user_input))
        return self.async_show_form(step_id="init", data_schema=_options_schema(dict(self.config_entry.options)))
