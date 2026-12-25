<p align="center"><img src="custom_components/meshcore_messenger/brand/icon@2x.png" width="128" alt=""></p>

# MeshCore Messenger for Home Assistant

A message inbox and message center for your [MeshCore](https://meshcore.co.uk) radio, right on your dashboards.

It works on top of the [MeshCore integration](https://github.com/meshcore-dev/meshcore-ha), which talks to the radio. MeshCore Messenger keeps the messages, counts the new ones and gives you two cards:

- **Notification tile**: shows "2 new · Bob" when messages arrive. Tap it to read them and answer.
- **Message center button**: opens the message center, where you can read every conversation and write a new message to a person or a group.

## What you need

1. A MeshCore radio with **companion** firmware (USB, Bluetooth or WiFi).
2. The **MeshCore** integration set up with that radio.

## Install

1. In Home Assistant, open **Settings → Marketplace**, add this repository (`https://github.com/Nuvolares/ha-meshcore-messenger`) and install **MeshCore Messenger**.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → MeshCore Messenger**.
4. Choose your radio and which group messages should count as new.

The cards are loaded automatically. You do not need to add a dashboard resource.

## Settings

Change these any time under **Settings → Devices & services → MeshCore Messenger → Configure → Inbox**:

| Setting | What it does |
| --- | --- |
| New messages from groups | Direct messages always count as new. Choose whether group messages count too: every group, every group except **Public** (the default; Public is shared with everyone on the mesh and can be busy), or none. Every message is kept either way. |
| Messages kept per conversation | Older messages are removed once a conversation holds more than this (default 100). |
| Add people to the radio automatically | On by default. Your radio can only read direct messages from people saved on it, and the MeshCore integration only lists the radios it hears without saving them. With this on, every person whose radio announces itself is saved on yours (checked once a minute), so they can write to you. When off, a person is saved the first time you write to them. Saving pauses once the radio's contact list is 85% full, so there is always room for the people you write to. |
| Keep the radio's firmware update off | Off by default. Turn it on when your radio runs a custom firmware build (for example one with WiFi or a fixed Bluetooth PIN). The MeshCore integration offers the stock firmware as an update; installing it would replace your build and the radio could drop off WiFi. With this on, that update entity is kept turned off, and turned off again right away if someone turns it on. |

## Groups and rooms

A **group** is a shared chat: everyone whose radio holds the group's key reads it. **Public** is the group every radio shares. A **private group** has a random key you hand out yourself; a **hashtag group** (`#name`) is open to anyone who knows its name. Your radio holds a fixed number of groups (often 8). A **room** is a server on the mesh that keeps posts for the people who log in to it.

Open the message center and tap **Groups** (administrators):

- **Create group**: your radio makes a new random key. You get the key, a link and a QR code to share. MeshCore apps can scan the code or open the link.
- **Join group**: paste a group link, or type the name and key. A hashtag group needs only its name.
- **Share** a group you are in, or **Leave** it (its messages are removed from the message center; Public can't be left).
- **Join room**: pick a room your radio has heard and type its password (empty for an open room). Its posts show up as a conversation; write there to post.

The same is in **Configure → Groups and rooms**.

## Safeguards

- **Radio contacts** (`sensor.meshcore_messenger_radio_contacts`): how many contacts are saved on your radio, with its capacity and how full it is. From 85% a repair appears under **Settings → Repairs** and saving people automatically pauses. Remove contacts you don't need (repeaters, people you never write to) to make room; the repair goes away by itself.
- **Firmware**: see "Keep the radio's firmware update off" above.
- Remote control has an hourly limit per person, a confirmation code for every change and a notice to your phone for every change (see below).

## The sensor

`sensor.meshcore_messenger_unread_messages` is the number of new messages. Its attributes tell you who wrote last (`latest_from`), the text (`latest_text`), and which conversations have news. Use it in automations, or in a card's visibility rule so the notification tile only shows when there is something new:

```yaml
visibility:
  - condition: numeric_state
    entity: sensor.meshcore_messenger_unread_messages
    above: 0
```

## Cards

Add them from the card picker ("MeshCore Messenger: new messages" and "MeshCore Messenger: message center"), or in YAML:

```yaml
type: custom:meshcore-messenger-card        # notification tile
name: Messages
color: blue                              # colour while there are new messages
background: none                         # none (transparent) or glass
```

```yaml
type: custom:meshcore-messenger-center-card   # button that opens the message center
name: Messages
icon: mdi:forum
background: glass                            # glass (default) or none
```

```yaml
type: custom:meshcore-messenger-page-card     # the whole message center as a card, best on a page of its own (panel view)
look: dusk                                    # for all three cards: theme (default) or dusk (charcoal and gold)
```

On the page card, messages count as read once somebody uses the page, not just because it is on a screen.

### In the message center

- **Conversations** are listed newest first, with a count of new messages. Opening one marks it read.
- **Answer** by typing at the bottom and pressing Enter (Shift+Enter for a new line).
- **New message** lets you pick a **group** (a channel on your radio) or a **person** (a MeshCore radio your radio has heard).
- MeshCore messages are short. The counter under the send button shows how many bytes are left: 160 for a direct message, and for a group a bit less, because your radio's name is sent in front of the text.
- **Your name** is shown at the top ("You appear as …"). It is what other people see on your messages (in groups it is sent in front of every message). Administrators can change it with **Change**; the radio then announces the new name right away. Names can be up to 31 bytes.
- **Let others find you** sends an advert: radios in reach, also through repeaters, learn your name and key so they can write to you. People only appear in your own list once your radio hears *their* advert.
- **Tap a name in a group** to see what you can do with that person: **Message privately** when your radio knows them, otherwise **Ask to connect**. That announces you and puts a short request in the message box ("@[name] I'd like to DM you…"), which you send yourself. **Mention** puts @[name] in front of your message.
- Under your own messages: **Delivered** (the other radio confirmed it), **Sent · not confirmed**, or for groups how many repeaters passed it on.

## Remote control

Allowed people can check and control your home by sending your radio a **direct message**:

> **You:** `!ha close the garage`
> **Radio:** Close Garage Door? Reply 482 to confirm (2 min).
> **You:** `482`
> **Radio:** Done: close Garage Door.

- Only messages that start with the command (`!ha` by default) go to the assistant. Every other message stays a normal message in the inbox.
- Send `!ha` alone to start a session: for a few minutes you can write without the command. `!end` stops it.
- The assistant can look things up, but it can only **propose** a change. Nothing happens until you reply with the 3-digit code the radio sends you. The code is new every time, so a recorded old reply can't confirm a new change; a wrong code cancels the change.
- Only people you allow, only device types you allow, and only devices exposed to Assist. Locks and alarms can only be locked or armed; doors, gates and garage doors can only be closed.
- Group messages never reach the assistant. In a group anyone with the group's key can write under any name; a direct message can only come from the radio whose key it names.
- Every change and every stranger who tries is reported to the phones you choose (or as a Home Assistant notification) and written to the logbook. Replies are kept short and split into numbered parts when needed (a MeshCore message holds 160 bytes).

### Set it up

1. **Make an assistant for the mesh.** In your AI integration (for example **Claude**), add a new conversation agent, for example "Mesh assistant". Under **Control Home Assistant** choose only **MeshCore remote control**. Do not give it **Assist**: that would let it switch devices directly, without the code, and MeshCore Messenger refuses such an assistant.
2. **MeshCore Messenger → Configure → Remote control:** turn it on, choose the allowed people (people your radio knows), the device types, and the assistant from step 1.
3. Write `!ha what's on?` to your radio from an allowed radio.

`switch.meshcore_messenger_remote_control` turns it on and off. `sensor.meshcore_messenger_remote_control_status` is **Ready**, **Off** or **Needs attention**; its `problem` attribute (and a repair under **Settings → Repairs**) says what is missing.

| Setting | What it does |
| --- | --- |
| Allowed people | Radios your radio knows. Remove someone here if their radio is lost. |
| Device types | Lights, switches, fans, covers, climate, locks (lock only), alarm (arm only), media players, scenes, vacuums, toggle helpers. |
| Assistant | The conversation agent from step 1. |
| Command | `!ha` by default. |
| Session length | Minutes a session started with the command alone stays open (default 5). |
| Time to confirm | Seconds to answer with the code (default 120). |
| Requests per person per hour | Each request is a call to your assistant (default 30, 0 = no limit). |
| Tell these phones | Notify actions told about every change and every refused stranger. |
| Announce changes | Also send each result to the other allowed people. |

**Keep the radio's connection private.** If your radio is connected over WiFi (TCP), anyone on your network who can reach that port can use the radio directly. Allow only your Home Assistant to reach it (router or firewall).

## Actions

| Action | What it does |
| --- | --- |
| `meshcore_messenger.mark_read` | Marks one conversation (or all of them) as read. |
| `meshcore_messenger.clear_conversation` | Deletes the stored messages of one conversation from Home Assistant. |

A conversation is written as `dm:` plus the first 12 characters of the other radio's key for a person, or `ch:` plus the channel number for a group (for example `ch:1`).

Sending works through the MeshCore integration's own actions, `meshcore.send_message` and `meshcore.send_channel_message`, so you can use those in automations too.

## Privacy

Messages are stored only in your Home Assistant (`.storage/meshcore_messenger`). Removing the integration deletes them.
