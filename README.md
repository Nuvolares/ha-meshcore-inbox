<p align="center"><img src="custom_components/meshcore_inbox/brand/icon@2x.png" width="128" alt=""></p>

# MeshCore Inbox for Home Assistant

A message inbox and message center for your [MeshCore](https://meshcore.co.uk) radio, right on your dashboards.

It works on top of the [MeshCore integration](https://github.com/meshcore-dev/meshcore-ha), which talks to the radio. MeshCore Inbox keeps the messages, counts the new ones and gives you two cards:

- **Notification tile**: shows "2 new · Bob" when messages arrive. Tap it to read them and answer.
- **Message center button**: opens the message center, where you can read every conversation and write a new message to a person or a group.

## What you need

1. A MeshCore radio with **companion** firmware (USB, Bluetooth or WiFi).
2. The **MeshCore** integration set up with that radio.

## Install

1. In Home Assistant, open **Settings → Marketplace**, add this repository (`https://github.com/Nuvolares/ha-meshcore-inbox`) and install **MeshCore Inbox**.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → MeshCore Inbox**.
4. Choose your radio and which group messages should count as new.

The cards are loaded automatically. You do not need to add a dashboard resource.

## Settings

Change these any time under **Settings → Devices & services → MeshCore Inbox → Configure**:

| Setting | What it does |
| --- | --- |
| New messages from groups | Direct messages always count as new. Choose whether group messages count too: every group, every group except **Public** (the default; Public is shared with everyone on the mesh and can be busy), or none. Every message is kept either way. |
| Messages kept per conversation | Older messages are removed once a conversation holds more than this (default 100). |
| Add people to the radio automatically | On by default. Your radio can only read direct messages from people saved on it, and the MeshCore integration only lists the radios it hears without saving them. With this on, every person whose radio announces itself is saved on yours (checked once a minute), so they can write to you. When off, a person is saved the first time you write to them. |

## The sensor

`sensor.meshcore_inbox_unread_messages` is the number of new messages. Its attributes tell you who wrote last (`latest_from`), the text (`latest_text`), and which conversations have news. Use it in automations, or in a card's visibility rule so the notification tile only shows when there is something new:

```yaml
visibility:
  - condition: numeric_state
    entity: sensor.meshcore_inbox_unread_messages
    above: 0
```

## Cards

Add them from the card picker ("MeshCore Messages (notification)" and "MeshCore Message Center"), or in YAML:

```yaml
type: custom:meshcore-inbox-card        # notification tile
name: Messages
color: blue                              # colour while there are new messages
background: none                         # none (transparent) or glass
```

```yaml
type: custom:meshcore-message-center-card   # button that opens the message center
name: Messages
icon: mdi:forum
background: glass                            # glass (default) or none
```

### In the message center

- **Conversations** are listed newest first, with a count of new messages. Opening one marks it read.
- **Answer** by typing at the bottom and pressing Enter (Shift+Enter for a new line).
- **New message** lets you pick a **group** (a channel on your radio) or a **person** (a MeshCore radio your radio has heard).
- MeshCore messages are short. The counter under the send button shows how many bytes are left: 160 for a direct message, and for a group a bit less, because your radio's name is sent in front of the text.
- **Your name** is shown at the top ("You appear as …"). It is what other people see on your messages (in groups it is sent in front of every message). Administrators can change it with **Change**; the radio then announces the new name right away. Names can be up to 31 bytes.
- **Let others find you** sends an advert: radios in reach, also through repeaters, learn your name and key so they can write to you. People only appear in your own list once your radio hears *their* advert.
- **Tap a name in a group** to see what you can do with that person: **Message privately** when your radio knows them, otherwise **Ask to connect**. That announces you and puts a short request in the message box ("@[name] I'd like to DM you…"), which you send yourself. **Mention** puts @[name] in front of your message.
- Under your own messages: **Delivered** (the other radio confirmed it), **Sent · not confirmed**, or for groups how many repeaters passed it on.

## Actions

| Action | What it does |
| --- | --- |
| `meshcore_inbox.mark_read` | Marks one conversation (or all of them) as read. |
| `meshcore_inbox.clear_conversation` | Deletes the stored messages of one conversation from Home Assistant. |

A conversation is written as `dm:` plus the first 12 characters of the other radio's key for a person, or `ch:` plus the channel number for a group (for example `ch:1`).

Sending works through the MeshCore integration's own actions, `meshcore.send_message` and `meshcore.send_channel_message`, so you can use those in automations too.

## Privacy

Messages are stored only in your Home Assistant (`.storage/meshcore_inbox`). Removing the integration deletes them.
