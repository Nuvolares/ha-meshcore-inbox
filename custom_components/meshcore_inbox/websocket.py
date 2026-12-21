"""Websocket API used by the message center card."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN


def _ctl(hass: HomeAssistant):
    return hass.data.get(DOMAIN)


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_conversations)
    websocket_api.async_register_command(hass, ws_messages)
    websocket_api.async_register_command(hass, ws_mark_read)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/conversations"})
@callback
def ws_conversations(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    from . import public_state

    ctl = _ctl(hass)
    if ctl is None:
        connection.send_error(msg["id"], "not_setup", "MeshCore Inbox is not set up")
        return
    connection.send_result(msg["id"], public_state(ctl))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/messages", vol.Required("conversation"): str})
@callback
def ws_messages(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctl = _ctl(hass)
    if ctl is None:
        connection.send_error(msg["id"], "not_setup", "MeshCore Inbox is not set up")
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
        connection.send_error(msg["id"], "not_setup", "MeshCore Inbox is not set up")
        return
    if ctl.inbox.mark_read(msg.get("conversation")):
        ctl.changed()
    connection.send_result(msg["id"], {"unread": ctl.inbox.total_unread()})
