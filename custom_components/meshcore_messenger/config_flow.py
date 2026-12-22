"""Config and options flow for MeshCore Messenger."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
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
    CONF_PROTECT_FIRMWARE,
    DEFAULT_AUTO_ADD,
    DEFAULT_PROTECT_FIRMWARE,
    DEFAULT_KEEP,
    CONF_REMOTE_AGENT,
    CONF_REMOTE_ANNOUNCE,
    CONF_REMOTE_CONFIRM,
    CONF_REMOTE_DOMAINS,
    CONF_REMOTE_ENABLED,
    CONF_REMOTE_LIMIT,
    CONF_REMOTE_NOTIFY,
    CONF_REMOTE_PREFIX,
    CONF_REMOTE_SESSION,
    CONF_REMOTE_USERS,
    DOMAIN,
    MESHCORE_DOMAIN,
)
from .contacts import PERSON, all_contacts, coordinator_for, prefix_of
from .radio import RadioError, create_group, heard_rooms, join_group, join_room, leave_group, list_groups, share_group
from .inbox import NOTIFY_CHOICES, NOTIFY_PRIVATE
from .remote import (
    DEFAULT_CONFIRM_SECONDS,
    DEFAULT_DOMAINS,
    DEFAULT_HOURLY_LIMIT,
    DEFAULT_PREFIX,
    DEFAULT_SESSION_MINUTES,
    DOMAINS,
)


def _options(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_NOTIFY: user_input[CONF_NOTIFY],
        CONF_KEEP: int(user_input[CONF_KEEP]),
        CONF_AUTO_ADD: bool(user_input.get(CONF_AUTO_ADD, DEFAULT_AUTO_ADD)),
        CONF_PROTECT_FIRMWARE: bool(user_input.get(CONF_PROTECT_FIRMWARE, DEFAULT_PROTECT_FIRMWARE)),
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
            vol.Required(
                CONF_PROTECT_FIRMWARE, default=current.get(CONF_PROTECT_FIRMWARE, DEFAULT_PROTECT_FIRMWARE)
            ): BooleanSelector(),
        }
    )


class MeshCoreMessengerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        radios = self.hass.config_entries.async_entries(MESHCORE_DOMAIN)
        if not radios:
            return self.async_abort(reason="no_meshcore")
        if user_input is not None:
            return self.async_create_entry(
                title="MeshCore Messenger",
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
        return MeshCoreMessengerOptionsFlow()


class MeshCoreMessengerOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["general", "remote", "groups"])

    async def async_step_general(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **_options(user_input)})
        return self.async_show_form(step_id="general", data_schema=_options_schema(dict(self.config_entry.options)))

    async def async_step_remote(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = dict(self.config_entry.options)
        errors: dict[str, str] = {}
        if user_input is not None:
            prefix = str(user_input.get(CONF_REMOTE_PREFIX) or "").strip()
            if not prefix or " " in prefix or len(prefix) > 10:
                errors[CONF_REMOTE_PREFIX] = "bad_prefix"
            elif user_input.get(CONF_REMOTE_ENABLED) and not user_input.get(CONF_REMOTE_USERS):
                errors[CONF_REMOTE_USERS] = "no_users"
            elif user_input.get(CONF_REMOTE_ENABLED) and not user_input.get(CONF_REMOTE_AGENT):
                errors[CONF_REMOTE_AGENT] = "no_agent"
            else:
                data = {**current}
                for key in (CONF_REMOTE_AGENT, CONF_REMOTE_NOTIFY):
                    data.pop(key, None)
                data.update(
                    {
                        CONF_REMOTE_ENABLED: bool(user_input.get(CONF_REMOTE_ENABLED)),
                        CONF_REMOTE_USERS: list(user_input.get(CONF_REMOTE_USERS) or []),
                        CONF_REMOTE_DOMAINS: list(user_input.get(CONF_REMOTE_DOMAINS) or []),
                        CONF_REMOTE_PREFIX: prefix,
                        CONF_REMOTE_SESSION: int(user_input[CONF_REMOTE_SESSION]),
                        CONF_REMOTE_CONFIRM: int(user_input[CONF_REMOTE_CONFIRM]),
                        CONF_REMOTE_LIMIT: int(user_input[CONF_REMOTE_LIMIT]),
                        CONF_REMOTE_ANNOUNCE: bool(user_input.get(CONF_REMOTE_ANNOUNCE)),
                    }
                )
                if user_input.get(CONF_REMOTE_AGENT):
                    data[CONF_REMOTE_AGENT] = user_input[CONF_REMOTE_AGENT]
                if user_input.get(CONF_REMOTE_NOTIFY):
                    data[CONF_REMOTE_NOTIFY] = list(user_input[CONF_REMOTE_NOTIFY])
                return self.async_create_entry(data=data)
            current = {**current, **user_input}
        return self.async_show_form(step_id="remote", data_schema=self._remote_schema(current), errors=errors)

    # ------------------------------------------------------------ groups and rooms

    async def async_step_groups(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="groups",
            menu_options=["group_create", "group_join", "room_join", "group_share", "group_leave"],
            description_placeholders={"groups": await self._groups_text()},
        )

    async def _groups_text(self) -> str:
        try:
            data = await list_groups(self.hass)
        except RadioError as ex:
            return f"(could not read your radio: {ex})"
        names = ", ".join(g["name"] for g in data["groups"]) or "none"
        return f"{names} ({len(data['groups'])} of {data['max_groups']} slots used)"

    async def _group_choices(self, with_public: bool) -> list[dict[str, str]]:
        try:
            groups = (await list_groups(self.hass))["groups"]
        except RadioError:
            return []
        return [
            {"value": str(g["channel_idx"]), "label": g["name"]}
            for g in groups
            if with_public or not g["public"]
        ]

    def _done(self, reason: str, placeholders: dict[str, str]) -> ConfigFlowResult:
        return self.async_abort(reason=reason, description_placeholders=placeholders)

    async def async_step_group_create(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            try:
                result = await create_group(self.hass, user_input["name"])
            except RadioError as ex:
                errors["base"] = "radio"
                placeholders["error"] = str(ex)
            else:
                return self._done("group_created", _share_placeholders(result))
        return self.async_show_form(
            step_id="group_create",
            data_schema=vol.Schema({vol.Required("name"): TextSelector()}),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_group_join(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            try:
                result = await join_group(self.hass, user_input["name"], user_input.get("key"))
            except RadioError as ex:
                errors["base"] = "radio"
                placeholders["error"] = str(ex)
            else:
                return self._done("group_joined", {"name": result["name"]})
        return self.async_show_form(
            step_id="group_join",
            data_schema=vol.Schema({vol.Required("name"): TextSelector(), vol.Optional("key"): TextSelector()}),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_group_share(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            try:
                result = await share_group(self.hass, int(user_input["group"]))
            except RadioError as ex:
                errors["base"] = "radio"
                placeholders["error"] = str(ex)
            else:
                return self._done("group_shared", _share_placeholders(result))
        choices = await self._group_choices(with_public=True)
        if not choices:
            return self._done("no_groups", {})
        return self.async_show_form(
            step_id="group_share",
            data_schema=vol.Schema(
                {vol.Required("group"): SelectSelector(SelectSelectorConfig(options=choices, mode=SelectSelectorMode.LIST))}
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_group_leave(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        choices = await self._group_choices(with_public=False)
        if user_input is not None:
            name = next((c["label"] for c in choices if c["value"] == user_input["group"]), user_input["group"])
            if not user_input.get("confirm"):
                errors["confirm"] = "confirm_leave"
            else:
                try:
                    await leave_group(self.hass, int(user_input["group"]))
                except RadioError as ex:
                    errors["base"] = "radio"
                    placeholders["error"] = str(ex)
                else:
                    return self._done("group_left", {"name": name})
        if not choices:
            return self._done("no_groups", {})
        return self.async_show_form(
            step_id="group_leave",
            data_schema=vol.Schema(
                {
                    vol.Required("group"): SelectSelector(SelectSelectorConfig(options=choices, mode=SelectSelectorMode.LIST)),
                    vol.Required("confirm", default=False): BooleanSelector(),
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_room_join(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        rooms = heard_rooms(self.hass)
        if user_input is not None:
            try:
                result = await join_room(self.hass, user_input["room"], user_input.get("password") or "")
            except RadioError as ex:
                errors["base"] = "radio"
                placeholders["error"] = str(ex)
            else:
                return self._done("room_joined", {"name": result["name"]})
        if not rooms:
            return self._done("no_rooms", {})
        options = [
            {"value": r["pubkey_prefix"], "label": f"{r['name']}{' (saved)' if r['saved'] else ''}"} for r in rooms
        ]
        return self.async_show_form(
            step_id="room_join",
            data_schema=vol.Schema(
                {
                    vol.Required("room"): SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)),
                    vol.Optional("password"): TextSelector(),
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _remote_schema(self, current: dict[str, Any]) -> vol.Schema:
        # People: everyone the radio knows, plus whoever is already allowed.
        coordinator = coordinator_for(self.hass, self.config_entry.data.get(CONF_MESHCORE_ENTRY))
        people = {
            prefix_of(c): f"{c.get('adv_name') or '?'} ({prefix_of(c)[:6]})"
            for c in all_contacts(coordinator)
            if c.get("type") == PERSON and len(prefix_of(c)) == 12
        }
        for prefix in current.get(CONF_REMOTE_USERS) or []:
            people.setdefault(prefix, f"{prefix[:6]} (not heard right now)")
        notify = sorted(
            name for name in self.hass.services.async_services().get("notify", {}) if name not in ("notify", "send_message", "persistent_notification")
        )
        agent_key = (
            vol.Optional(CONF_REMOTE_AGENT, description={"suggested_value": current[CONF_REMOTE_AGENT]})
            if current.get(CONF_REMOTE_AGENT)
            else vol.Optional(CONF_REMOTE_AGENT)
        )
        return vol.Schema(
            {
                vol.Required(CONF_REMOTE_ENABLED, default=current.get(CONF_REMOTE_ENABLED, False)): BooleanSelector(),
                vol.Optional(CONF_REMOTE_USERS, default=list(current.get(CONF_REMOTE_USERS) or [])): SelectSelector(
                    SelectSelectorConfig(
                        options=[{"value": k, "label": v} for k, v in sorted(people.items(), key=lambda x: x[1].lower())],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(CONF_REMOTE_DOMAINS, default=list(current.get(CONF_REMOTE_DOMAINS) or DEFAULT_DOMAINS)): SelectSelector(
                    SelectSelectorConfig(options=list(DOMAINS), multiple=True, translation_key="remote_domains", mode=SelectSelectorMode.LIST)
                ),
                agent_key: EntitySelector(EntitySelectorConfig(domain="conversation")),
                vol.Required(CONF_REMOTE_PREFIX, default=current.get(CONF_REMOTE_PREFIX, DEFAULT_PREFIX)): TextSelector(),
                vol.Required(CONF_REMOTE_SESSION, default=current.get(CONF_REMOTE_SESSION, DEFAULT_SESSION_MINUTES)): NumberSelector(
                    NumberSelectorConfig(min=1, max=30, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min")
                ),
                vol.Required(CONF_REMOTE_CONFIRM, default=current.get(CONF_REMOTE_CONFIRM, DEFAULT_CONFIRM_SECONDS)): NumberSelector(
                    NumberSelectorConfig(min=30, max=600, step=10, mode=NumberSelectorMode.BOX, unit_of_measurement="s")
                ),
                vol.Required(CONF_REMOTE_LIMIT, default=current.get(CONF_REMOTE_LIMIT, DEFAULT_HOURLY_LIMIT)): NumberSelector(
                    NumberSelectorConfig(min=0, max=200, step=1, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_REMOTE_NOTIFY, default=list(current.get(CONF_REMOTE_NOTIFY) or [])): SelectSelector(
                    SelectSelectorConfig(options=notify, multiple=True, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
                ),
                vol.Required(CONF_REMOTE_ANNOUNCE, default=current.get(CONF_REMOTE_ANNOUNCE, False)): BooleanSelector(),
            }
        )


def _share_placeholders(result: dict[str, Any]) -> dict[str, str]:
    return {"name": result["name"], "key": result["key"], "link": result.get("link") or ""}
