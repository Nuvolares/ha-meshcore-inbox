# Changelog

## 0.1.0 — 2026-12-21

First release.

- Keeps every message your MeshCore radio receives or sends (direct messages and groups) in Home Assistant, so the history survives restarts.
- `sensor.meshcore_inbox_unread_messages`: the number of new messages, with who wrote last and which conversations have news.
- Choose which group messages count as new (all, all except Public, or none). Direct messages always count.
- Notification tile card (`custom:meshcore-inbox-card`) and message center button (`custom:meshcore-message-center-card`), both opening the same message center: read, answer, and start new messages to a person or a group.
- Actions: `meshcore_inbox.mark_read`, `meshcore_inbox.clear_conversation`.
