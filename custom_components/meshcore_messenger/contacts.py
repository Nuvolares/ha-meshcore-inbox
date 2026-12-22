"""Saving people on the radio, so you can write to them and read what they write to you.

The MeshCore integration puts the radio in manual-add mode: a radio it hears announce itself
(an "advert") is only listed in Home Assistant, not saved on the radio. The radio can only
encrypt a direct message to, and decrypt one from, a contact saved on it, so an unsaved person
can neither be written to nor be read. Saving is the radio's add_contact command.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant

from .const import MESHCORE_DOMAIN

_LOGGER = logging.getLogger(__name__)

PERSON = 1  # MeshCore advert types: 1 chat (a person), 2 repeater, 3 room server, 4 sensor
ROOM = 3


def prefix_of(contact: dict[str, Any]) -> str:
    return str(contact.get("pubkey_prefix") or contact.get("public_key") or "")[:12].lower()


def unsaved_people(contacts: list[dict[str, Any]] | None, skip: set[str]) -> list[dict[str, Any]]:
    """People and rooms heard but not saved on the radio, minus the ones in skip (by key prefix)."""
    return [
        c
        for c in contacts or []
        if isinstance(c, dict)
        and c.get("type") in (PERSON, ROOM)
        and c.get("added_to_node") is False
        and len(prefix_of(c)) == 12
        and prefix_of(c) not in skip
    ]


def find_contact(contacts: list[dict[str, Any]] | None, prefix: str) -> dict[str, Any] | None:
    prefix = prefix.lower()
    for c in contacts or []:
        if isinstance(c, dict) and prefix_of(c) == prefix[:12]:
            return c
    return None


def coordinator_for(hass: HomeAssistant, entry_id: str | None) -> Any:
    radios = hass.data.get(MESHCORE_DOMAIN) or {}
    if entry_id:
        return radios.get(entry_id)
    return next((c for c in radios.values() if hasattr(c, "get_all_contacts")), None)


def all_contacts(coordinator: Any) -> list[dict[str, Any]]:
    getter = getattr(coordinator, "get_all_contacts", None)
    try:
        return list(getter() or []) if getter else []
    except Exception:  # noqa: BLE001 - the coordinator may be reconnecting
        return []


async def refresh_radio_contacts(coordinator: Any) -> None:
    """Make the MeshCore integration reload the radio's contact table, so a send finds a new contact."""
    api = getattr(coordinator, "api", None)
    ensure = getattr(api, "ensure_contacts", None)
    if ensure is None:
        return
    try:
        await ensure()
    except Exception as ex:  # noqa: BLE001 - only speeds things up
        _LOGGER.debug("Contact refresh failed: %s", ex)
