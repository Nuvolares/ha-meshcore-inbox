"""Unit tests for the message store (no Home Assistant needed)."""

import importlib.util
import pathlib
import sys

_spec = importlib.util.spec_from_file_location(
    "inbox", pathlib.Path(__file__).parent.parent / "custom_components" / "meshcore_messenger" / "inbox.py"
)
inbox_mod = importlib.util.module_from_spec(_spec)
sys.modules["inbox"] = inbox_mod  # dataclasses look the module up while the class is built
_spec.loader.exec_module(inbox_mod)
Inbox = inbox_mod.Inbox


def dm_in(text, sender="Bob", prefix="ABCDEF123456"):
    return {"message_type": "direct", "message": text, "sender_name": sender, "pubkey_prefix": prefix, "hop_count": 1}


def ch_in(text, idx=1, sender="Ann", name="Family"):
    return {"message_type": "channel", "message": text, "sender_name": sender, "channel_idx": idx, "channel": name}


def test_direct_message_counts_and_names_conversation():
    ib = Inbox()
    assert ib.add_event(dm_in("hi"), 100)
    assert ib.total_unread() == 1
    s = ib.summary("dm:abcdef123456")
    assert s["name"] == "Bob" and s["unread"] == 1 and s["last"]["text"] == "hi"


def test_public_channel_is_stored_but_not_counted_by_default():
    ib = Inbox()
    ib.add_event(ch_in("hello all", idx=0, name="Public"), 100)
    ib.add_event(ch_in("dinner?", idx=1), 101)
    assert ib.unread("ch:0") == 1 and ib.unread("ch:1") == 1
    assert ib.total_unread() == 1
    ib.notify = "all"
    assert ib.total_unread() == 2
    ib.notify = "none"
    assert ib.total_unread() == 0


def test_flood_duplicate_is_dropped_but_later_repeat_kept():
    ib = Inbox()
    assert ib.add_event(ch_in("same"), 100)
    assert ib.add_event(ch_in("same"), 101) is None
    assert ib.add_event(ch_in("same"), 100 + 500)
    assert len(ib.messages("ch:1")) == 2


def test_outgoing_message_marks_conversation_read():
    ib = Inbox()
    ib.add_event(dm_in("ping"), 100)
    ib.add_event({"message_type": "direct", "message": "pong", "outgoing": True, "pubkey_prefix": "abcdef123456",
                  "receiver_name": "Bob", "ack_received": True, "send_id": "s1"}, 101)
    assert ib.total_unread() == 0
    msgs = ib.messages("dm:abcdef123456")
    assert msgs[-1]["out"] and msgs[-1]["ack"] is True


def test_mark_read_and_new_message_after():
    ib = Inbox()
    ib.add_event(dm_in("1"), 100)
    ib.add_event(ch_in("2"), 101)
    assert ib.mark_read("ch:1") and ib.total_unread() == 1
    assert ib.mark_read() and ib.total_unread() == 0
    assert not ib.mark_read()
    ib.add_event(dm_in("3"), 102)
    assert ib.total_unread() == 1


def test_delivery_update_sets_repeater_count():
    ib = Inbox()
    ib.add_event({"message_type": "channel", "message": "out", "outgoing": True, "channel_idx": 1, "channel": "Family",
                  "send_id": "x", "repeater_count": 0}, 100)
    assert ib.update_delivery({"message_type": "channel", "channel_idx": 1, "send_id": "x", "repeater_count": 2, "outgoing": True})
    assert ib.messages("ch:1")[-1]["repeats"] == 2
    assert not ib.update_delivery({"message_type": "channel", "channel_idx": 1, "send_id": "x", "repeater_count": 2})


def test_keep_limit_and_roundtrip():
    ib = Inbox(keep=3)
    for i in range(5):
        ib.add_event(dm_in(f"m{i}"), 100 + i * 200)
    assert [m["text"] for m in ib.messages("dm:abcdef123456")] == ["m2", "m3", "m4"]
    again = Inbox.from_dict(ib.to_dict(), keep=3)
    assert again.total_unread() == 3 and again.seq == ib.seq


def test_ignores_non_chat_events():
    ib = Inbox()
    assert ib.add_event({"message_type": "direct", "message": "x"}, 1) is None
    assert ib.add_event({"message_type": "channel", "message": "", "channel_idx": 1}, 1) is None
    assert ib.add_event({"message": "x"}, 1) is None
    assert not ib.conversations


def test_room_server_author_and_newest_unread():
    ib = Inbox()
    ib.add_event({**dm_in("from room", sender="Room"), "author": "Carl"}, 100)
    ib.add_event(ch_in("later"), 101)
    newest = ib.newest_unread()
    assert newest["text"] == "later" and newest["conversation_name"] == "Family"
    assert ib.messages("dm:abcdef123456")[0]["from"] == "Carl"
