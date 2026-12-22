"""Talking to the radio: groups, rooms, contact-table capacity and the firmware safeguard.

Everything goes through the MeshCore integration (its meshcore.execute_command action and its
coordinator's cached channel and contact data); this integration never opens its own link.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, MESHCORE_DOMAIN
from .contacts import ROOM, all_contacts, coordinator_for, find_contact, prefix_of, refresh_radio_contacts
from .groups import (
    KEY_BYTES,
    PUBLIC_IDX,
    clean_name,
    contacts_state,
    find_group,
    free_slot,
    group_list,
    new_key,
    resolve_join,
    share_info,
    share_link,
)

_LOGGER = logging.getLogger(__name__)


class RadioError(Exception):
    """A readable reason something could not be done on the radio."""


def _entry_id(hass: HomeAssistant) -> str | None:
    ctl = hass.data.get(DOMAIN)
    return ctl.meshcore_entry_id if ctl is not None else None


def _coordinator(hass: HomeAssistant) -> Any:
    coordinator = coordinator_for(hass, _entry_id(hass))
    if coordinator is None:
        raise RadioError("the MeshCore integration is not loaded")
    return coordinator


async def radio_command(hass: HomeAssistant, command: str) -> Any:
    """Run a command on the radio through the MeshCore integration's execute_command action."""
    data: dict[str, Any] = {"command": command}
    entry_id = _entry_id(hass)
    if entry_id:
        data["entry_id"] = entry_id
    return await hass.services.async_call(
        MESHCORE_DOMAIN, "execute_command", data, blocking=True, return_response=True
    )


def failed(response: Any) -> str | None:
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


async def _run(hass: HomeAssistant, command: str, what: str) -> Any:
    response = await radio_command(hass, command)
    err = failed(response)
    if err:
        raise RadioError(f"{what}: {err}")
    return response


# ---------------------------------------------------------------- groups


def _max_groups(coordinator: Any) -> int:
    try:
        return int(getattr(coordinator, "max_channels", 0) or 0)
    except (TypeError, ValueError):
        return 0


async def _channels(coordinator: Any) -> dict[int, dict[str, Any]]:
    """The radio's group slots, asking the radio for any slot not read yet."""
    info: dict[int, dict[str, Any]] = getattr(coordinator, "_channel_info", None) or {}
    fetch = getattr(coordinator, "get_channel_info", None)
    for idx in range(_max_groups(coordinator)):
        if idx not in info and fetch is not None:
            try:
                await fetch(idx)
            except Exception as ex:  # noqa: BLE001 - a slot we can't read counts as unknown
                _LOGGER.debug("Could not read group slot %s: %s", idx, ex)
    return getattr(coordinator, "_channel_info", None) or {}


async def list_groups(hass: HomeAssistant) -> dict[str, Any]:
    coordinator = _coordinator(hass)
    info = await _channels(coordinator)
    maximum = _max_groups(coordinator)
    groups = group_list(info, maximum)
    return {"groups": groups, "max_groups": maximum, "free": free_slot(info, maximum) is not None}


async def _store_group(hass: HomeAssistant, name: str, key: bytes) -> dict[str, Any]:
    coordinator = _coordinator(hass)
    info = await _channels(coordinator)
    maximum = _max_groups(coordinator)
    existing = find_group(info, maximum, key)
    if existing is not None:
        raise RadioError(f"your radio is already in this group (as {info[existing]['channel_name']})")
    idx = free_slot(info, maximum)
    if idx is None:
        raise RadioError(f"your radio holds at most {maximum} groups. Leave one first")
    if len(key) != KEY_BYTES:
        raise RadioError("the key must be 16 bytes")
    await _run(hass, f"set_channel({idx}, {name!r}, {key!r})", "Your radio refused the group")
    _forget_conversation(hass, idx)
    return {"channel_idx": idx, "name": name, "key": key.hex(), "link": share_link(name, key)}


def _forget_conversation(hass: HomeAssistant, idx: int) -> None:
    """A slot that changes group must not show the old group's messages."""
    ctl = hass.data.get(DOMAIN)
    if ctl is not None and ctl.inbox.remove(f"ch:{idx}"):
        ctl.changed()


async def create_group(hass: HomeAssistant, name: str) -> dict[str, Any]:
    """A new private group with a random key. Share the key so others can join."""
    try:
        name = clean_name(name)
    except ValueError as ex:
        raise RadioError(str(ex)) from ex
    if name.startswith("#"):
        return await join_group(hass, name, None)
    return await _store_group(hass, name, new_key())


async def join_group(hass: HomeAssistant, name: str, key_text: str | None) -> dict[str, Any]:
    """Join an existing group: a share link, a #hashtag name, or a name plus its key."""
    try:
        name, key = resolve_join(name, key_text)
    except ValueError as ex:
        raise RadioError(str(ex)) from ex
    return await _store_group(hass, name, key)


async def leave_group(hass: HomeAssistant, idx: int) -> None:
    if idx == PUBLIC_IDX:
        raise RadioError("the Public group can't be left: it is how radios find each other")
    coordinator = _coordinator(hass)
    info = await _channels(coordinator)
    if idx not in {g["channel_idx"] for g in group_list(info, _max_groups(coordinator))}:
        raise RadioError("there is no group in this slot")
    await _run(hass, f"set_channel({idx}, '', {bytes(KEY_BYTES)!r})", "Your radio refused to leave the group")
    _forget_conversation(hass, idx)


async def share_group(hass: HomeAssistant, idx: int) -> dict[str, Any]:
    coordinator = _coordinator(hass)
    info = await _channels(coordinator)
    try:
        return share_info(info, idx)
    except ValueError as ex:
        raise RadioError(str(ex)) from ex


# ---------------------------------------------------------------- rooms


def heard_rooms(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Room servers your radio heard announce themselves."""
    try:
        coordinator = _coordinator(hass)
    except RadioError:
        return []
    rooms = [
        {
            "pubkey_prefix": prefix_of(c),
            "name": c.get("adv_name") or prefix_of(c),
            "saved": c.get("added_to_node") is not False,
        }
        for c in all_contacts(coordinator)
        if isinstance(c, dict) and c.get("type") == ROOM and len(prefix_of(c)) == 12
    ]
    return sorted(rooms, key=lambda r: r["name"].lower())


async def join_room(hass: HomeAssistant, prefix: str, password: str) -> dict[str, Any]:
    """Save a room server on the radio and log in to it. Its posts then arrive like direct messages."""
    coordinator = _coordinator(hass)
    contact = find_contact(all_contacts(coordinator), prefix)
    if contact is None or contact.get("type") != ROOM:
        raise RadioError("your radio has not heard this room announce itself")
    if contact.get("added_to_node") is False:
        await _run(hass, f"add_contact {prefix_of(contact)}", "Could not save the room on your radio")
        await refresh_radio_contacts(coordinator)
    response = await radio_command(hass, f"send_login_sync({prefix_of(contact)!r}, {password!r})")
    if isinstance(response, dict) and response.get("error") == "no_response":
        raise RadioError("the room did not answer: a wrong password, or it is out of reach right now")
    err = failed(response)
    if err:
        raise RadioError(f"could not log in: {err}")
    return {"pubkey_prefix": prefix_of(contact), "name": contact.get("adv_name") or prefix_of(contact)}


# ---------------------------------------------------------------- safeguards


async def contact_capacity(hass: HomeAssistant, cached_max: int | None) -> dict[str, Any]:
    """How many contacts are saved on the radio and how many it can hold."""
    coordinator = _coordinator(hass)
    saved = sum(
        1 for c in all_contacts(coordinator) if isinstance(c, dict) and c.get("added_to_node") is not False
    )
    maximum = cached_max
    if not maximum:
        api = getattr(coordinator, "api", None)
        try:
            result = await api.exchange("send_device_query")
            maximum = int((getattr(result, "payload", None) or {}).get("max_contacts") or 0) or None
        except Exception as ex:  # noqa: BLE001 - older firmware doesn't report it
            _LOGGER.debug("Could not read the radio's contact limit: %s", ex)
    return contacts_state(saved, maximum)


def firmware_update_entity(hass: HomeAssistant, meshcore_entry_id: str | None) -> str | None:
    """The MeshCore integration's firmware update entity of your own radio."""
    if not meshcore_entry_id:
        return None
    return er.async_get(hass).async_get_entity_id(
        "update", MESHCORE_DOMAIN, f"{meshcore_entry_id}_firmware_update"
    )


def keep_firmware_update_off(hass: HomeAssistant, meshcore_entry_id: str | None) -> str | None:
    """Turn the radio's firmware update entity off. Returns its entity id when it had to be turned off."""
    entity_id = firmware_update_entity(hass, meshcore_entry_id)
    if entity_id is None:
        return None
    registry = er.async_get(hass)
    entry = registry.async_get(entity_id)
    if entry is None or entry.disabled_by is not None:
        return None
    registry.async_update_entity(entity_id, disabled_by=er.RegistryEntryDisabler.USER)
    return entity_id
