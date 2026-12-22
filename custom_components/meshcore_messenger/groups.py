"""Groups (MeshCore "channels") and radio safeguards: pure rules, no Home Assistant imports.

A MeshCore group is a slot on your radio holding a name and a 16-byte secret key. Everyone whose
radio holds the same key reads the group. Slot 0 is the Public group everybody shares.
A hashtag group ("#name") has no secret of its own: its key is derived from its name, so anyone
who knows the name can join. A private group has a random key you hand out yourself.
"""

from __future__ import annotations

import re
import secrets
from hashlib import sha256
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

PUBLIC_IDX = 0
KEY_BYTES = 16
NAME_MAX_BYTES = 31
CONTACTS_WARN_PCT = 85  # saved contacts: warn (and stop saving people automatically) from here

_HEX = re.compile(r"[0-9a-fA-F]{32}")


def hashtag_key(name: str) -> bytes:
    """The key of a hashtag group: the first 16 bytes of SHA-256 of its name, "#" included."""
    return sha256(name.encode("utf-8")).digest()[:KEY_BYTES]


def new_key() -> bytes:
    return secrets.token_bytes(KEY_BYTES)


def clean_name(name: str) -> str:
    """A group name the radio can hold (raises ValueError with a readable reason)."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Give the group a name.")
    if len(name.encode("utf-8")) > NAME_MAX_BYTES:
        raise ValueError(f"Use at most {NAME_MAX_BYTES} characters (emoji count as up to 4).")
    if name.startswith("#") and len(name) < 2:
        raise ValueError("Put a name after the #.")
    return name


def parse_key(text: str) -> bytes:
    """A group key typed or pasted as 32 hex characters (spaces, dashes and colons are ignored)."""
    compact = re.sub(r"[\s:\-]", "", text or "")
    if not _HEX.fullmatch(compact):
        raise ValueError("The key is 32 characters, 0-9 and a-f.")
    return bytes.fromhex(compact)


def share_link(name: str, key: bytes) -> str:
    """The link MeshCore apps read (also as a QR code) to add a group."""
    return f"meshcore://channel/add?name={quote(name, safe='')}&secret={key.hex()}"


def parse_share_link(text: str) -> tuple[str, bytes] | None:
    """Name and key from a meshcore://channel/add link, or None when text is not such a link."""
    text = (text or "").strip()
    if not text.lower().startswith("meshcore://channel"):
        return None
    query = parse_qs(urlparse(text).query)
    name = (query.get("name") or [""])[0]
    secret = (query.get("secret") or [""])[0]
    if not name or not secret:
        raise ValueError("This group link has no name or no key.")
    return clean_name(name), parse_key(secret)


def resolve_join(name: str, key_text: str | None) -> tuple[str, bytes]:
    """What to store when joining: from a share link, a hashtag name, or a name plus key."""
    linked = parse_share_link(name) or parse_share_link(key_text or "")
    if linked:
        return linked
    name = clean_name(name)
    if key_text and key_text.strip():
        return name, parse_key(key_text)
    if name.startswith("#"):
        return name, hashtag_key(name)
    raise ValueError("A private group needs its key. Hashtag groups (#name) don't.")


def slot_used(info: dict[str, Any] | None) -> bool:
    if not info:
        return False
    name = str(info.get("channel_name") or "")
    return bool(name) and name != "(unused)"


def _secret(info: dict[str, Any]) -> bytes:
    raw = info.get("channel_secret")
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    if isinstance(raw, str):
        try:
            return bytes.fromhex(raw)
        except ValueError:
            return b""
    return b""


def group_list(channel_info: dict[int, dict[str, Any]], max_channels: int) -> list[dict[str, Any]]:
    """The groups on the radio, in slot order."""
    out = []
    for idx in range(max_channels):
        info = channel_info.get(idx)
        if not slot_used(info):
            continue
        name = str(info["channel_name"])
        key = _secret(info)
        out.append(
            {
                "channel_idx": idx,
                "name": name,
                "public": idx == PUBLIC_IDX,
                "hashtag": name.startswith("#") or (bool(key) and key == hashtag_key(name)),
            }
        )
    return out


def free_slot(channel_info: dict[int, dict[str, Any]], max_channels: int) -> int | None:
    """The first empty group slot after Public, or None when the radio holds no more groups."""
    for idx in range(1, max_channels):
        if not slot_used(channel_info.get(idx)):
            return idx
    return None


def find_group(channel_info: dict[int, dict[str, Any]], max_channels: int, key: bytes) -> int | None:
    """The slot already holding this key (joining twice would only take a second slot)."""
    for idx in range(max_channels):
        info = channel_info.get(idx)
        if slot_used(info) and _secret(info) == key:
            return idx
    return None


def share_info(channel_info: dict[int, dict[str, Any]], idx: int) -> dict[str, Any]:
    info = channel_info.get(idx)
    if not slot_used(info):
        raise ValueError("There is no group in this slot.")
    name = str(info["channel_name"])
    key = _secret(info)
    if len(key) != KEY_BYTES:
        raise ValueError("Your radio did not report this group's key yet. Try again in a minute.")
    return {"channel_idx": idx, "name": name, "key": key.hex(), "link": share_link(name, key)}


def contacts_state(saved: int, maximum: int | None) -> dict[str, Any]:
    """How full the radio's contact table is: ok, nearly_full or full (unknown without a maximum)."""
    if not maximum:
        return {"saved": saved, "max": None, "percent": None, "state": "unknown"}
    pct = round(100 * saved / maximum)
    state = "full" if saved >= maximum else "nearly_full" if pct >= CONTACTS_WARN_PCT else "ok"
    return {"saved": saved, "max": maximum, "percent": pct, "state": state}
