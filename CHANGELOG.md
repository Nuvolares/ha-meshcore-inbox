# Changelog

## 0.3.0 — 2026-12-21

- Tap the sender's name on a group message: **Message privately** if your radio knows that person, otherwise **Ask to connect**, which announces you and writes a short request to them in the group for you to send. **Mention** adds @[name] to your message.
- People your radio hears are now saved on the radio automatically (new setting, on by default). The MeshCore integration only lists them in Home Assistant, but the radio can only read direct messages from people saved on it, so their messages to you were lost.
- Writing to a person who was only heard nearby saves them on the radio first, so the message really goes out.

## 0.2.1 — 2026-12-21

- Passes the Home Assistant (hassfest) and HACS validation checks: clearer action field descriptions, repository topics, and the test setup fixed for newer Python versions. No change in how it works.

## 0.2.0 — 2026-12-21

- The message center shows the name you send under ("You appear as …"). Administrators can change it there: the radio is renamed and announces the new name right away.
- New "Let others find you" button: sends an advert, so radios in reach (also through repeaters) learn your name and can write to you.
- When no people have been heard yet, the new-message list explains why and how many repeaters your radio has heard.

## 0.1.1 — 2026-12-21

- Fixed: the message center opened as an empty grey screen (it stopped drawing when nothing in it had focus yet).
- Fixed: the cards now look the same as other glass cards with "frosted glass" style themes, which add their own background layer to every card.
- Fixed: the new-message count in the conversation list is a small round badge again instead of a long bar.

## 0.1.0 — 2026-12-21

First release.

- Keeps every message your MeshCore radio receives or sends (direct messages and groups) in Home Assistant, so the history survives restarts.
- `sensor.meshcore_inbox_unread_messages`: the number of new messages, with who wrote last and which conversations have news.
- Choose which group messages count as new (all, all except Public, or none). Direct messages always count.
- Notification tile card (`custom:meshcore-inbox-card`) and message center button (`custom:meshcore-message-center-card`), both opening the same message center: read, answer, and start new messages to a person or a group.
- Actions: `meshcore_inbox.mark_read`, `meshcore_inbox.clear_conversation`.
