import test from "node:test";
import assert from "node:assert/strict";
import { askText, byteLength, byteLimit, deliveryText, dmKey, esc, fmtTime, mention, personByName, preview, recipients, tileState } from "../custom_components/meshcore_messenger/frontend/meshcore-messenger-card.js";

test("byte limits follow the firmware", () => {
  assert.equal(byteLength("hé"), 3);
  assert.equal(byteLimit("dm:abc", "Nuvolares Homebase"), 160);
  assert.equal(byteLimit("ch:1", "Nuvolares Homebase"), 140);
});

test("escaping", () => {
  assert.equal(esc(`<b a="1">&'`), "&lt;b a=&quot;1&quot;&gt;&amp;&#39;");
});

test("keys and previews", () => {
  assert.equal(dmKey("ABCDEF1234567890"), "dm:abcdef123456");
  assert.equal(preview({ type: "channel", last: { from: "Ann", text: "hi", out: false } }), "Ann: hi");
  assert.equal(preview({ type: "direct", last: { text: "yo", out: true } }), "You: yo");
  assert.equal(preview({ type: "direct", last: null }), "No messages yet");
});

test("delivery and tile texts", () => {
  assert.equal(deliveryText({ ack: true }, false), "Delivered");
  assert.equal(deliveryText({ ack: false }, false), "Sent · not confirmed");
  assert.equal(deliveryText({ repeats: 1 }, true), "Sent · heard by 1 repeater");
  assert.equal(deliveryText({ pending: true }, true), "Sending…");
  assert.equal(deliveryText({ pending: true, error: "too long" }, false), "Not sent: too long");
  assert.equal(tileState({ state: "2", attributes: { latest_from: "Bob" } }), "2 new · Bob");
  assert.equal(tileState({ state: "0", attributes: {} }), "No new messages");
  assert.equal(tileState(undefined), "Not set up");
});

test("recipients: groups, people (no repeaters), added first", () => {
  const r = recipients(
    [
      { adv_name: "Zed", type: 1, pubkey_prefix: "aa11", added_to_node: true },
      { adv_name: "Amy", type: 1, pubkey_prefix: "bb22", added_to_node: false },
      { adv_name: "Hilltop", type: 2, pubkey_prefix: "cc33" },
      { adv_name: "Club", type: 3, public_key: "DD44EE55FF66AA77" },
    ],
    [{ channel_idx: 0, channel_name: "Public" }, { channel_idx: 1, channel_name: "" }],
  );
  assert.deepEqual(r.groups.map((g) => g.key), ["ch:0"]);
  assert.deepEqual(r.people.map((p) => p.name), ["Club", "Zed", "Amy"]);
  assert.equal(r.people[0].key, "dm:dd44ee55ff66");
  assert.equal(r.repeaters, 1);
});

test("time format", () => {
  const now = Date.UTC(2026, 11, 21, 18, 0) / 1000;
  assert.match(fmtTime(now - 60, now, "en-US"), /\d:\d\d/);
  assert.match(fmtTime(now - 40 * 86400, now, "en-US"), /Nov/);
});

test("asking a group member to connect", () => {
  assert.equal(mention("Ann"), "@[Ann] ");
  // fits a group message even with the longest name on both sides (31 bytes each)
  const longest = "x".repeat(31);
  assert.ok(byteLength(askText(longest)) <= byteLimit("ch:0", longest), byteLength(askText(longest)));
  const people = [{ name: "Ann", key: "dm:aaa", room: false }, { name: "Club", key: "dm:bbb", room: true }];
  assert.equal(personByName(people, "Ann").key, "dm:aaa");
  assert.equal(personByName(people, "Club"), null);
  assert.equal(personByName(people, "Bob"), null);
});

test("group forms", async () => {
  const { isGroupKey, joinProblem, contactsText } = await import("../custom_components/meshcore_messenger/frontend/meshcore-messenger-card.js");
  assert.ok(isGroupKey("000102030405060708090a0b0c0d0e0f"));
  assert.ok(isGroupKey("00010203 04050607-08090a0b:0c0d0e0f"));
  assert.ok(!isGroupKey("abc"));
  assert.equal(joinProblem("#hike", ""), "");
  assert.equal(joinProblem("meshcore://channel/add?name=X&secret=00", ""), "");
  assert.equal(joinProblem("Club", "000102030405060708090a0b0c0d0e0f"), "");
  assert.match(joinProblem("Club", ""), /needs its key/);
  assert.match(joinProblem("Club", "zz"), /32 characters/);
  assert.match(joinProblem("", ""), /name/);
  assert.equal(contactsText({ saved: 12, max: 350, percent: 3, state: "ok" }), "12 of 350 contacts saved on your radio (3%)");
  assert.match(contactsText({ saved: 300, max: 350, percent: 86, state: "nearly_full" }), /nearly full/);
  assert.equal(contactsText({ saved: null }), "");
});
