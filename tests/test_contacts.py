"""Tests for the pure contact helpers (no Home Assistant needed)."""

import importlib.util
import sys
import types
from pathlib import Path

# contacts.py imports homeassistant.core and .const only for typing/constants: stub them.
ha = types.ModuleType("homeassistant")
core = types.ModuleType("homeassistant.core")
core.HomeAssistant = object
sys.modules.setdefault("homeassistant", ha)
sys.modules.setdefault("homeassistant.core", core)
pkg = types.ModuleType("mci")
pkg.__path__ = []
sys.modules["mci"] = pkg
const = types.ModuleType("mci.const")
const.MESHCORE_DOMAIN = "meshcore"
sys.modules["mci.const"] = const

path = Path(__file__).parent.parent / "custom_components" / "meshcore_messenger" / "contacts.py"
spec = importlib.util.spec_from_file_location("mci.contacts", path)
contacts = importlib.util.module_from_spec(spec)
sys.modules["mci.contacts"] = contacts
spec.loader.exec_module(contacts)

KEY = "aabbccddeeff" + "0" * 52


def c(type_, added, key=KEY, name="X"):
    return {"type": type_, "added_to_node": added, "public_key": key, "pubkey_prefix": key[:12], "adv_name": name}


def test_unsaved_people_only_people_and_rooms_not_on_the_radio():
    heard = [c(1, False), c(2, False, "1" * 64), c(3, False, "2" * 64), c(1, True, "3" * 64), c(4, False, "4" * 64)]
    assert [x["public_key"][:1] for x in contacts.unsaved_people(heard, set())] == ["a", "2"]


def test_unsaved_people_skips_tried_and_missing_flag():
    assert contacts.unsaved_people([c(1, False)], {"aabbccddeeff"}) == []
    no_flag = c(1, False)
    del no_flag["added_to_node"]
    assert contacts.unsaved_people([no_flag], set()) == []


def test_find_contact_by_prefix():
    assert contacts.find_contact([c(1, False)], "AABBCCDDEEFF")["adv_name"] == "X"
    assert contacts.find_contact([c(1, False)], "aabbccddee00") is None
