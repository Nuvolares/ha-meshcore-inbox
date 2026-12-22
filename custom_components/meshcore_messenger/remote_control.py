"""Remote control over MeshCore direct messages: Home Assistant side.

* ``RemoteAPI`` is an assistant tool set ("MeshCore remote control") that a conversation agent can be
  given instead of the normal "Assist" control. Its tools only list and read the device types allowed in
  the settings, and ``propose_action`` only *proposes* a change. Nothing is switched by the assistant.
* ``RemoteControl`` reads incoming direct messages from allowed people, sends requests to the chosen
  assistant, asks for the confirmation code and carries out confirmed changes.

The rules (prefix, sessions, codes, which actions exist) live in remote.py.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import llm

from .const import (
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
    ISSUE_REMOTE_AGENT,
    MESHCORE_DOMAIN,
    REMOTE_API_ID,
    REMOTE_API_NAME,
)
from .contacts import all_contacts, coordinator_for, prefix_of
from .remote import (
    DEFAULT_CONFIRM_SECONDS,
    DEFAULT_DOMAINS,
    DEFAULT_HOURLY_LIMIT,
    DEFAULT_PREFIX,
    DEFAULT_SESSION_MINUTES,
    Action,
    Pending,
    Sender,
    check_action,
    confirmation_text,
    decide,
    new_code,
    split_reply,
    strip_prefix,
    system_prompt,
)

try:  # Home Assistant 2026.10+ describes tool parameters with probatio
    import probatio as _schema
except ImportError:  # older versions: voluptuous
    import voluptuous as _schema  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)

PART_PAUSE = 2.0                # seconds between the parts of a long reply
UNKNOWN_NOTICE_EVERY = 3600     # tell you about the same stranger at most once an hour
MAX_LISTED = 60                 # devices list_devices returns at most
LANGUAGE = "en"


# ---- settings ----------------------------------------------------------------


@dataclass
class RemoteSettings:
    enabled: bool = False
    agent: str | None = None
    users: list[str] = field(default_factory=list)          # 12-char key prefixes
    domains: list[str] = field(default_factory=lambda: list(DEFAULT_DOMAINS))
    prefix: str = DEFAULT_PREFIX
    session_minutes: int = DEFAULT_SESSION_MINUTES
    confirm_seconds: int = DEFAULT_CONFIRM_SECONDS
    hourly_limit: int = DEFAULT_HOURLY_LIMIT
    notify: list[str] = field(default_factory=list)          # notify actions, e.g. "mobile_app_phone"
    announce: bool = False

    @classmethod
    def from_options(cls, opts: dict[str, Any]) -> RemoteSettings:
        return cls(
            enabled=bool(opts.get(CONF_REMOTE_ENABLED, False)),
            agent=opts.get(CONF_REMOTE_AGENT) or None,
            users=[str(u)[:12].lower() for u in opts.get(CONF_REMOTE_USERS) or []],
            domains=list(opts.get(CONF_REMOTE_DOMAINS) or DEFAULT_DOMAINS),
            prefix=str(opts.get(CONF_REMOTE_PREFIX) or DEFAULT_PREFIX).strip() or DEFAULT_PREFIX,
            session_minutes=int(opts.get(CONF_REMOTE_SESSION, DEFAULT_SESSION_MINUTES)),
            confirm_seconds=int(opts.get(CONF_REMOTE_CONFIRM, DEFAULT_CONFIRM_SECONDS)),
            hourly_limit=int(opts.get(CONF_REMOTE_LIMIT, DEFAULT_HOURLY_LIMIT)),
            notify=[str(n).removeprefix("notify.") for n in opts.get(CONF_REMOTE_NOTIFY) or []],
            announce=bool(opts.get(CONF_REMOTE_ANNOUNCE, False)),
        )


def agent_problem(hass: HomeAssistant, agent_id: str | None) -> str | None:
    """Why the chosen assistant must not answer the mesh, or None when it is safe.

    Safe means: its only tools are this integration's remote tools. An assistant that also has the
    normal "Assist" control could switch devices directly, without the confirmation code.
    """
    if not agent_id:
        return "no assistant is selected"
    if agent_id in ("conversation.home_assistant", "homeassistant"):
        return "the built-in Home Assistant assistant switches devices directly, without a confirmation"
    entity = er.async_get(hass).async_get(agent_id)
    if entity is None or hass.states.get(agent_id) is None:
        return f"the assistant {agent_id} doesn't exist (any more)"
    entry = hass.config_entries.async_get_entry(entity.config_entry_id) if entity.config_entry_id else None
    data: Any = {}
    if entry is not None:
        sub = getattr(entity, "config_subentry_id", None)
        subentries = getattr(entry, "subentries", {}) or {}
        data = subentries[sub].data if sub and sub in subentries else entry.options
    apis = data.get("llm_hass_api") if hasattr(data, "get") else None
    if isinstance(apis, str):
        apis = [apis]
    apis = list(apis or [])
    if REMOTE_API_ID not in apis:
        return f"it isn't set to use only the \"{REMOTE_API_NAME}\" tools (Control Home Assistant setting)"
    others = [a for a in apis if a != REMOTE_API_ID]
    if others:
        return (
            f"besides \"{REMOTE_API_NAME}\" it can also use {', '.join(others)}, "
            "which would let it change devices without your confirmation"
        )
    return None


# ---- the assistant's tools -------------------------------------------------------


@dataclass
class Request:
    """One message being answered: who sent it and what the assistant proposed."""

    prefix: str
    actions: list[Action] = field(default_factory=list)


def _ctl(hass: HomeAssistant) -> Any:
    return hass.data.get(DOMAIN)


def _remote(hass: HomeAssistant) -> RemoteControl | None:
    ctl = _ctl(hass)
    return getattr(ctl, "remote", None)


def _result(data: dict[str, Any], error: bool = False) -> Any:
    tool_result = getattr(llm, "ToolResult", None)
    return tool_result(data=data, error=error) if tool_result else data


class RemoteAPI(llm.API):
    """The tool set a conversation agent uses when it answers the mesh."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(hass=hass, id=REMOTE_API_ID, name=REMOTE_API_NAME)

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        remote = _remote(self.hass)
        domains = remote.settings.domains if remote else []
        return llm.APIInstance(
            api=self,
            api_prompt=(
                "You control a home only through the meshcore tools. Allowed device types: "
                + (", ".join(domains) or "none")
                + ". Changes are proposed with propose_action and only happen after the person confirms."
            ),
            llm_context=llm_context,
            tools=[ListDevicesTool(), GetStateTool(), ProposeActionTool()],
        )


def _visible(hass: HomeAssistant, entity_id: str, domains: list[str]) -> bool:
    """Allowed type and exposed to Assist (Settings > Voice assistants > Expose)."""
    if entity_id.split(".", 1)[0] not in domains:
        return False
    try:
        from homeassistant.components.homeassistant.exposed_entities import async_should_expose

        return async_should_expose(hass, "conversation", entity_id)
    except Exception:  # noqa: BLE001 - exposure settings missing: show nothing rather than everything
        return False


def _area_name(hass: HomeAssistant, entity_id: str) -> str | None:
    ent = er.async_get(hass).async_get(entity_id)
    area_id = ent.area_id if ent else None
    if not area_id and ent and ent.device_id:
        dev = dr.async_get(hass).async_get(ent.device_id)
        area_id = dev.area_id if dev else None
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


def _find(hass: HomeAssistant, wanted: str, domains: list[str]) -> str | None:
    """Entity id for an id or a name (exact name first, then part of the name)."""
    wanted = (wanted or "").strip()
    if not wanted:
        return None
    if "." in wanted and hass.states.get(wanted.lower()) and _visible(hass, wanted.lower(), domains):
        return wanted.lower()
    low = wanted.lower()
    candidates = [s for s in hass.states.async_all(domains) if _visible(hass, s.entity_id, domains)]
    for s in candidates:
        if s.name.lower() == low:
            return s.entity_id
    matches = [s for s in candidates if low in s.name.lower() or low in s.entity_id]
    return matches[0].entity_id if len(matches) == 1 else None


def _brief(hass: HomeAssistant, entity_id: str) -> dict[str, Any]:
    state = hass.states.get(entity_id)
    if state is None:
        return {"id": entity_id, "state": "unknown"}
    a = state.attributes
    out: dict[str, Any] = {"id": entity_id, "name": state.name, "state": state.state}
    area = _area_name(hass, entity_id)
    if area:
        out["area"] = area
    for key in (
        "device_class",
        "current_temperature",
        "temperature",
        "hvac_modes",
        "min_temp",
        "max_temp",
        "current_position",
        "media_title",
        "volume_level",
    ):
        if a.get(key) is not None:
            out[key] = a[key]
    if a.get("brightness") is not None:
        out["brightness_pct"] = round(int(a["brightness"]) * 100 / 255)
    return out


class ListDevicesTool(llm.Tool):
    name = "list_devices"
    description = "List the devices that can be checked or controlled over the mesh, with their state."
    parameters = _schema.Schema(
        {
            _schema.Optional("search", description="Part of a name or area, e.g. 'garage' or 'kitchen'"): str,
            _schema.Optional("device_type", description="light, switch, cover, climate, lock, ..."): str,
        }
    )
    integration = DOMAIN

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext) -> Any:
        remote = _remote(hass)
        if remote is None:
            return _result({"error": "MeshCore remote control is not set up"}, True)
        domains = remote.settings.domains
        kind = str(tool_input.tool_args.get("device_type") or "").strip().lower()
        if kind:
            domains = [d for d in domains if d == kind]
        search = str(tool_input.tool_args.get("search") or "").strip().lower()
        found = []
        for s in hass.states.async_all(domains):
            if not _visible(hass, s.entity_id, remote.settings.domains):
                continue
            brief = _brief(hass, s.entity_id)
            hay = f"{brief.get('name', '')} {brief.get('area', '')} {s.entity_id}".lower()
            if search and search not in hay:
                continue
            found.append({k: brief[k] for k in ("id", "name", "area", "state") if k in brief})
        more = max(0, len(found) - MAX_LISTED)
        return _result({"devices": found[:MAX_LISTED], "not_shown": more})


class GetStateTool(llm.Tool):
    name = "get_state"
    description = "Current state and details of one device (by name or id)."
    parameters = _schema.Schema({_schema.Required("device", description="Name or entity id"): str})
    integration = DOMAIN

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext) -> Any:
        remote = _remote(hass)
        if remote is None:
            return _result({"error": "MeshCore remote control is not set up"}, True)
        entity_id = _find(hass, str(tool_input.tool_args.get("device") or ""), remote.settings.domains)
        if entity_id is None:
            return _result({"error": "No single allowed device matches. Use list_devices."}, True)
        return _result(_brief(hass, entity_id))


class ProposeActionTool(llm.Tool):
    name = "propose_action"
    description = (
        "Propose a change to one device. It is NOT carried out now: the radio asks the person to confirm "
        "with a code first. Call once per device."
    )
    parameters = _schema.Schema(
        {
            _schema.Required("device", description="Name or entity id"): str,
            _schema.Required(
                "action",
                description="turn_on, turn_off, set_brightness, open, close, stop, set_position, set_temperature, "
                "set_mode, lock, arm_away, arm_home, pause, play, set_volume, activate, start, return_home",
            ): str,
            _schema.Optional("value", description="Number or mode for set_* actions"): str,
        }
    )
    integration = DOMAIN

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext) -> Any:
        remote = _remote(hass)
        request = remote.request_for(llm_context) if remote else None
        if remote is None or request is None:
            return _result({"error": "Changes can only be proposed for a message from the mesh radio."}, True)
        args = tool_input.tool_args
        domains = remote.settings.domains
        entity_id = _find(hass, str(args.get("device") or ""), domains)
        state = hass.states.get(entity_id) if entity_id else None
        checked = check_action(
            entity_id or str(args.get("device") or "?"),
            str(args.get("action") or "").strip().lower(),
            args.get("value"),
            allowed_domains=domains,
            state={"state": state.state, "attributes": dict(state.attributes), "name": state.name} if state else None,
        )
        if isinstance(checked, str):
            return _result({"error": checked}, True)
        if len(request.actions) >= 5:
            return _result({"error": "At most 5 changes per message."}, True)
        request.actions.append(checked)
        return _result({"proposed": checked.words, "status": "waiting for the person's confirmation code"})


# ---- reading messages and answering ----------------------------------------------


class RemoteControl:
    """Answers allowed people's direct messages through the chosen assistant."""

    def __init__(self, hass: HomeAssistant, meshcore_entry_id: str | None, options: dict[str, Any]) -> None:
        self.hass = hass
        self.meshcore_entry_id = meshcore_entry_id
        self.settings = RemoteSettings.from_options(options)
        self.senders: dict[str, Sender] = {}
        self._requests: dict[str, Request] = {}
        self._strangers: dict[str, float] = {}
        self.last_event: str | None = None     # shown on the status sensor
        self.last_event_ts: float | None = None
        self.on_change: Any = None              # set by the controller: refresh the status sensor

    # -- status ---------------------------------------------------------------

    def problem(self) -> str | None:
        if not self.settings.enabled:
            return None
        if not self.settings.users:
            return "no people are allowed yet"
        if not self.settings.domains:
            return "no device types are allowed"
        return agent_problem(self.hass, self.settings.agent)

    @callback
    def update_issue(self) -> None:
        """Show a repair in Settings when remote control is on but not safe to run."""
        problem = self.problem()
        if problem and self.settings.enabled:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_REMOTE_AGENT,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_REMOTE_AGENT,
                translation_placeholders={"problem": problem},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_REMOTE_AGENT)

    def names(self) -> dict[str, str]:
        """Key prefix -> name, for the people the radio knows."""
        coordinator = coordinator_for(self.hass, self.meshcore_entry_id)
        return {prefix_of(c): str(c.get("adv_name") or prefix_of(c)) for c in all_contacts(coordinator) if prefix_of(c)}

    def _note(self, text: str) -> None:
        self.last_event = text
        self.last_event_ts = time.time()
        if self.on_change:
            self.on_change()

    def request_for(self, llm_context: Any) -> Request | None:
        context = getattr(llm_context, "context", None)
        return self._requests.get(getattr(context, "id", "")) if context else None

    # -- incoming -------------------------------------------------------------

    @callback
    def handle(self, data: dict[str, Any]) -> None:
        """Look at one meshcore_message event (already known to be from our radio)."""
        s = self.settings
        if not s.enabled or data.get("message_type") != "direct" or data.get("outgoing"):
            return
        if data.get("author") or data.get("signature"):
            return                              # relayed by a room server: the author isn't proven
        prefix = str(data.get("pubkey_prefix") or "")[:12].lower()
        text = data.get("message")
        if len(prefix) != 12 or not isinstance(text, str) or not text.strip():
            return
        now = time.time()
        if prefix not in s.users:
            if strip_prefix(text, s.prefix) is not None:
                self._stranger(prefix, str(data.get("sender_name") or ""), now)
            return
        sender = self.senders.setdefault(prefix, Sender())
        decision = decide(text, sender, now, prefix=s.prefix, hourly_limit=s.hourly_limit)
        if decision.kind == "ignore":
            return
        self.hass.async_create_background_task(self._act(prefix, sender, decision, now), f"{DOMAIN}_remote_{prefix}")

    def _stranger(self, prefix: str, name: str, now: float) -> None:
        if now - self._strangers.get(prefix, 0) < UNKNOWN_NOTICE_EVERY:
            return
        self._strangers[prefix] = now
        who = name or self.names().get(prefix) or "Someone"
        text = f"{who} ({prefix[:6]}) tried to use remote control over the mesh. They are not allowed, so nothing was answered."
        self._note(f"Refused {who}")
        self.hass.async_create_task(self._tell_you("MeshCore remote control", text))

    async def _act(self, prefix: str, sender: Sender, decision: Any, now: float) -> None:  # noqa: C901
        s = self.settings
        kind = decision.kind
        if decision.cancelled is not None and sender.pending is decision.cancelled:
            sender.pending = None
        if kind == "start":
            sender.session_until = now + s.session_minutes * 60
            await self._send(prefix, f"Listening for {s.session_minutes} min. Ask away; {s.prefix.split()[0]} is not needed. Send !end to stop.")
        elif kind == "end":
            sender.session_until = 0
            sender.conversation_id = None
            await self._send(prefix, "Remote control session ended.")
        elif kind == "cancel":
            await self._send(prefix, "Cancelled. Nothing was changed.")
        elif kind == "wrong_code":
            await self._send(prefix, "Wrong code. Nothing was changed.")
            await self._tell_you("MeshCore remote control", f"{self._name(prefix)} sent a wrong confirmation code. Nothing was changed.")
        elif kind == "expired":
            await self._send(prefix, "Too late, nothing was changed. Ask again.")
        elif kind == "need_code":
            await self._send(prefix, "Reply with the 3-digit code to confirm, or no to cancel.")
        elif kind == "busy":
            await self._send(prefix, "Still working on your last message.")
        elif kind == "limit":
            await self._send(prefix, "Hourly limit reached. Try again later.")
        elif kind == "confirm":
            pending, sender.pending = sender.pending, None
            if pending is not None:
                await self._carry_out(prefix, pending)
        elif kind == "ask":
            if sender.session_until > now:
                sender.session_until = now + s.session_minutes * 60
            await self._ask(prefix, sender, decision.text, now)

    async def _ask(self, prefix: str, sender: Sender, text: str, now: float) -> None:
        from homeassistant.components import conversation

        s = self.settings
        problem = self.problem()
        if problem:
            self.update_issue()
            await self._send(prefix, "Remote control is not set up correctly. Check MeshCore Messenger in Home Assistant.")
            self._note(f"Not answered: {problem}")
            return
        sender.busy = True
        sender.recent = [t for t in sender.recent if now - t < 3600] + [now]
        context = Context()
        request = Request(prefix)
        self._requests[context.id] = request
        conversation_id = sender.conversation_id if sender.conversation_until > now else None
        try:
            result = await conversation.async_converse(
                self.hass,
                text,
                conversation_id,
                context,
                language=LANGUAGE,
                agent_id=s.agent,
                extra_system_prompt=system_prompt(s.domains, max(1, round(s.confirm_seconds / 60))),
            )
            sender.conversation_id = result.conversation_id
            sender.conversation_until = time.time() + max(10, s.session_minutes) * 60
            speech = ((result.response.speech or {}).get("plain") or {}).get("speech") or ""
            if request.actions:
                code = new_code()
                sender.pending = Pending(request.actions, code, time.time() + s.confirm_seconds)
                await self._send(prefix, confirmation_text(request.actions, code, s.confirm_seconds), split=False)
                self._note(f"{self._name(prefix)} asked: {'; '.join(a.words for a in request.actions)}")
            else:
                await self._send(prefix, speech or "Sorry, I have no answer.")
                self._note(f"{self._name(prefix)} asked a question")
        except Exception as ex:  # noqa: BLE001 - the person on the radio needs an answer either way
            _LOGGER.warning("Remote control request from %s failed: %s", prefix, ex)
            await self._send(prefix, "Sorry, the assistant failed. Try again in a moment.")
            self._note(f"Assistant error: {ex}")
        finally:
            self._requests.pop(context.id, None)
            sender.busy = False

    async def _carry_out(self, prefix: str, pending: Pending) -> None:
        """Do the confirmed changes. One failing device never stops the others."""
        done: list[str] = []
        failed: list[str] = []
        context = Context()
        for action in pending.actions:
            if self.hass.states.get(action.entity_id) is None:
                failed.append(f"{action.words} (device gone)")
                continue
            try:
                await self.hass.services.async_call(
                    action.service_domain, action.service, dict(action.data), blocking=True, context=context
                )
                done.append(action.words)
            except Exception as ex:  # noqa: BLE001
                _LOGGER.warning("Remote control could not %s: %s", action.words, ex)
                failed.append(f"{action.words} ({str(ex)[:40]})")
        parts = []
        if done:
            parts.append("Done: " + "; ".join(done) + ".")
        if failed:
            parts.append("Failed: " + "; ".join(failed) + ".")
        reply = " ".join(parts) or "Nothing to do."
        await self._send(prefix, reply)
        who = self._name(prefix)
        self._note(f"{who}: {reply}")
        await self._tell_you("MeshCore remote control", f"{who} over the mesh: {reply}")
        self._logbook(f"{who} over the mesh: {reply}")
        if self.settings.announce:
            for other in self.settings.users:
                if other != prefix:
                    await self._send(other, f"{who}: {reply}")

    # -- outgoing -------------------------------------------------------------

    def _name(self, prefix: str) -> str:
        return self.names().get(prefix) or prefix[:6]

    async def _send(self, prefix: str, text: str, split: bool = True) -> None:
        parts = split_reply(text) if split else [text]
        for i, part in enumerate(parts):
            if i:
                await asyncio.sleep(PART_PAUSE)
            data: dict[str, Any] = {"pubkey_prefix": prefix, "message": part}
            if self.meshcore_entry_id:
                data["entry_id"] = self.meshcore_entry_id
            try:
                await self.hass.services.async_call(MESHCORE_DOMAIN, "send_message", data, blocking=True)
            except Exception as ex:  # noqa: BLE001 - the radio may be reconnecting
                _LOGGER.warning("Remote control could not reply to %s: %s", prefix, ex)
                return

    async def _tell_you(self, title: str, message: str) -> None:
        """Push to the chosen phones, or a Home Assistant notification when none are chosen."""
        targets = [t for t in self.settings.notify if self.hass.services.has_service("notify", t)]
        if not targets:
            try:
                await self.hass.services.async_call(
                    "persistent_notification", "create", {"title": title, "message": message}, blocking=False
                )
            except Exception:  # noqa: BLE001
                pass
            return
        for target in targets:
            try:
                await self.hass.services.async_call("notify", target, {"title": title, "message": message}, blocking=False)
            except Exception as ex:  # noqa: BLE001
                _LOGGER.warning("Could not notify %s: %s", target, ex)

    def _logbook(self, message: str) -> None:
        try:
            from homeassistant.components.logbook import async_log_entry

            async_log_entry(self.hass, "MeshCore remote control", message, DOMAIN)
        except Exception:  # noqa: BLE001 - the logbook is optional
            pass
