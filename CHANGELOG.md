# Changelog

## 0.7.1 — 2026-12-25

- The first look at the radio after a start didn't run ("is not the running loop" in the log). The regular checks were not affected.

## 0.7.0 — 2026-12-25

- **New card: the whole message center as a page** (`custom:meshcore-messenger-page-card`): conversations on one side, the open one on the other, and one at a time on phones. Messages only count as read while somebody uses the page, so a tablet on the wall doesn't hide new ones.
- **`look: dusk`** for all cards and the message center: charcoal and gold, to match the [Dusk dashboard](https://github.com/Nuvolares/ha-dusk-dashboard).

## 0.6.0 — 2026-12-22

- **Groups and rooms.** In the message center tap **Groups**: create a private group (random key, shared as key, link or QR code), join a group (link, name and key, or just #hashtag), share or leave a group, and join a room (log in with its password). The same is in **Configure → Groups and rooms**.
- **Safeguards, so you don't have to remember:**
  - New sensor `sensor.meshcore_messenger_radio_contacts`: saved contacts and the radio's capacity. From 85% full a repair explains what to do, and saving people automatically pauses.
  - New setting **Keep the radio's firmware update off** (Configure → Inbox) for radios with a custom firmware build: the MeshCore integration's firmware update for your radio stays turned off, and is turned off again right away if someone turns it on.

## 0.5.0 — 2026-12-22

- **Renamed to MeshCore Messenger** (it does more than keep an inbox now: messages, a message center and remote control). Everything was renamed, the internal name too:
  - Integration `meshcore_messenger`, repository `Nuvolares/ha-meshcore-messenger` (the old address forwards).
  - Entities `sensor.meshcore_messenger_unread_messages`, `sensor.meshcore_messenger_remote_control_status`, `switch.meshcore_messenger_remote_control`.
  - Cards `custom:meshcore-messenger-card` and `custom:meshcore-messenger-center-card`; actions `meshcore_messenger.mark_read` and `meshcore_messenger.clear_conversation`.
  - The assistant tool set is now `meshcore_messenger_remote`: choose "MeshCore remote control" again in your mesh assistant's settings.
- **Moving over from MeshCore Inbox:** set up MeshCore Messenger, then delete MeshCore Inbox. Your stored conversations are taken over automatically the first time MeshCore Messenger starts. Settings are not: choose them again under Configure. Change cards and automations to the new names.

## 0.4.0 — 2026-12-22

- **Remote control over direct messages.** Allowed people write `!ha <request>` to your radio and your assistant (for example Claude) answers in short messages. It can look things up and propose changes; a change only happens after the person replies with a fresh 3-digit code. `!ha` alone starts a session without the command, `!end` stops it.
- Only chosen people (by their radio's key), chosen device types and devices exposed to Assist. Locks and alarms only lock or arm; doors, gates and garage doors only close. Group messages never reach the assistant.
- New "MeshCore remote control" tool set for conversation agents. An assistant that could also switch devices directly (normal Assist control) is refused, with a repair that explains why.
- New entities: `switch.meshcore_inbox_remote_control` and `sensor.meshcore_inbox_remote_control_status`. Changes and refused strangers are sent to the phones you choose and written to the logbook.
- **Configure** now opens a menu: **Inbox** (the earlier settings) and **Remote control**.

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
