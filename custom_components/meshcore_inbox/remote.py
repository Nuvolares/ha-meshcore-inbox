"""Remote control over MeshCore direct messages: the rules, without Home Assistant imports (unit-tested alone).

How a conversation goes:

* An allowed person writes ``!ha <request>`` to the radio. Only direct messages count: they are
  encrypted for this radio and can only come from the radio whose key they name, so the sender
  is known. Group messages never reach the assistant.
* ``!ha`` alone starts a session: for a few minutes every message from that person goes to the
  assistant without the prefix. ``!end`` closes it.
* The assistant can look things up, but it can only *propose* a change. The radio then asks
  "<what>? Reply 482 to confirm." with a fresh random code. Only that code, sent within the time
  limit, carries the change out. A recorded old reply can't confirm a new request.
* Locks and alarms only work in the safe direction (lock, arm), and doors, gates and garage
  doors can only be closed.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from typing import Any

DEFAULT_PREFIX = "!ha"
END_WORD = "!end"
DEFAULT_SESSION_MINUTES = 5
DEFAULT_CONFIRM_SECONDS = 120
DEFAULT_HOURLY_LIMIT = 30

TEXT_LIMIT = 160          # bytes MeshCore accepts in one direct message
PART_LIMIT = 150          # bytes per reply part, leaves room for "1/2 "
MAX_PARTS = 3

# Device types (domains) that can be allowed, in the order shown in the settings.
DOMAINS = (
    "light",
    "switch",
    "fan",
    "cover",
    "climate",
    "lock",
    "alarm_control_panel",
    "media_player",
    "scene",
    "vacuum",
    "input_boolean",
)
DEFAULT_DOMAINS = ["light", "switch", "fan", "cover", "climate", "lock", "media_player", "scene"]

# Covers of these kinds let people in, so they can only be closed.
CLOSE_ONLY_COVERS = ("garage", "gate", "door")

# action -> (service, needs a value, what the value is). Only these exist; anything else is refused.
ACTIONS: dict[str, dict[str, tuple[str, str | None]]] = {
    "light": {"turn_on": ("turn_on", None), "turn_off": ("turn_off", None), "set_brightness": ("turn_on", "percent 1-100")},
    "switch": {"turn_on": ("turn_on", None), "turn_off": ("turn_off", None)},
    "input_boolean": {"turn_on": ("turn_on", None), "turn_off": ("turn_off", None)},
    "fan": {"turn_on": ("turn_on", None), "turn_off": ("turn_off", None)},
    "cover": {
        "open": ("open_cover", None),
        "close": ("close_cover", None),
        "stop": ("stop_cover", None),
        "set_position": ("set_cover_position", "percent 0-100 (100 = open)"),
    },
    "climate": {
        "set_temperature": ("set_temperature", "target temperature"),
        "set_mode": ("set_hvac_mode", "one of the device's hvac_modes"),
        "turn_off": ("set_hvac_mode", None),
    },
    "lock": {"lock": ("lock", None)},
    "alarm_control_panel": {"arm_away": ("alarm_arm_away", None), "arm_home": ("alarm_arm_home", None)},
    "media_player": {
        "pause": ("media_pause", None),
        "play": ("media_play", None),
        "turn_off": ("turn_off", None),
        "set_volume": ("volume_set", "percent 0-100"),
    },
    "scene": {"activate": ("turn_on", None)},
    "vacuum": {"start": ("start", None), "pause": ("pause", None), "return_home": ("return_to_base", None)},
}

ACTION_WORDS = {
    "turn_on": "turn on",
    "turn_off": "turn off",
    "set_brightness": "set brightness of",
    "open": "open",
    "close": "close",
    "stop": "stop",
    "set_position": "set position of",
    "set_temperature": "set",
    "set_mode": "set mode of",
    "lock": "lock",
    "arm_away": "arm (away)",
    "arm_home": "arm (home)",
    "pause": "pause",
    "play": "play",
    "set_volume": "set volume of",
    "activate": "activate",
    "start": "start",
    "return_home": "send home",
}

CODE_RE = re.compile(r"^\s*(?:yes|y|ok|confirm)?[\s,:]*(\d{3})\s*[.!]?\s*$", re.IGNORECASE)
NO_RE = re.compile(r"^\s*(?:no|n|cancel|stop|abort)\s*[.!]?\s*$", re.IGNORECASE)
YES_ONLY_RE = re.compile(r"^\s*(?:yes|y|ok|confirm)\s*[.!]?\s*$", re.IGNORECASE)


# ---- what an incoming message means ---------------------------------------


@dataclass
class Action:
    """One proposed change, already checked against the rules."""

    entity_id: str
    name: str
    action: str
    service_domain: str
    service: str
    data: dict[str, Any]
    words: str  # "close Garage Door", "set Living Room to 21°"


@dataclass
class Pending:
    actions: list[Action]
    code: str
    expires: float


@dataclass
class Sender:
    """What the remote remembers about one allowed person."""

    session_until: float = 0.0
    conversation_id: str | None = None
    conversation_until: float = 0.0
    pending: Pending | None = None
    busy: bool = False
    recent: list[float] = field(default_factory=list)  # request times, for the hourly limit


@dataclass
class Decision:
    """What to do with one incoming direct message.

    kind: ignore | start | end | ask | confirm | wrong_code | cancel | expired | need_code | busy | limit
    """

    kind: str
    text: str = ""
    cancelled: Pending | None = None   # a pending change this message replaced


def strip_prefix(text: str, prefix: str) -> str | None:
    """The request after the prefix, "" for the prefix alone, None when the message isn't for the remote."""
    t = text.strip()
    p = prefix.strip().lower()
    if not p or not t.lower().startswith(p):
        return None
    rest = t[len(p):]
    if rest and rest[0].isalnum():          # "!hall" is not "!ha"
        return None
    return rest.strip(" \t:,-")


def decide(text: str, sender: Sender, now: float, *, prefix: str, hourly_limit: int) -> Decision:
    """Work out what an allowed person's message means. Does not change ``sender``."""
    body = text.strip()
    request = strip_prefix(body, prefix)
    in_session = sender.session_until > now

    pending = sender.pending
    if pending is not None:
        reply = request if request else body          # "482" and "!ha 482" both answer
        if pending.expires <= now:
            # Too late: the change is dropped; a fresh request below still goes through.
            if CODE_RE.match(reply) or YES_ONLY_RE.match(reply):
                return Decision("expired", cancelled=pending)
        else:
            m = CODE_RE.match(reply)
            if m:
                if secrets.compare_digest(m.group(1), pending.code):
                    return Decision("confirm")
                return Decision("wrong_code", cancelled=pending)
            if YES_ONLY_RE.match(reply):
                return Decision("need_code")
            if NO_RE.match(reply):
                return Decision("cancel", cancelled=pending)

    if body.lower() == END_WORD or (request is not None and request.lower() in ("end", "stop", "bye")):
        return Decision("end", cancelled=pending)

    if request is None and not in_session:
        return Decision("ignore")            # a normal message: the inbox keeps it, nobody answers

    if request == "":
        return Decision("start", cancelled=pending)

    if sender.busy:
        return Decision("busy")
    if hourly_limit and len([t for t in sender.recent if now - t < 3600]) >= hourly_limit:
        return Decision("limit")
    return Decision("ask", text=request if request is not None else body, cancelled=pending)


def new_code() -> str:
    return f"{secrets.randbelow(900) + 100}"


def confirmation_text(actions: list[Action], code: str, seconds: int) -> str:
    what = "; ".join(a.words for a in actions)
    if len(actions) > 1:
        what = f"{len(actions)} changes: {what}"
    minutes = max(1, round(seconds / 60))
    tail = f"? Reply {code} to confirm ({minutes} min)."
    room = PART_LIMIT - len(tail.encode())
    return cut_to_bytes(what[:1].upper() + what[1:], room) + tail


# ---- checking a proposed change --------------------------------------------


def check_action(
    entity_id: str,
    action: str,
    value: Any,
    *,
    allowed_domains: list[str],
    state: dict[str, Any] | None,
) -> Action | str:
    """Return the checked Action, or an error text for the assistant.

    ``state`` is {"state": ..., "attributes": {...}, "name": ...} of the entity, None when unknown
    or not exposed to the remote.
    """
    domain = entity_id.split(".", 1)[0]
    if domain not in allowed_domains or domain not in ACTIONS:
        return f"{domain} devices can't be controlled over the mesh."
    if state is None:
        return f"Unknown device {entity_id}. Use list_devices to find it."
    actions = ACTIONS[domain]
    if action not in actions:
        allowed = ", ".join(actions)
        return f"Not allowed for {domain}: {action}. Allowed: {allowed}."
    attrs = state.get("attributes") or {}
    name = state.get("name") or attrs.get("friendly_name") or entity_id
    service, needs = actions[action]
    data: dict[str, Any] = {"entity_id": entity_id}
    words = f"{ACTION_WORDS.get(action, action)} {name}"

    if domain == "cover" and attrs.get("device_class") in CLOSE_ONLY_COVERS and action in ("open", "set_position"):
        return f"{name} lets people in, so it can only be closed over the mesh."

    if needs:
        number = _number(value)
        if action in ("set_brightness", "set_position", "set_volume"):
            if number is None or not 0 <= number <= 100:
                return f"{action} needs a value from 0 to 100."
            if action == "set_brightness":
                data["brightness_pct"] = max(1, round(number))
                words = f"set {name} to {round(number)}%"
            elif action == "set_position":
                data["position"] = round(number)
                words = f"set {name} to {round(number)}% open"
            else:
                data["volume_level"] = round(number) / 100
                words = f"set {name} volume to {round(number)}%"
        elif action == "set_temperature":
            low, high = _number(attrs.get("min_temp")), _number(attrs.get("max_temp"))
            if number is None or (low is not None and number < low) or (high is not None and number > high):
                rng = f" ({low:g}-{high:g})" if low is not None and high is not None else ""
                return f"set_temperature needs a temperature{rng}."
            data["temperature"] = number
            unit = attrs.get("temperature_unit") or "°"
            words = f"set {name} to {number:g}{unit if unit.startswith('°') else '°'}"
        elif action == "set_mode":
            modes = [str(m) for m in attrs.get("hvac_modes") or []]
            mode = str(value or "").strip().lower()
            if mode not in modes:
                return f"set_mode needs one of: {', '.join(modes) or 'none reported'}."
            data["hvac_mode"] = mode
            words = f"set {name} to {mode}"
    elif domain == "climate" and action == "turn_off":
        data["hvac_mode"] = "off"

    return Action(entity_id=entity_id, name=str(name), action=action, service_domain=domain, service=service, data=data, words=words)


def _number(value: Any) -> float | None:
    try:
        n = float(str(value).replace(",", ".").rstrip("%°CF "))
    except (TypeError, ValueError):
        return None
    return n if n == n else None  # NaN


# ---- replies -----------------------------------------------------------------


def cut_to_bytes(text: str, limit: int) -> str:
    raw = text.encode()
    if len(raw) <= limit:
        return text
    return raw[: max(0, limit - 3)].decode("utf-8", "ignore").rstrip() + "..."


def clean_reply(text: str) -> str:
    """Plain one-paragraph text: no markdown, no emoji the radio would waste bytes on."""
    t = re.sub(r"[*_`#>]+", "", text or "")
    t = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    t = re.sub(r"\s*\n+\s*", " ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def split_reply(text: str, limit: int = PART_LIMIT, max_parts: int = MAX_PARTS) -> list[str]:
    """Split a reply into radio-sized parts on word boundaries, numbered "1/2 " when there are several."""
    text = clean_reply(text) or "OK."
    if len(text.encode()) <= TEXT_LIMIT:
        return [text]
    words = text.split(" ")
    parts: list[str] = []
    current = ""
    for w in words:
        candidate = f"{current} {w}".strip()
        if len(candidate.encode()) <= limit:
            current = candidate
            continue
        if current:
            parts.append(current)
        current = cut_to_bytes(w, limit)
    if current:
        parts.append(current)
    if len(parts) > max_parts:
        parts = parts[:max_parts]
        parts[-1] = cut_to_bytes(parts[-1] + " ...", limit)
    n = len(parts)
    return [f"{i}/{n} {p}" for i, p in enumerate(parts, 1)] if n > 1 else parts


def system_prompt(allowed_domains: list[str], minutes_to_confirm: int) -> str:
    """Extra instructions sent with every request from the mesh."""
    rules = []
    for d in allowed_domains:
        if d in ACTIONS:
            rules.append(f"{d}: {', '.join(ACTIONS[d])}")
    return (
        "You are answering a message sent over a LoRa mesh radio. Each reply costs airtime: answer in at most "
        "2 short sentences (under 140 characters), plain text, no emoji, no markdown, no lists. "
        "Use the meshcore tools: list_devices to find devices, get_state to check one. "
        "To change something call propose_action. Nothing changes until the person confirms with a code, which the "
        f"radio asks for automatically ({minutes_to_confirm} min to answer), so say in a few words what you will do. "
        "Only these device types and actions exist over the mesh: " + "; ".join(rules) + ". "
        "Locks and alarms can only be locked or armed, doors, gates and garage doors only closed. "
        "If something isn't possible, say so in one sentence."
    )
