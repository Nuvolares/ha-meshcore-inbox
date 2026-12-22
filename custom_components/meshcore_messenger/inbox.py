"""Message store and unread logic for MeshCore Messenger (no Home Assistant imports, so it is unit-tested alone).

A conversation is either a person (direct messages, key ``dm:<12-char pubkey prefix>``)
or a group (a channel, key ``ch:<channel index>``). Every message gets a running
sequence number; a conversation is read up to its ``read`` cursor, so its unread
count is the number of incoming messages with a higher number.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Which incoming group messages count as "new" in the notifications area.
NOTIFY_ALL = "all"            # every channel
NOTIFY_PRIVATE = "private"    # every channel except the busy Public one (index 0)
NOTIFY_NONE = "none"          # only direct messages
NOTIFY_CHOICES = (NOTIFY_ALL, NOTIFY_PRIVATE, NOTIFY_NONE)

PUBLIC_CHANNEL_IDX = 0
DUPLICATE_WINDOW = 120.0      # seconds: a flood packet heard twice is stored once
MAX_TEXT = 1000               # longer text is cut (MeshCore itself sends at most 160 bytes)


def dm_key(pubkey_prefix: str) -> str:
    return f"dm:{(pubkey_prefix or '')[:12].lower()}"


def ch_key(channel_idx: int) -> str:
    return f"ch:{int(channel_idx)}"


def conversation_key(event: dict[str, Any]) -> str | None:
    """Return the conversation a meshcore_message event belongs to, or None if it is no chat message."""
    kind = event.get("message_type")
    if kind == "channel":
        idx = event.get("channel_idx")
        return ch_key(idx) if isinstance(idx, int) and idx >= 0 else None
    if kind == "direct":
        prefix = event.get("pubkey_prefix") or ""
        return dm_key(prefix) if prefix else None
    return None


@dataclass
class Inbox:
    """All stored conversations. ``to_dict``/``from_dict`` give the JSON kept in .storage."""

    keep: int = 100                                   # messages kept per conversation
    notify: str = NOTIFY_PRIVATE
    seq: int = 0
    conversations: dict[str, dict[str, Any]] = field(default_factory=dict)

    # ---- persistence -------------------------------------------------

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, *, keep: int = 100, notify: str = NOTIFY_PRIVATE) -> Inbox:
        inbox = cls(keep=keep, notify=notify)
        if data:
            inbox.seq = int(data.get("seq", 0))
            inbox.conversations = {k: dict(v) for k, v in (data.get("conversations") or {}).items()}
            for conv in inbox.conversations.values():
                conv.setdefault("messages", [])
                conv.setdefault("read", 0)
        return inbox

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "conversations": self.conversations}

    # ---- adding ------------------------------------------------------

    def add_event(self, event: dict[str, Any], now: float) -> dict[str, Any] | None:
        """Store one meshcore_message event. Returns the stored message, or None when it was skipped."""
        key = conversation_key(event)
        text = event.get("message")
        if key is None or not isinstance(text, str) or not text.strip():
            return None
        outgoing = bool(event.get("outgoing"))
        is_channel = key.startswith("ch:")
        conv = self.conversations.get(key)
        if conv is None:
            conv = {"key": key, "type": "channel" if is_channel else "direct", "name": "", "messages": [], "read": 0}
            if is_channel:
                conv["channel_idx"] = int(event["channel_idx"])
            else:
                conv["pubkey_prefix"] = key[3:]
            self.conversations[key] = conv

        # Name: the channel's name, or the other person's name.
        if is_channel:
            name = event.get("channel") or f"Channel {conv['channel_idx']}"
        else:
            name = event.get("receiver_name") if outgoing else (event.get("sender_name") or "")
        if name and name not in ("Unknown",):
            conv["name"] = str(name)

        sender = event.get("sender_name") or ""
        if not outgoing and event.get("author"):     # room server: the real author
            sender = event["author"]
        text = text[:MAX_TEXT]

        # A flood message is often heard twice: keep the first copy.
        if not outgoing:
            for old in reversed(conv["messages"][-20:]):
                if now - old["ts"] > DUPLICATE_WINDOW:
                    break
                if not old["out"] and old["text"] == text and old["from"] == sender:
                    return None

        self.seq += 1
        msg: dict[str, Any] = {"id": self.seq, "ts": now, "out": outgoing, "from": str(sender), "text": text}
        if event.get("hop_count") is not None:
            msg["hops"] = event["hop_count"]
        if event.get("snr") is not None:
            msg["snr"] = event["snr"]
        if outgoing:
            if "ack_received" in event:
                msg["ack"] = event["ack_received"]
            if "repeater_count" in event:
                msg["repeats"] = event["repeater_count"]
            if event.get("send_id"):
                msg["send_id"] = event["send_id"]
            conv["read"] = self.seq          # writing in a conversation means it was read
        conv["messages"].append(msg)
        if len(conv["messages"]) > self.keep:
            del conv["messages"][: len(conv["messages"]) - self.keep]
        return msg

    def update_delivery(self, event: dict[str, Any]) -> bool:
        """Apply a later delivery update (how many repeaters heard a group message, or a DM's ack)."""
        key = conversation_key(event)
        send_id = event.get("send_id")
        conv = self.conversations.get(key or "")
        if not conv or not send_id:
            return False
        for msg in reversed(conv["messages"]):
            if msg.get("send_id") == send_id:
                changed = False
                if "repeater_count" in event and msg.get("repeats") != event["repeater_count"]:
                    msg["repeats"] = event["repeater_count"]
                    changed = True
                if "ack_received" in event and msg.get("ack") != event["ack_received"]:
                    msg["ack"] = event["ack_received"]
                    changed = True
                return changed
        return False

    # ---- reading -----------------------------------------------------

    def counts(self, key: str) -> bool:
        """True when new messages in this conversation should show up in the notifications."""
        conv = self.conversations.get(key)
        if conv is None:
            return False
        if conv["type"] == "direct":
            return True
        if self.notify == NOTIFY_ALL:
            return True
        if self.notify == NOTIFY_PRIVATE:
            return conv.get("channel_idx") != PUBLIC_CHANNEL_IDX
        return False

    def unread(self, key: str) -> int:
        conv = self.conversations.get(key)
        if conv is None:
            return 0
        return sum(1 for m in conv["messages"] if not m["out"] and m["id"] > conv["read"])

    def total_unread(self) -> int:
        return sum(self.unread(k) for k in self.conversations if self.counts(k))

    def mark_read(self, key: str | None = None) -> bool:
        """Mark one conversation (or all of them) read. Returns True if anything changed."""
        changed = False
        for k, conv in self.conversations.items():
            if key is not None and k != key:
                continue
            last = conv["messages"][-1]["id"] if conv["messages"] else conv["read"]
            if conv["read"] < last:
                conv["read"] = last
                changed = True
        return changed

    def remove(self, key: str) -> bool:
        return self.conversations.pop(key, None) is not None

    def summary(self, key: str) -> dict[str, Any]:
        conv = self.conversations[key]
        last = conv["messages"][-1] if conv["messages"] else None
        out = {k: v for k, v in conv.items() if k not in ("messages", "read")}
        out["unread"] = self.unread(key)
        out["notifies"] = self.counts(key)
        out["last"] = last
        out["last_ts"] = last["ts"] if last else 0
        return out

    def summaries(self) -> list[dict[str, Any]]:
        """Every conversation, newest activity first."""
        return sorted((self.summary(k) for k in self.conversations), key=lambda s: s["last_ts"], reverse=True)

    def messages(self, key: str) -> list[dict[str, Any]]:
        conv = self.conversations.get(key)
        return list(conv["messages"]) if conv else []

    def newest_unread(self) -> dict[str, Any] | None:
        """The newest unread message that counts, with its conversation's name, for the tile's status line."""
        best = None
        for key, conv in self.conversations.items():
            if not self.counts(key):
                continue
            for m in reversed(conv["messages"]):
                if m["out"] or m["id"] <= conv["read"]:
                    continue
                if best is None or m["id"] > best["id"]:
                    best = {**m, "conversation": key, "conversation_name": conv.get("name") or key}
                break
        return best
