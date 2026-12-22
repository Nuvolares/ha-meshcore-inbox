"""Websocket API used by the message center card."""

from __future__ import annotations

import shlex
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .contacts import all_contacts, coordinator_for, find_contact, prefix_of, refresh_radio_contacts


def _ctl(hass: HomeAssistant):
    return hass.data.get(DOMAIN)


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_conversations)
    websocket_api.async_register_command(hass, ws_messages)
    websocket_api.async_register_command(hass, ws_mark_read)
    websocket_api.async_register_command(hass, ws_set_name)
    websocket_api.async_register_command(hass, ws_advertise)
    websocket_api.async_register_command(hass, ws_connect)


async def _radio_command(hass: HomeAssistant, command: str) -> Any:
    """Run a command on the radio through the MeshCore integration's execute_command action."""
    ctl = _ctl(hass)
    data: dict[str, Any] = {"command": command}
    if ctl is not None and ctl.meshcore_entry_id:
        data["entry_id"] = ctl.meshcore_entry_id
    return await hass.services.async_call(
        "meshcore", "execute_command", data, blocking=True, return_response=True
    )


def _failed(response: Any) -> str | None:
    """The error text in an execute_command response, if it reports one.

    The MeshCore integration answers None when the radio is not connected or the
    command is unknown, and a dict with an "error" key when the radio refused it.
    """
    if response is None:
        return "the radio is not connected"
    if isinstance(response, dict) and response.get("error"):
        detail = response.get("detail")
        return f"{response['error']}{f' ({detail})' if detail else ''}"
    return None


async def save_contact(hass: HomeAssistant, prefix: str) -> str | None:
    """Save a heard person on the radio (if not saved yet). Returns an error text or None."""
    ctl = _ctl(hass)
    coordinator = coordinator_for(hass, ctl.meshcore_entry_id if ctl else None)
    if coordinator is None:
        return "the MeshCore integration is not loaded"
    contact = find_contact(all_contacts(coordinator), prefix)
    if contact is None:
        return "your radio has not heard this person announce themselves"
    if contact.get("added_to_node") is not False:
        return None
    err = _failed(await _radio_command(hass, f"add_contact {prefix_of(contact)}"))
    if err is None:
        await refresh_radio_contacts(coordinator)
    return err


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/connect", vol.Required("pubkey_prefix"): vol.All(str, vol.Length(min=12, max=64))}
)
@websocket_api.async_response
async def ws_connect(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Make sure a person is saved on the radio before writing to them."""
    try:
        err = await save_contact(hass, msg["pubkey_prefix"][:12])
    except Exception as ex:  # noqa: BLE001
        err = str(ex)
    if err:
        connection.send_error(msg["id"], "failed", f"Could not add this person to your radio: {err}")
        return
    connection.send_result(msg["id"], {})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/set_name", vol.Required("name"): vol.All(str, vol.Length(min=1, max=31))}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_name(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Rename the radio, then announce the new name so others see it."""
    name = msg["name"].strip()
    if not name or len(name.encode()) > 31:
        connection.send_error(msg["id"], "invalid_name", "Use 1 to 31 characters (emoji count as up to 4).")
        return
    try:
        err = _failed(await _radio_command(hass, f"set_name {shlex.quote(name)}"))
        if err is None:
            await _radio_command(hass, "send_advert true")
    except Exception as ex:  # noqa: BLE001 - shown to the user as is
        err = str(ex)
    if err:
        connection.send_error(msg["id"], "failed", f"Could not rename the radio: {err}")
        return
    ctl = _ctl(hass)
    if ctl is not None:
        ctl.changed()
    connection.send_result(msg["id"], {"name": name})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/advertise"})
@websocket_api.async_response
async def ws_advertise(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send a flood advert: tells every radio in reach (through repeaters) your name and key."""
    try:
        err = _failed(await _radio_command(hass, "send_advert true"))
    except Exception as ex:  # noqa: BLE001
        err = str(ex)
    if err:
        connection.send_error(msg["id"], "failed", f"Could not announce you: {err}")
        return
    connection.send_result(msg["id"], {})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/conversations"})
@callback
def ws_conversations(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    from . import public_state

    ctl = _ctl(hass)
    if ctl is None:
        connection.send_error(msg["id"], "not_setup", "MeshCore Messenger is not set up")
        return
    connection.send_result(msg["id"], public_state(ctl))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/messages", vol.Required("conversation"): str})
@callback
def ws_messages(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctl = _ctl(hass)
    if ctl is None:
        connection.send_error(msg["id"], "not_setup", "MeshCore Messenger is not set up")
        return
    key = msg["conversation"]
    conv = ctl.inbox.conversations.get(key)
    connection.send_result(
        msg["id"],
        {
            "conversation": ctl.inbox.summary(key) if conv else None,
            "read": conv["read"] if conv else 0,
            "messages": ctl.inbox.messages(key),
        },
    )


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/mark_read", vol.Optional("conversation"): str})
@callback
def ws_mark_read(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctl = _ctl(hass)
    if ctl is None:
        connection.send_error(msg["id"], "not_setup", "MeshCore Messenger is not set up")
        return
    if ctl.inbox.mark_read(msg.get("conversation")):
        ctl.changed()
    connection.send_result(msg["id"], {"unread": ctl.inbox.total_unread()})
