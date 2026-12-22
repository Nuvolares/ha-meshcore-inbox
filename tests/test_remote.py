"""Unit tests for the remote control rules (no Home Assistant needed)."""

import importlib.util
import pathlib
import sys

_spec = importlib.util.spec_from_file_location(
    "remote", pathlib.Path(__file__).parent.parent / "custom_components" / "meshcore_messenger" / "remote.py"
)
remote = importlib.util.module_from_spec(_spec)
sys.modules["remote"] = remote
_spec.loader.exec_module(remote)

Sender, Pending, decide, check_action = remote.Sender, remote.Pending, remote.decide, remote.check_action
P = "!ha"


def d(text, sender=None, now=1000.0, limit=30):
    return decide(text, sender or Sender(), now, prefix=P, hourly_limit=limit)


def light(name="Porch Light"):
    return {"state": "on", "attributes": {"friendly_name": name}, "name": name}


# ---- prefix and sessions --------------------------------------------------------


def test_normal_messages_are_ignored():
    assert d("hey, dinner at 7?").kind == "ignore"
    assert d("!hall monitor").kind == "ignore"          # not the command
    assert d("482").kind == "ignore"                    # a number without anything pending


def test_prefix_with_request_asks_and_strips_prefix():
    r = d("!ha is the garage closed?")
    assert r.kind == "ask" and r.text == "is the garage closed?"
    assert d("!HA: lights off").text == "lights off"


def test_prefix_alone_starts_session_and_session_needs_no_prefix():
    assert d("!ha").kind == "start"
    s = Sender(session_until=2000)
    r = d("and the back door?", s)
    assert r.kind == "ask" and r.text == "and the back door?"
    assert d("anything", Sender(session_until=900)).kind == "ignore"   # session over


def test_end_closes_session():
    assert d("!end", Sender(session_until=2000)).kind == "end"
    assert d("!ha stop").kind == "end"


def test_busy_and_hourly_limit():
    assert d("!ha x", Sender(busy=True)).kind == "busy"
    assert d("!ha x", Sender(recent=[999.0, 998.0]), limit=2).kind == "limit"
    assert d("!ha x", Sender(recent=[10.0, 20.0]), now=5000.0, limit=2).kind == "ask"   # older than an hour
    assert d("!ha x", Sender(recent=[999.0] * 50), limit=0).kind == "ask"  # 0 = no limit


# ---- confirmation codes ----------------------------------------------------------


def pending(code="482", expires=1100.0):
    return Pending(actions=[], code=code, expires=expires)


def test_right_code_confirms_with_or_without_prefix_or_yes():
    for text in ("482", "yes 482", "!ha 482", "YES, 482."):
        assert d(text, Sender(pending=pending())).kind == "confirm", text


def test_wrong_code_cancels_so_codes_cant_be_guessed():
    s = Sender(pending=pending())
    r = d("481", s)
    assert r.kind == "wrong_code" and r.cancelled is s.pending


def test_yes_without_code_is_not_enough():
    assert d("yes", Sender(pending=pending())).kind == "need_code"


def test_no_cancels():
    assert d("no", Sender(pending=pending())).kind == "cancel"


def test_late_code_is_expired():
    assert d("482", Sender(pending=pending(expires=999.0))).kind == "expired"


def test_new_request_replaces_pending_change():
    s = Sender(pending=pending())
    r = d("!ha turn off the porch light", s)
    assert r.kind == "ask" and r.cancelled is s.pending


def test_codes_are_three_digits_and_vary():
    codes = {remote.new_code() for _ in range(200)}
    assert all(len(c) == 3 and c.isdigit() for c in codes) and len(codes) > 50


# ---- what may be changed ---------------------------------------------------------


def test_only_allowed_domains_and_actions():
    assert isinstance(check_action("light.porch", "turn_off", None, allowed_domains=["switch"], state=light()), str)
    assert isinstance(check_action("light.porch", "explode", None, allowed_domains=["light"], state=light()), str)
    ok = check_action("light.porch", "turn_off", None, allowed_domains=["light"], state=light())
    assert ok.service == "turn_off" and ok.words == "turn off Porch Light"


def test_unknown_device_is_refused():
    assert isinstance(check_action("light.x", "turn_on", None, allowed_domains=["light"], state=None), str)


def test_locks_and_alarms_only_safe_direction():
    lock = {"state": "locked", "attributes": {}, "name": "Front Door"}
    assert check_action("lock.front", "lock", None, allowed_domains=["lock"], state=lock).service == "lock"
    assert isinstance(check_action("lock.front", "unlock", None, allowed_domains=["lock"], state=lock), str)
    alarm = {"state": "disarmed", "attributes": {}, "name": "Alarm"}
    assert isinstance(check_action("alarm_control_panel.a", "disarm", None, allowed_domains=["alarm_control_panel"], state=alarm), str)


def test_garage_doors_only_close():
    garage = {"state": "closed", "attributes": {"device_class": "garage"}, "name": "Garage Door"}
    assert isinstance(check_action("cover.garage", "open", None, allowed_domains=["cover"], state=garage), str)
    assert isinstance(check_action("cover.garage", "set_position", 50, allowed_domains=["cover"], state=garage), str)
    assert check_action("cover.garage", "close", None, allowed_domains=["cover"], state=garage).service == "close_cover"
    blind = {"state": "closed", "attributes": {"device_class": "blind"}, "name": "Blind"}
    assert check_action("cover.blind", "open", None, allowed_domains=["cover"], state=blind).service == "open_cover"


def test_values_are_checked():
    therm = {"state": "heat", "attributes": {"min_temp": 7, "max_temp": 30, "hvac_modes": ["off", "heat", "cool"]}, "name": "Living Room"}
    ok = check_action("climate.lr", "set_temperature", "21", allowed_domains=["climate"], state=therm)
    assert ok.data["temperature"] == 21 and "21" in ok.words
    assert isinstance(check_action("climate.lr", "set_temperature", "45", allowed_domains=["climate"], state=therm), str)
    assert check_action("climate.lr", "set_mode", "Cool", allowed_domains=["climate"], state=therm).data["hvac_mode"] == "cool"
    assert isinstance(check_action("climate.lr", "set_mode", "dry", allowed_domains=["climate"], state=therm), str)
    assert check_action("climate.lr", "turn_off", None, allowed_domains=["climate"], state=therm).data["hvac_mode"] == "off"
    dim = check_action("light.porch", "set_brightness", "40%", allowed_domains=["light"], state=light())
    assert dim.data["brightness_pct"] == 40
    assert isinstance(check_action("light.porch", "set_brightness", "lots", allowed_domains=["light"], state=light()), str)


# ---- replies -----------------------------------------------------------------------


def test_short_reply_is_one_message():
    assert remote.split_reply("Garage is closed.") == ["Garage is closed."]


def test_long_reply_is_split_and_numbered_within_limit():
    parts = remote.split_reply("word " * 80)
    assert 1 < len(parts) <= remote.MAX_PARTS
    assert parts[0].startswith("1/") and all(len(p.encode()) <= remote.TEXT_LIMIT for p in parts)


def test_markdown_and_emoji_are_removed():
    assert remote.clean_reply("**Done** 👍\n- lights off") == "Done - lights off"


def test_confirmation_text_fits_one_message():
    acts = [check_action(f"light.l{i}", "turn_off", None, allowed_domains=["light"], state=light(f"Lamp number {i} in the hall")) for i in range(5)]
    text = remote.confirmation_text(acts, "482", 120)
    assert text.endswith("Reply 482 to confirm (2 min).") and len(text.encode()) <= remote.TEXT_LIMIT


def test_system_prompt_lists_only_allowed_types():
    p = remote.system_prompt(["light", "lock"], 2)
    assert "light:" in p and "lock: lock" in p and "cover" not in p.split("Only these")[1].split(".")[0]
