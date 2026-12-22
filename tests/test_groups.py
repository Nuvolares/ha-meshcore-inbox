"""Tests for the pure group rules (no Home Assistant needed)."""

import importlib.util
from hashlib import sha256
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "groups", Path(__file__).parent.parent / "custom_components" / "meshcore_messenger" / "groups.py"
)
groups = importlib.util.module_from_spec(spec)
spec.loader.exec_module(groups)

KEY = bytes(range(16))


def slots(*entries):
    return {i: e for i, e in enumerate(entries) if e is not None}


def test_hashtag_key_matches_meshcore():
    # meshcore_py derives a hashtag group's key as sha256(name)[:16], "#" included
    assert groups.hashtag_key("#test") == sha256(b"#test").digest()[:16]
    assert len(groups.new_key()) == 16
    assert groups.new_key() != groups.new_key()


def test_names():
    assert groups.clean_name("  Family ") == "Family"
    for bad in ("", "   ", "#", "x" * 32, "😀" * 8):
        with pytest.raises(ValueError):
            groups.clean_name(bad)
    assert groups.clean_name("😀" * 7) == "😀" * 7  # 28 bytes


def test_keys_and_links():
    assert groups.parse_key("00010203 04050607-08090a0b:0C0D0E0F") == KEY
    with pytest.raises(ValueError):
        groups.parse_key("abc")
    link = groups.share_link("Family & Friends", KEY)
    assert link == "meshcore://channel/add?name=Family%20%26%20Friends&secret=000102030405060708090a0b0c0d0e0f"
    assert groups.parse_share_link(link) == ("Family & Friends", KEY)
    assert groups.parse_share_link("Family") is None


def test_resolve_join():
    link = groups.share_link("Club", KEY)
    assert groups.resolve_join(link, None) == ("Club", KEY)
    assert groups.resolve_join("Club", link) == ("Club", KEY)
    assert groups.resolve_join("Club", KEY.hex()) == ("Club", KEY)
    assert groups.resolve_join("#hike", "") == ("#hike", groups.hashtag_key("#hike"))
    with pytest.raises(ValueError):
        groups.resolve_join("Club", None)


def test_slots():
    info = slots(
        {"channel_name": "Public", "channel_secret": "8b3387e9c5cdea6ac9e5edbaa115cd72"},
        {"channel_name": "", "channel_secret": "00" * 16},
        {"channel_name": "#hike", "channel_secret": groups.hashtag_key("#hike")},
        {"channel_name": "Family", "channel_secret": KEY.hex()},
    )
    listed = groups.group_list(info, 8)
    assert [g["channel_idx"] for g in listed] == [0, 2, 3]
    assert listed[0]["public"] and not listed[1]["public"]
    assert listed[1]["hashtag"] and not listed[2]["hashtag"]
    assert groups.free_slot(info, 8) == 1
    assert groups.free_slot(info, 4) == 1
    assert groups.free_slot({0: info[0], 1: info[2], 2: info[3]}, 3) is None
    assert groups.find_group(info, 8, KEY) == 3
    assert groups.find_group(info, 8, bytes(16)) is None  # an empty slot isn't a group
    shared = groups.share_info(info, 3)
    assert shared["key"] == KEY.hex() and shared["link"].endswith(KEY.hex())
    with pytest.raises(ValueError):
        groups.share_info(info, 1)


def test_contacts_state():
    assert groups.contacts_state(10, None)["state"] == "unknown"
    assert groups.contacts_state(10, 100) == {"saved": 10, "max": 100, "percent": 10, "state": "ok"}
    assert groups.contacts_state(85, 100)["state"] == "nearly_full"
    assert groups.contacts_state(100, 100)["state"] == "full"
