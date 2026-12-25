/*
 * MeshCore Messenger cards (served by the meshcore_messenger integration)
 *
 * Notification tile — shows how many new messages arrived; tap to read and answer them:
 *   type: custom:meshcore-messenger-card
 *   name: Messages                      # optional
 *   icon: mdi:message-badge             # optional
 *   color: blue                         # optional, any HA colour name or CSS colour
 *   background: none                    # none (transparent, like a tile inside a list) or glass
 *
 * Message center button — opens the message center to write to a person or a group:
 *   type: custom:meshcore-messenger-center-card
 *   name: Messages                      # optional
 *   icon: mdi:forum                     # optional
 *   background: glass                   # glass (default) or none
 *
 * Both need the MeshCore Messenger integration (Settings → Devices & services). Messages are sent
 * through the MeshCore integration's own actions (meshcore.send_message / send_channel_message).
 */

const VERSION = "0.7.0";
const DOMAIN = "meshcore_messenger";
const ENTITY = "sensor.meshcore_messenger_unread_messages";
const TEXT_MAX_BYTES = 160; // MeshCore firmware MAX_TEXT_LEN
const Base = typeof HTMLElement !== "undefined" ? HTMLElement : class {};

/* ------------------------------------------------------------------ */
/* Pure helpers (exported for tests)                                  */
/* ------------------------------------------------------------------ */

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

export function byteLength(text) {
  return new TextEncoder().encode(text ?? "").length;
}

/** How many bytes a message to this conversation may have (a group message also carries "<radio name>: "). */
export function byteLimit(convKey, radioName) {
  if (String(convKey).startsWith("ch:")) return TEXT_MAX_BYTES - byteLength(`${radioName || ""}: `);
  return TEXT_MAX_BYTES;
}

export function dmKey(prefix) {
  return `dm:${String(prefix || "").slice(0, 12).toLowerCase()}`;
}

export function chKey(idx) {
  return `ch:${Number(idx)}`;
}

/** "14:05" today, "Mon 14:05" this week, else "Dec 3". `ts` and `now` are in seconds. */
export function fmtTime(ts, now = Date.now() / 1000, locale = undefined) {
  const d = new Date(ts * 1000);
  const n = new Date(now * 1000);
  const time = d.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit" });
  if (d.toDateString() === n.toDateString()) return time;
  if (now - ts < 6 * 86400) return `${d.toLocaleDateString(locale, { weekday: "short" })} ${time}`;
  return d.toLocaleDateString(locale, { month: "short", day: "numeric" });
}

/** One-line preview of a conversation's last message. */
export function preview(conv) {
  const m = conv && conv.last;
  if (!m) return "No messages yet";
  if (m.out) return `You: ${m.text}`;
  if (conv.type === "channel" && m.from) return `${m.from}: ${m.text}`;
  return m.text;
}

/** Status line under one of your own messages. */
export function deliveryText(msg, isChannel) {
  if (msg.pending) return msg.error ? `Not sent: ${msg.error}` : "Sending…";
  if (isChannel) {
    if (typeof msg.repeats === "number") return msg.repeats ? `Sent · heard by ${msg.repeats} repeater${msg.repeats === 1 ? "" : "s"}` : "Sent · no repeater heard it yet";
    return "Sent";
  }
  if (msg.ack === true) return "Delivered";
  if (msg.ack === false) return "Sent · not confirmed";
  return "Sent";
}

/** Status line of the notification tile. */
export function tileState(stateObj) {
  if (!stateObj) return "Not set up";
  const n = Number(stateObj.state) || 0;
  if (!n) return "No new messages";
  const from = stateObj.attributes.latest_from;
  return from ? `${n} new · ${from}` : `${n} new`;
}

/** The people and groups you can write to, from meshcore.get_contacts / get_channels. */
export function recipients(contacts, channels) {
  const groups = (channels || [])
    .filter((c) => c && c.channel_name)
    .map((c) => ({ key: chKey(c.channel_idx), name: c.channel_name, type: "channel", channel_idx: c.channel_idx }));
  const people = (contacts || [])
    .filter((c) => c && (c.type === 1 || c.type === 3) && (c.pubkey_prefix || c.public_key))
    .map((c) => ({
      key: dmKey(c.pubkey_prefix || c.public_key),
      name: c.adv_name || (c.pubkey_prefix || c.public_key).slice(0, 8),
      type: "direct",
      room: c.type === 3,
      added: c.added_to_node !== false,
      pubkey_prefix: String(c.pubkey_prefix || c.public_key).slice(0, 12).toLowerCase(),
    }))
    .sort((a, b) => (b.added - a.added) || a.name.localeCompare(b.name));
  const repeaters = (contacts || []).filter((c) => c && c.type === 2).length;
  return { groups, people, repeaters };
}

/** A person you can write to whose advertised name is exactly this. */
export function personByName(people, name) {
  return (people || []).find((p) => !p.room && p.name === name) || null;
}

/** How MeshCore apps mention someone in a group. */
export function mention(name) {
  return `@[${name}] `;
}

/** The group message that asks someone to announce themselves, so you can write to them directly. */
export function askText(name) {
  return `${mention(name)}I'd like to DM you. I just sent an advert, could you send yours?`;
}

/** True for 32 hex characters (a group key), ignoring spaces, dashes and colons. */
export function isGroupKey(text) {
  return /^[0-9a-fA-F]{32}$/.test(String(text || "").replace(/[\s:-]/g, ""));
}

/** What "Join" needs: a share link, a #hashtag name, or a name plus a key. Returns an error text or "". */
export function joinProblem(name, key) {
  name = String(name || "").trim();
  key = String(key || "").trim();
  if (!name && !key) return "Type the group's name, or paste its link.";
  if (/^meshcore:\/\/channel/i.test(name) || /^meshcore:\/\/channel/i.test(key)) return "";
  if (!name) return "Type the group's name.";
  if (byteLength(name) > 31) return "Use at most 31 characters.";
  if (key) return isGroupKey(key) ? "" : "The key is 32 characters, 0-9 and a-f.";
  return name.startsWith("#") && name.length > 1 ? "" : "A private group needs its key. Hashtag groups (#name) don't.";
}

/** "12 of 350 contacts saved" line, or "" when unknown. */
export function contactsText(c) {
  if (!c || c.saved == null) return "";
  if (!c.max) return `${c.saved} contacts saved on your radio`;
  const warn = c.state === "full" ? " · full" : c.state === "nearly_full" ? " · nearly full" : "";
  return `${c.saved} of ${c.max} contacts saved on your radio (${c.percent}%)${warn}`;
}

function colorVar(c) {
  if (!c) return "var(--blue-color, #2196f3)";
  if (/^(#|rgb|hsl|var\()/.test(c)) return c;
  return `var(--${c}-color, ${c})`;
}

/* ------------------------------------------------------------------ */
/* Shared state (one per browser tab)                                 */
/* ------------------------------------------------------------------ */

const hub = {
  hass: null,
  data: null,
  error: null,
  rev: undefined,
  listeners: new Set(),
  setHass(hass) {
    this.hass = hass;
    const st = hass.states[ENTITY];
    const rev = st ? `${st.attributes.revision}/${st.state}` : null;
    if (rev !== this.rev) {
      this.rev = rev;
      if (st) this.reload();
      else { this.error = "MeshCore Messenger is not set up"; this.emit(); }
    }
  },
  async reload() {
    if (!this.hass) return;
    try {
      this.data = await this.hass.callWS({ type: `${DOMAIN}/conversations` });
      this.error = null;
    } catch (e) {
      this.error = e.message || String(e);
    }
    this.emit();
  },
  emit() {
    for (const fn of this.listeners) fn();
  },
  conv(key) {
    return (this.data?.conversations || []).find((c) => c.key === key);
  },
  radioName() {
    return this.data?.radio_name || "";
  },
};

/* ------------------------------------------------------------------ */
/* Cards                                                              */
/* ------------------------------------------------------------------ */

const TILE_CSS = `
:host { display: block; height: 100%; }
ha-card {
  height: 100%; box-sizing: border-box; cursor: pointer; user-select: none; -webkit-user-select: none; overflow: hidden;
  border-radius: 18px; --ha-card-border-width: 0px; -webkit-tap-highlight-color: transparent;
  transition: box-shadow .15s ease, border-color .15s ease, transform .1s ease;
}
/* !important and no ::before: themes (e.g. card-mod "frosted glass" themes) add their own card background layer */
ha-card.glass {
  background: rgba(38, 40, 52, 0.55) !important; backdrop-filter: blur(20px) saturate(1.6) !important; -webkit-backdrop-filter: blur(20px) saturate(1.6) !important;
  border: 0.5px solid rgba(255,255,255,0.14) !important; border-radius: 18px !important;
  box-shadow: 0 8px 32px rgba(0,0,0,0.4), 0 1px 0 rgba(255,255,255,0.06) inset !important;
}
ha-card.glass:hover { border-color: rgba(106,116,211,0.45) !important; box-shadow: 0 12px 40px rgba(0,0,0,0.5) !important; }
ha-card.none { background: none !important; backdrop-filter: none !important; -webkit-backdrop-filter: none !important; box-shadow: none !important; border: 0 !important; }
ha-card::before { content: none !important; background: none !important; backdrop-filter: none !important; -webkit-backdrop-filter: none !important; }
ha-card:active { transform: scale(0.972) !important; box-shadow: 0 3px 14px rgba(0,0,0,0.35) !important; }
.content { height: 100%; box-sizing: border-box; padding: 10px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; text-align: center; }
.icon { --tc: var(--state-inactive-color, #8a8fa3); position: relative; width: 36px; height: 36px; border-radius: 50%; flex: none; display: flex; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--tc) 20%, transparent); color: var(--tc); }
.icon ha-icon { --mdc-icon-size: 24px; }
.on .icon { --tc: var(--mc-color); }
.on .icon ha-icon { animation: nudge 2.4s ease-in-out infinite; }
.still .icon ha-icon { animation: none; }
@keyframes nudge { 0%, 80%, 100% { transform: rotate(0); } 85% { transform: rotate(-12deg); } 90% { transform: rotate(10deg); } 95% { transform: rotate(-6deg); } }
.badge { position: absolute; top: -4px; right: -8px; min-width: 18px; height: 18px; padding: 0 5px; box-sizing: border-box; border-radius: 9px;
  background: var(--error-color, #db4437); color: #fff; font-size: 11px; font-weight: 600; line-height: 18px; text-align: center; }
.badge[hidden] { display: none; }
.info { min-width: 0; max-width: 100%; display: flex; flex-direction: column; }
.name { font-size: 14px; font-weight: 500; line-height: 20px; letter-spacing: .1px; color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sub { font-size: 12px; line-height: 16px; letter-spacing: .4px; color: var(--primary-text-color); opacity: .75; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sub[hidden] { display: none; }
`;

class TileBase extends Base {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._onHub = () => this._render();
  }

  connectedCallback() {
    hub.listeners.add(this._onHub);
    this._render();
  }

  disconnectedCallback() {
    hub.listeners.delete(this._onHub);
  }

  set hass(hass) {
    this._hass = hass;
    hub.setHass(hass);
    this._render();
  }

  getCardSize() {
    return 2;
  }

  _build() {
    const bg = this._config.background || this.constructor.defaultBackground;
    this.shadowRoot.innerHTML = `<style>${TILE_CSS}${this._config.look === "dusk" ? DUSK_VARS + DUSK_TILE : ""}</style>
      <ha-card class="${bg === "glass" ? "glass" : "none"}" role="button" tabindex="0">
        <div class="content" style="--mc-color:${colorVar(this._config.color)}">
          <div class="icon"><ha-icon></ha-icon><span class="badge" hidden></span></div>
          <div class="info"><span class="name"></span><span class="sub"></span></div>
        </div>
      </ha-card>`;
    const card = this.shadowRoot.querySelector("ha-card");
    card.addEventListener("click", () => this._tap());
    card.addEventListener("keydown", (ev) => (ev.key === "Enter" || ev.key === " ") && (ev.preventDefault(), this._tap()));
    this._built = true;
  }
}

class MeshCoreMessengerCard extends TileBase {
  static defaultBackground = "none";

  static getStubConfig() {
    return { name: "Messages" };
  }

  static getConfigElement() {
    return document.createElement("meshcore-messenger-card-editor");
  }

  getGridOptions() {
    return { columns: 3, rows: 2, min_columns: 2, min_rows: 2 };
  }

  setConfig(config) {
    this._config = { name: "Messages", icon: "", ...config };
    this._built = false;
    this._render();
  }

  _render() {
    if (!this._config) return;
    if (!this._built) this._build();
    const st = this._hass?.states[ENTITY];
    const n = Number(st?.state) || 0;
    const root = this.shadowRoot;
    root.querySelector(".content").classList.toggle("on", n > 0);
    root.querySelector("ha-icon").icon = this._config.icon || (n ? "mdi:message-badge" : "mdi:message-outline");
    root.querySelector(".name").textContent = this._config.name;
    const sub = tileState(st);
    root.querySelector(".sub").textContent = sub;
    root.querySelector("ha-card").title = st?.attributes.latest_text ? `${sub}: ${st.attributes.latest_text}` : sub;
  }

  _tap() {
    // One conversation with news: open it straight away. Otherwise show the list.
    const withNews = (hub.data?.conversations || []).filter((c) => c.unread && c.notifies);
    MessageCenter.open({ look: this._config.look, ...(withNews.length === 1 ? { conversation: withNews[0].key } : {}) });
  }
}

class MeshCoreMessengerCenterCard extends TileBase {
  static defaultBackground = "glass";

  static getStubConfig() {
    return { name: "Messages" };
  }

  static getConfigElement() {
    return document.createElement("meshcore-messenger-center-card-editor");
  }

  getGridOptions() {
    return { columns: 4, rows: 2, min_columns: 2, min_rows: 2 };
  }

  setConfig(config) {
    this._config = { name: "Messages", icon: "mdi:forum", color: "indigo", ...config };
    this._built = false;
    this._render();
  }

  _render() {
    if (!this._config) return;
    if (!this._built) this._build();
    const st = this._hass?.states[ENTITY];
    const n = Number(st?.state) || 0;
    const root = this.shadowRoot;
    root.querySelector(".content").classList.add("on", "still");
    root.querySelector("ha-icon").icon = this._config.icon;
    root.querySelector(".name").textContent = this._config.name;
    root.querySelector(".sub").hidden = true;
    const badge = root.querySelector(".badge");
    badge.hidden = !n;
    badge.textContent = n > 99 ? "99+" : String(n);
    root.querySelector("ha-card").title = n ? `${this._config.name}: ${tileState(st)}` : `${this._config.name}: write to a person or a group`;
  }

  _tap() {
    const has = (hub.data?.conversations || []).length > 0;
    MessageCenter.open({ look: this._config.look, ...(has ? {} : { compose: true }) });
  }
}

/* ------------------------------------------------------------------ */
/* Message center popup                                               */
/* ------------------------------------------------------------------ */

const POP_CSS = `
:host { --mc-accent: rgb(106,116,211); --mc-line: rgba(255,255,255,0.1); --mc-soft: color-mix(in srgb, var(--primary-text-color) 7%, transparent); }
* { box-sizing: border-box; }
button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer; -webkit-tap-highlight-color: transparent; }
button:focus-visible, textarea:focus-visible, input:focus-visible { outline: 2px solid var(--mc-accent); outline-offset: 1px; }
.back { position: fixed; inset: 0; z-index: 9; background: rgba(0,0,0,.5); animation: fade .15s ease; }
.dlg { position: fixed; z-index: 10; left: 50%; top: 50%; transform: translate(-50%, -50%);
  width: min(880px, calc(100vw - 48px)); height: min(680px, calc(100vh - 48px)); display: flex; flex-direction: column; overflow: hidden;
  background: rgba(30, 32, 44, 0.92); backdrop-filter: blur(24px) saturate(1.6); -webkit-backdrop-filter: blur(24px) saturate(1.6);
  border: 0.5px solid rgba(255,255,255,0.14); border-radius: 18px; box-shadow: 0 16px 48px rgba(0,0,0,.5);
  color: var(--primary-text-color); font-family: var(--ha-font-family-body, Roboto, sans-serif); animation: fade .18s ease; }
.top { display: flex; align-items: center; gap: 8px; padding: 12px 14px 12px 18px; border-bottom: 1px solid var(--mc-line); flex: none; }
.top h2 { flex: 1; margin: 0; font-size: 1.15rem; font-weight: 500; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ibtn { width: 40px; height: 40px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; flex: none; }
.ibtn:hover { background: var(--mc-soft); }
.ibtn ha-icon { --mdc-icon-size: 22px; }
.pill { display: inline-flex; align-items: center; gap: 6px; height: 36px; padding: 0 14px; border-radius: 18px; background: var(--mc-accent); color: #fff; font-weight: 500; flex: none; }
.pill ha-icon { --mdc-icon-size: 18px; }
.pill:hover { filter: brightness(1.1); }
.pill:disabled { opacity: .45; filter: none; cursor: default; }
.body { flex: 1; display: flex; min-height: 0; }
.list { width: 300px; flex: none; border-right: 1px solid var(--mc-line); overflow-y: auto; padding: 6px; }
.pane { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.row { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px; border-radius: 12px; text-align: left; }
.row:hover { background: var(--mc-soft); }
.row.sel { background: color-mix(in srgb, var(--mc-accent) 22%, transparent); }
.av { width: 40px; height: 40px; border-radius: 50%; flex: none; display: flex; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--mc-accent) 22%, transparent); color: var(--mc-accent); }
.av.ch { background: color-mix(in srgb, #26a69a 22%, transparent); color: #4db6ac; }
.av ha-icon { --mdc-icon-size: 22px; }
.rt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.rn { display: flex; gap: 8px; align-items: baseline; }
.rn b { flex: 1; min-width: 0; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rn small { color: var(--secondary-text-color); font-size: 12px; flex: none; }
.rp { display: flex; gap: 8px; align-items: center; color: var(--secondary-text-color); font-size: 13px; }
.rp .pv { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.row.new .rp .pv { color: var(--primary-text-color); }
.row.new .rn b { font-weight: 700; }
.cnt { min-width: 20px; height: 20px; padding: 0 6px; border-radius: 10px; background: var(--mc-accent); color: #fff; font-size: 12px; font-weight: 600; line-height: 20px; text-align: center; flex: none; }
.cnt.quiet { background: rgba(255,255,255,0.18); }
.sect { padding: 14px 10px 6px; font-size: 12px; font-weight: 600; letter-spacing: .6px; text-transform: uppercase; color: var(--secondary-text-color); }
.empty { margin: auto; padding: 24px; text-align: center; color: var(--secondary-text-color); max-width: 360px; line-height: 1.5; }
.empty ha-icon { --mdc-icon-size: 48px; opacity: .5; display: block; margin: 0 auto 10px; }
.thead { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-bottom: 1px solid var(--mc-line); flex: none; }
.thead .rt b { font-weight: 500; }
.thead .rt small { color: var(--secondary-text-color); font-size: 12px; }
.msgs { flex: 1; overflow-y: auto; padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
.m { max-width: 78%; display: flex; flex-direction: column; gap: 3px; align-self: flex-start; }
.m.out { align-self: flex-end; align-items: flex-end; }
.who { font-size: 12px; color: #4db6ac; font-weight: 500; padding: 2px 6px; margin: 0 -2px; border-radius: 8px; align-self: flex-start; text-align: left; }
.who:hover, .who[aria-expanded="true"] { background: color-mix(in srgb, #4db6ac 18%, transparent); }
.whoopts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 2px 0 4px; }
.whoopts .link { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; }
.whoopts ha-icon { --mdc-icon-size: 16px; }
.wn { flex-basis: 100%; font-size: 12px; color: var(--secondary-text-color); padding: 0 4px; line-height: 1.4; }
.bub { padding: 9px 13px; border-radius: 16px 16px 16px 4px; background: rgba(255,255,255,0.08); border: 0.5px solid rgba(255,255,255,0.1);
  white-space: pre-wrap; word-break: break-word; line-height: 1.4; }
.m.out .bub { border-radius: 16px 16px 4px 16px; background: color-mix(in srgb, var(--mc-accent) 70%, transparent); border-color: transparent; color: #fff; }
.m.unread .bub { border-color: color-mix(in srgb, var(--mc-accent) 70%, transparent); }
.m.pending .bub { opacity: .7; }
.m.failed .bub { background: color-mix(in srgb, var(--error-color, #db4437) 45%, transparent); }
.meta { font-size: 11px; color: var(--secondary-text-color); padding: 0 4px; }
.m.failed .meta { color: var(--error-color, #db4437); }
.compose { flex: none; border-top: 1px solid var(--mc-line); padding: 10px 12px 12px; display: flex; gap: 10px; align-items: flex-end; }
.compose textarea { flex: 1; resize: none; min-height: 44px; max-height: 140px; padding: 11px 14px; border-radius: 22px; border: 1px solid var(--mc-line);
  background: rgba(0,0,0,0.25); color: var(--primary-text-color); font: inherit; line-height: 1.4; }
.compose .side { display: flex; flex-direction: column; align-items: center; gap: 4px; }
.compose small { font-size: 11px; color: var(--secondary-text-color); }
.compose small.over { color: var(--error-color, #db4437); font-weight: 600; }
.send { width: 44px; height: 44px; border-radius: 50%; background: var(--mc-accent); color: #fff; display: flex; align-items: center; justify-content: center; }
.send:disabled { opacity: .4; cursor: default; }
.send ha-icon { --mdc-icon-size: 22px; }
.search { margin: 10px 12px 4px; display: flex; align-items: center; gap: 8px; padding: 0 12px; height: 42px; border-radius: 21px; border: 1px solid var(--mc-line); background: rgba(0,0,0,0.25); }
.search input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: var(--primary-text-color); font: inherit; }
.picker { flex: 1; overflow-y: auto; padding: 0 6px 10px; }
.hint { padding: 6px 10px 12px; font-size: 12px; color: var(--secondary-text-color); line-height: 1.45; }
.tag { font-size: 11px; padding: 1px 7px; border-radius: 8px; background: rgba(255,255,255,0.12); color: var(--secondary-text-color); flex: none; }
.me { display: flex; align-items: center; gap: 10px; padding: 8px 18px; border-bottom: 1px solid var(--mc-line); flex: none; font-size: 13px; color: var(--secondary-text-color); flex-wrap: wrap; }
.me ha-icon { --mdc-icon-size: 20px; color: var(--mc-accent); flex: none; }
.me .mt { flex: 1; min-width: 160px; }
.me b { color: var(--primary-text-color); font-weight: 500; }
.me em { font-style: normal; color: #4db6ac; }
.me input { flex: 1; min-width: 140px; height: 32px; padding: 0 12px; border-radius: 16px; border: 1px solid var(--mc-accent); background: rgba(0,0,0,0.25); color: var(--primary-text-color); font: inherit; }
.me small { font-size: 11px; }
.me small.over { color: var(--error-color, #db4437); font-weight: 600; }
.link { color: var(--mc-accent); font-weight: 500; padding: 4px 6px; border-radius: 8px; filter: brightness(1.35); }
.link:hover { background: var(--mc-soft); }
.link.strong { background: var(--mc-accent); color: #fff; filter: none; padding: 4px 12px; }
.link:disabled { opacity: .45; cursor: default; }
.err { margin: 8px 14px 0; padding: 8px 12px; border-radius: 10px; background: color-mix(in srgb, var(--error-color, #db4437) 22%, transparent); font-size: 13px; }
.backbtn { display: none; }
.pill.alt { background: var(--mc-soft); color: var(--primary-text-color); }
.gpane { flex: 1; overflow-y: auto; padding: 8px 16px 16px; }
.gpane .row { cursor: default; }
.gpane .row .acts { display: flex; gap: 4px; flex: none; }
.gform { display: flex; flex-direction: column; gap: 10px; padding: 12px; margin: 4px 0 8px; border-radius: 14px; background: var(--mc-soft); }
.gform label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--secondary-text-color); }
.gform input, .gform select { height: 40px; padding: 0 12px; border-radius: 12px; border: 1px solid var(--mc-line); background: rgba(0,0,0,0.25); color: var(--primary-text-color); font: inherit; }
.gform .btns { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
.gform .note { font-size: 12px; color: var(--secondary-text-color); line-height: 1.45; }
.gform .warn { color: var(--error-color, #db4437); }
.keybox { font-family: var(--ha-font-family-code, monospace); font-size: 13px; word-break: break-all; padding: 8px 10px; border-radius: 10px; background: rgba(0,0,0,0.3); user-select: all; }
.qr { align-self: center; background: #fff; padding: 8px; border-radius: 10px; }
.gacts { display: flex; gap: 8px; flex-wrap: wrap; padding: 6px 0 4px; }
.cap { font-size: 12px; color: var(--secondary-text-color); padding: 14px 10px 0; line-height: 1.45; }
.cap.warn { color: var(--error-color, #db4437); }
@media (max-width: 720px) {
  .dlg:not(.page) { left: 0; top: 0; transform: none; width: 100vw; height: 100%; border-radius: 0; border: 0;
    padding-top: env(safe-area-inset-top); padding-bottom: env(safe-area-inset-bottom); }
}
.narrow .list { width: 100%; border-right: 0; }
.narrow .body.thread .list, .narrow .body.picking .list { display: none; }
.narrow .body.home .pane { display: none; }
.narrow .backbtn:not([hidden]) { display: inline-flex; }
.narrow .m { max-width: 88%; }
.bar { display: contents; }
/* the page card: the same, without a window around it */
:host([page]) { display: block; height: 100%; }
.dlg.page { position: relative; z-index: 0; left: 0; top: 0; transform: none; width: 100%; height: 100%; animation: none; box-shadow: none; backdrop-filter: none; -webkit-backdrop-filter: none;
  background: var(--ha-card-background, var(--card-background-color, #1c1e28)); border-radius: var(--ha-card-border-radius, 12px); }
.page:not(.narrow) .bar { display: flex; align-items: center; border-bottom: 1px solid var(--mc-line); flex: none; }
.page:not(.narrow) .top { order: 1; border: 0; } .page:not(.narrow) .me { flex: 1; min-width: 0; border: 0; }
.page .home-title { visibility: hidden; } /* the page has its own title */
.page.narrow .bar:has(+ .thread) .me, .page.narrow .bar:has(+ .picking) .me { display: none; }
@keyframes fade { from { opacity: 0; } }
`;

/* look: dusk, the charcoal and gold of the Dusk dashboard */
const DUSK_VARS = `
:host {
  --primary-color: #f2ce78; --accent-color: #c3b2f5; --primary-text-color: #edf1f6; --secondary-text-color: #a9b3bf; --divider-color: rgba(255,255,255,.1); --error-color: #ff8b82;
  --dk-panel: linear-gradient(135deg, #46484c, #24262a); --dk-btn: linear-gradient(155deg, rgba(110,113,118,.5), rgba(78,81,86,.5) 42%, rgba(48,50,54,.62));
  --dk-gold: linear-gradient(105deg, #ffe7a3, #e9c569 55%, #c9a24b); --dk-lift: inset 0 1px 0 rgba(255,255,255,.14), inset 0 -1px 0 rgba(0,0,0,.35), 0 3px 8px rgba(0,0,0,.28); --dk-well: rgba(12,15,20,.36);
  color: var(--primary-text-color); color-scheme: dark; font-family: "Dusk Sans", "Manrope", system-ui, sans-serif; -webkit-font-smoothing: antialiased;
}`;
const DUSK_TILE = `
ha-card, ha-card.glass, ha-card.none { background: var(--dk-btn) !important; border: 0 !important; border-radius: 11px !important; box-shadow: var(--dk-lift) !important; backdrop-filter: none !important; -webkit-backdrop-filter: none !important; color: inherit; font-family: inherit; }
.content { --mc-color: #f2ce78 !important; flex-direction: row; justify-content: flex-start; gap: 12px; text-align: left; padding: 8px 14px; min-height: 54px; }
.info { align-items: flex-start; min-width: 0; }
`;
const DUSK_POP = `
:host { --mc-accent: #f2ce78; --mc-line: rgba(255,255,255,.1); --mc-soft: rgba(255,255,255,.07); }
.back { background: rgba(6,9,15,.72); }
.dlg, .dlg.page { background: var(--dk-panel); backdrop-filter: none; -webkit-backdrop-filter: none; border: 1px solid rgba(255,255,255,.11); border-radius: 22px; font-family: inherit; box-shadow: inset 0 1px 0 rgba(255,255,255,.12), 0 24px 70px rgba(0,0,0,.6); scrollbar-width: thin; scrollbar-color: rgba(255,255,255,.2) transparent; }
.dlg.page { border-radius: 17px; box-shadow: inset 0 1px 0 rgba(255,255,255,.12), 0 10px 26px rgba(0,0,0,.28); }
.pill, .send, .cnt, .link.strong { background: var(--dk-gold); color: #2a2112; font-weight: 600; }
.pill { border-radius: 11px; box-shadow: var(--dk-lift); } .send { box-shadow: var(--dk-lift); }
.pill.alt, .cnt.quiet { background: var(--dk-btn); color: #dfe5ec; } .cnt.quiet { box-shadow: var(--dk-lift); }
.link { filter: none; }
.row.sel { background: rgba(242,206,120,.16); }
.av { background: rgba(242,206,120,.16); } .av.ch { background: rgba(195,178,245,.16); color: #c3b2f5; }
.who, .me em { color: #c3b2f5; } .who:hover, .who[aria-expanded="true"] { background: rgba(195,178,245,.16); }
.bub { background: var(--dk-btn); border: 0; box-shadow: inset 0 1px 0 rgba(255,255,255,.1); }
.m.out .bub { background: linear-gradient(135deg, #75653a, #544a30); color: #fff6df; }
.m.unread .bub { box-shadow: inset 0 0 0 1px rgba(242,206,120,.6); }
.m.failed .bub { background: rgba(255,139,130,.25); }
.compose textarea, .search, .me input, .gform input, .gform select { background: var(--dk-well); border-color: rgba(255,255,255,.1); box-shadow: inset 0 1px 3px rgba(0,0,0,.35); }
.compose textarea { border-radius: 16px; }
@media (max-width: 720px) { .dlg:not(.page) { border-radius: 0; border: 0; } }
`;

class MessageCenter {
  static current = null;

  /** opts: { conversation: key } to open a thread, { compose: true } to pick a recipient. */
  static open(opts = {}) {
    if (!MessageCenter.current) MessageCenter.current = new MessageCenter();
    MessageCenter.current.show(opts);
  }

  /** page: shown inside a card instead of in a window. */
  constructor({ page = false } = {}) {
    this.page = page;
    this.narrow = false;      // one side at a time: list or conversation
    this._touched = 0;        // page: when somebody last used it
    this.el = document.createElement("div");
    this.el.attachShadow({ mode: "open" });
    this.sel = null;          // open conversation key
    this.picking = false;     // choosing a recipient
    this.messages = [];
    this.pending = [];        // messages being sent: {text, ts, key, pending, error}
    this.dir = { groups: [], people: [], repeaters: 0 };
    this.filter = "";
    this.error = null;
    this.drafts = {};
    this.renaming = false;    // editing your radio's name
    this.nameDraft = "";
    this.meNote = "";         // short status next to your name ("Name changed", "Announced")
    this.busy = false;
    this.who = null;          // group message whose sender's options are open: its id
    this.managing = false;    // the Groups & rooms pane is open
    this.gdata = null;        // {groups, rooms, max_groups, free}
    this.gform = null;        // "create" | "join" | "room" | null
    this.gshare = null;       // {name, key, link} being shown
    this.gleave = null;       // channel_idx waiting for "Leave" to be confirmed
    this.gnote = "";
    this._dirLoaded = false;
    this._onHub = () => this._hubChanged();
    this._key = (ev) => ev.key === "Escape" && this.close();
  }

  show(opts) {
    if (!this.el.isConnected) {
      this.el.shadowRoot.innerHTML = `<style>${POP_CSS}${opts.look === "dusk" ? DUSK_VARS + DUSK_POP : ""}</style><div class="back"></div>
        <div class="dlg" role="dialog" aria-modal="true" aria-label="Messages"></div>`;
      this._watchWidth();
      this.el.shadowRoot.querySelector(".back").onclick = () => this.close();
      document.body.appendChild(this.el);
      hub.listeners.add(this._onHub);
      window.addEventListener("keydown", this._key);
      hub.reload();
    }
    this.error = null;
    if (opts.compose) {
      this.picking = true;
      this.sel = null;
      this._loadDirectory();
    } else if (opts.conversation) {
      this._select(opts.conversation);
      return;
    } else if (!this.sel && !this.narrow) {
      const first = (hub.data?.conversations || [])[0];
      if (first) { this._select(first.key); return; }
    }
    this.render();
  }

  /** The page card: fill `host` with the message center until unmount(). */
  mount(host, look) {
    this.el.toggleAttribute("page", true);
    this.el.shadowRoot.innerHTML = `<style>${POP_CSS}${look === "dusk" ? DUSK_VARS + DUSK_POP : ""}</style><div class="dlg page" role="region" aria-label="Messages"></div>`;
    if (navigator.userActivation?.isActive) this._touched = Date.now(); // somebody just came here
    this.el.onpointerdown = this.el.onkeydown = () => this._touch();
    host.appendChild(this.el);
    this._watchWidth();
    hub.listeners.add(this._onHub);
    if (hub.hass) hub.reload();
    this._first();
    this.render();
  }

  unmount() {
    this._ro?.disconnect();
    hub.listeners.delete(this._onHub);
    this.el.remove();
  }

  /** With room for both sides, a conversation is always open. */
  _first() {
    const first = !this.sel && !this.picking && !this.managing && !this.narrow && (hub.data?.conversations || [])[0];
    if (first) this._select(first.key, true);
  }

  /** Messages only count as read while somebody is there: a wall tablet may show this page all day. */
  _here() {
    return !this.page || (document.visibilityState !== "hidden" && Date.now() - this._touched < 120000);
  }

  _touch() {
    const was = this._here();
    this._touched = Date.now();
    const key = this.sel;
    if (!was && key && hub.conv(key)?.unread) this.hass.callWS({ type: `${DOMAIN}/mark_read`, conversation: key }).catch(() => {});
  }

  _watchWidth() {
    const dlg = this.el.shadowRoot.querySelector(".dlg");
    const check = () => {
      const w = this.page ? dlg.clientWidth : window.innerWidth;
      if (!w) return;
      this.narrow = w <= 720;
      dlg.classList.toggle("narrow", this.narrow);
      if (this.page) this._first();
    };
    check();
    this._ro?.disconnect();
    this._ro = new ResizeObserver(check);
    this._ro.observe(dlg);
  }

  close() {
    this._ro?.disconnect();
    hub.listeners.delete(this._onHub);
    window.removeEventListener("keydown", this._key);
    this.el.remove();
    MessageCenter.current = null;
  }

  get hass() {
    return hub.hass;
  }

  async _hubChanged() {
    if (this.page) this._first();
    if (this.sel) await this._loadMessages(false);
    this.render();
  }

  /** auto: opened by the page itself, not by somebody. */
  async _select(key, auto = false) {
    this.picking = false;
    this.managing = false;
    this.sel = key;
    this.error = null;
    this.messages = [];
    this.who = null;
    this.render();
    if (key.startsWith("ch:") && !this._dirLoaded) this._loadDirectory();
    await this._loadMessages(true);
    // on a page, no keyboard over half a tablet before somebody wants to write
    if (this.page && (auto || !window.matchMedia("(pointer: fine)").matches)) { this._scroll = true; this.render(); }
    else this.render(true);
  }

  async _loadMessages(scroll) {
    const key = this.sel;
    if (!key || !this.hass) return;
    try {
      const res = await this.hass.callWS({ type: `${DOMAIN}/messages`, conversation: key });
      if (key !== this.sel) return;
      this.readUpTo = res.read;
      this.messages = res.messages || [];
      // A pending message is done once the same text shows up as one of your stored messages.
      this.pending = this.pending.filter((p) => p.error || !this.messages.some((m) => m.out && m.text === p.text && m.ts >= p.ts - 30));
      if (res.conversation && res.conversation.unread && this._here()) {
        await this.hass.callWS({ type: `${DOMAIN}/mark_read`, conversation: key });
      }
    } catch (e) {
      this.error = e.message || String(e);
    }
    if (scroll) this._scroll = true;
  }

  async _loadDirectory() {
    const entry_id = hub.data?.meshcore_entry_id;
    const data = entry_id ? { entry_id } : {};
    try {
      const [c, ch] = await Promise.all([
        this.hass.callWS({ type: "call_service", domain: "meshcore", service: "get_contacts", service_data: data, return_response: true }),
        this.hass.callWS({ type: "call_service", domain: "meshcore", service: "get_channels", service_data: data, return_response: true }),
      ]);
      this.dir = recipients(c.response?.contacts, ch.response?.channels);
      this._dirLoaded = true;
    } catch (e) {
      this.error = `Could not load your contacts: ${e.message || e}`;
    }
    this.render();
  }

  _nameFor(key) {
    const conv = hub.conv(key);
    if (conv?.name) return conv.name;
    const r = [...this.dir.groups, ...this.dir.people].find((x) => x.key === key);
    if (r) return r.name;
    return key.startsWith("ch:") ? `Channel ${key.slice(3)}` : key.slice(3, 11);
  }

  async _send(text) {
    const key = this.sel;
    text = text.trim();
    if (!key || !text) return;
    const p = { key, text, ts: Date.now() / 1000, out: true, pending: true };
    this.pending.push(p);
    this.drafts[key] = "";
    this._scroll = true;
    this.render();
    const entry_id = hub.data?.meshcore_entry_id;
    const base = entry_id ? { entry_id } : {};
    try {
      if (!key.startsWith("ch:")) {
        // The radio can only write to people saved on it; this saves a person heard nearby first.
        await this.hass.callWS({ type: `${DOMAIN}/connect`, pubkey_prefix: key.slice(3) });
      }
      if (key.startsWith("ch:")) {
        await this.hass.callService("meshcore", "send_channel_message", { ...base, channel_idx: Number(key.slice(3)), message: text });
      } else {
        await this.hass.callService("meshcore", "send_message", { ...base, pubkey_prefix: key.slice(3), message: text });
      }
    } catch (e) {
      p.error = e.message || String(e);
    }
    this.render();
  }

  /* ---------------- rendering ---------------- */

  render(scroll = false) {
    const root = this.el.shadowRoot;
    const dlg = root.querySelector(".dlg");
    if (!dlg) return;
    const ta = root.querySelector("textarea");
    if (ta && this.sel) this.drafts[this.sel] = ta.value;
    const focused = !!ta && root.activeElement === ta;
    const caret = focused ? [ta.selectionStart, ta.selectionEnd] : null;
    const searchFocused = root.activeElement?.matches?.(".search input");
    const nameInput = root.querySelector(".me input");
    if (nameInput) this.nameDraft = nameInput.value;
    const nameFocused = !!nameInput && root.activeElement === nameInput;
    const msgsEl = root.querySelector(".msgs");
    const nearBottom = msgsEl ? msgsEl.scrollHeight - msgsEl.scrollTop - msgsEl.clientHeight < 60 : true;

    const mode = this.picking || this.managing ? "picking" : this.sel ? "thread" : "home";
    const title = this.picking ? "New message" : this.managing ? "Groups & rooms" : "Messages";
    dlg.innerHTML = `
      <div class="bar"><div class="top">
        <button class="ibtn backbtn" data-back aria-label="Back" ${mode === "home" ? "hidden" : ""}><ha-icon icon="mdi:arrow-left"></ha-icon></button>
        <h2 class="${this.picking || this.managing ? "" : "home-title"}">${title}</h2>
        ${this.managing ? "" : `<button class="pill alt" data-groups title="Create, join, share or leave groups; join rooms"><ha-icon icon="mdi:account-group"></ha-icon>Groups</button>`}
        ${this.picking ? "" : `<button class="pill" data-new><ha-icon icon="mdi:pencil"></ha-icon>New message</button>`}
        ${this.page && !this.picking && !this.managing ? "" : `<button class="ibtn" data-close aria-label="Close"><ha-icon icon="mdi:close"></ha-icon></button>`}
      </div>
      ${this._meHtml()}</div>
      ${this.error ? `<div class="err">${esc(this.error)}</div>` : ""}
      <div class="body ${mode}">
        <div class="list">${this._listHtml()}</div>
        <div class="pane">${this.managing ? this._groupsHtml() : this.picking ? this._pickerHtml() : this.sel ? this._threadHtml() : this._welcomeHtml()}</div>
      </div>`;
    this._wire(root);

    const newTa = root.querySelector("textarea");
    if (newTa) {
      newTa.value = this.drafts[this.sel] || "";
      this._sizeTa(newTa);
      this._updateCounter();
      if (focused || scroll) newTa.focus();
      if (caret) newTa.setSelectionRange(caret[0], caret[1]);
    }
    if (nameFocused || (this.renaming && this._focusName)) {
      const n = root.querySelector(".me input");
      if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); }
      this._focusName = false;
    }
    if (searchFocused) {
      const s = root.querySelector(".search input");
      s.focus();
      s.setSelectionRange(s.value.length, s.value.length);
    }
    const m = root.querySelector(".msgs");
    if (m && (this._scroll || scroll || nearBottom)) m.scrollTop = m.scrollHeight;
    this._scroll = false;
  }

  /** "You appear as <name>" with Change (admins) and Let others find you. */
  _meHtml() {
    const name = hub.radioName();
    const admin = !!this.hass?.user?.is_admin;
    if (this.renaming) {
      const used = byteLength(this.nameDraft.trim());
      return `<div class="me"><ha-icon icon="mdi:account-edit"></ha-icon>
        <input type="text" maxlength="31" value="${esc(this.nameDraft)}" aria-label="Your name on the mesh" placeholder="Your name on the mesh">
        <small class="${used > 31 ? "over" : ""}" data-namecount>${used}/31</small>
        <button class="link strong" data-savename ${this.busy || !used || used > 31 ? "disabled" : ""}>${this.busy ? "Saving…" : "Save"}</button>
        <button class="link" data-cancelname ${this.busy ? "disabled" : ""}>Cancel</button></div>`;
    }
    return `<div class="me"><ha-icon icon="mdi:account-circle"></ha-icon>
      <span class="mt">You appear as <b>${esc(name || "…")}</b>${this.meNote ? ` <em>· ${esc(this.meNote)}</em>` : ""}</span>
      ${admin ? `<button class="link" data-rename ${this.busy ? "disabled" : ""}>Change</button>` : ""}
      <button class="link" data-advert ${this.busy ? "disabled" : ""} title="Sends your name to every radio in reach, through repeaters. Many apps then list you as a contact.">Let others find you</button></div>`;
  }

  async _saveName() {
    const name = this.nameDraft.trim();
    if (!name || byteLength(name) > 31) return;
    this.busy = true;
    this.error = null;
    this.render();
    try {
      await this.hass.callWS({ type: `${DOMAIN}/set_name`, name });
      this.renaming = false;
      this.meNote = "name changed and announced";
      await hub.reload();
    } catch (e) {
      this.error = e.message || String(e);
    }
    this.busy = false;
    this.render();
  }

  async _advertise() {
    this.busy = true;
    this.error = null;
    this.meNote = "announcing…";
    this.render();
    try {
      await this.hass.callWS({ type: `${DOMAIN}/advertise` });
      this.meNote = "announced to radios in reach";
    } catch (e) {
      this.meNote = "";
      this.error = e.message || String(e);
    }
    this.busy = false;
    this.render();
  }

  _listHtml() {
    const convs = hub.data?.conversations || [];
    if (!convs.length) {
      return `<div class="empty"><ha-icon icon="mdi:message-outline"></ha-icon>No messages yet.<br>Messages your radio receives show up here.</div>`;
    }
    const now = Date.now() / 1000;
    return convs.map((c) => {
      const ch = c.type === "channel";
      const n = c.unread || 0;
      return `<button class="row ${c.key === this.sel ? "sel" : ""} ${n && c.notifies ? "new" : ""}" data-conv="${esc(c.key)}">
        <span class="av ${ch ? "ch" : ""}"><ha-icon icon="${ch ? "mdi:account-group" : "mdi:account"}"></ha-icon></span>
        <span class="rt">
          <span class="rn"><b>${esc(c.name || this._nameFor(c.key))}</b><small>${c.last_ts ? esc(fmtTime(c.last_ts, now)) : ""}</small></span>
          <span class="rp"><span class="pv">${esc(preview(c))}</span>${n ? `<span class="cnt ${c.notifies ? "" : "quiet"}">${n > 99 ? "99+" : n}</span>` : ""}</span>
        </span></button>`;
    }).join("");
  }

  _welcomeHtml() {
    return `<div class="empty"><ha-icon icon="mdi:forum-outline"></ha-icon>Pick a conversation, or start a new one with <b>New message</b>.</div>`;
  }

  _threadHtml() {
    const key = this.sel;
    const ch = key.startsWith("ch:");
    const now = Date.now() / 1000;
    const all = [...this.messages, ...this.pending.filter((p) => p.key === key)];
    const body = all.length
      ? all.map((m) => {
          const cls = ["m", m.out ? "out" : "", m.pending ? (m.error ? "failed" : "pending") : "", !m.out && m.id > (this.readUpTo ?? Infinity) ? "unread" : ""].join(" ");
          const who = ch && !m.out && m.from
            ? `<button class="who" data-who="${esc(m.id)}" aria-expanded="${this.who === m.id}" title="Options for ${esc(m.from)}">${esc(m.from)}</button>`
            : "";
          const opts = ch && !m.out && m.from && this.who === m.id ? this._whoHtml(m.from) : "";
          const extra = !m.out && typeof m.hops === "number" ? ` · ${m.hops ? `${m.hops} hop${m.hops === 1 ? "" : "s"}` : "direct"}` : "";
          const meta = m.out ? `${esc(fmtTime(m.ts, now))} · ${esc(deliveryText(m, ch))}` : `${esc(fmtTime(m.ts, now))}${extra}`;
          return `<div class="${cls}">${who}${opts}<div class="bub">${esc(m.text)}</div><span class="meta">${meta}</span></div>`;
        }).join("")
      : `<div class="empty">No messages here yet. Say hello!</div>`;
    const sub = ch ? (key === "ch:0" ? "Group · everyone on the mesh can read this" : "Group") : "Direct message";
    return `<div class="thead">
        <span class="av ${ch ? "ch" : ""}"><ha-icon icon="${ch ? "mdi:account-group" : "mdi:account"}"></ha-icon></span>
        <span class="rt"><b>${esc(this._nameFor(key))}</b><small>${sub}</small></span>
      </div>
      <div class="msgs" aria-live="polite">${body}</div>
      <div class="compose">
        <textarea rows="1" placeholder="Message ${esc(this._nameFor(key))}" aria-label="Message"></textarea>
        <span class="side"><button class="send" data-send aria-label="Send"><ha-icon icon="mdi:send"></ha-icon></button><small data-count></small></span>
      </div>`;
  }

  /** What you can do with the sender of a group message. */
  _whoHtml(name) {
    const person = personByName(this.dir.people, name);
    const first = person
      ? `<button class="link strong" data-dm="${esc(person.key)}"><ha-icon icon="mdi:message-lock-outline"></ha-icon>Message privately</button>`
      : `<button class="link strong" data-ask="${esc(name)}" ${this.busy ? "disabled" : ""} title="Announces you to radios in reach and puts a request for ${esc(name)} in the message box. You send it."><ha-icon icon="mdi:account-plus-outline"></ha-icon>Ask to connect</button>`;
    const note = person ? "" : `<span class="wn">${this._dirLoaded ? `Your radio has not heard ${esc(name)} announce themselves yet, so you can't write privately.` : "Loading your contacts…"}</span>`;
    return `<div class="whoopts">${first}<button class="link" data-mention="${esc(name)}">Mention</button>${note}</div>`;
  }

  async _askToConnect(name) {
    const key = this.sel;
    this.who = null;
    this._setDraft(askText(name));
    await this._advertise();
    const ta = this.el.shadowRoot.querySelector("textarea");
    if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
  }

  /** Replace the text in the message box (render() keeps whatever the box holds). */
  _setDraft(text) {
    this.drafts[this.sel] = text;
    const ta = this.el.shadowRoot.querySelector("textarea");
    if (ta) ta.value = text;
  }

  _mention(name) {
    const key = this.sel;
    const cur = this.el.shadowRoot.querySelector("textarea")?.value ?? this.drafts[key] ?? "";
    this._setDraft(cur.startsWith(mention(name)) ? cur : mention(name) + cur);
    this.who = null;
    this.render();
    const ta = this.el.shadowRoot.querySelector("textarea");
    if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
  }

  _pickerHtml() {
    const f = this.filter.trim().toLowerCase();
    const match = (r) => !f || r.name.toLowerCase().includes(f);
    const row = (r) => `<button class="row" data-pick="${esc(r.key)}">
        <span class="av ${r.type === "channel" ? "ch" : ""}"><ha-icon icon="${r.type === "channel" ? "mdi:account-group" : r.room ? "mdi:forum" : "mdi:account"}"></ha-icon></span>
        <span class="rt"><span class="rn"><b>${esc(r.name)}</b>${r.room ? `<span class="tag">Room</span>` : ""}${r.type === "direct" && !r.added ? `<span class="tag">Heard nearby</span>` : ""}</span></span></button>`;
    const groups = this.dir.groups.filter(match);
    const people = this.dir.people.filter(match);
    return `<label class="search"><ha-icon icon="mdi:magnify"></ha-icon><input type="search" placeholder="Search people and groups" value="${esc(this.filter)}" aria-label="Search"></label>
      <div class="picker">
        <div class="sect">Groups</div>
        ${groups.length ? groups.map(row).join("") : `<div class="hint">No groups found.</div>`}
        <div class="sect">People</div>
        ${people.length ? people.map(row).join("") : `<div class="hint">${f ? "Nobody by that name." : `No people yet. A person shows up here once your radio hears their radio announce itself (an "advert"). Phones only do that now and then, often only when someone taps Advert in their app.${this.dir.repeaters ? ` Your radio has heard ${this.dir.repeaters} repeater${this.dir.repeaters === 1 ? "" : "s"} so far: repeaters pass messages on but don't chat.` : ""} Tap <b>Let others find you</b> above so they learn about you.`}</div>`}
      </div>`;
  }

  _wire(root) {
    const x = root.querySelector("[data-close]");
    if (x) x.onclick = () => (this.page ? root.querySelector("[data-back]").click() : this.close());
    const rn = root.querySelector("[data-rename]");
    if (rn) rn.onclick = () => { this.renaming = true; this.nameDraft = hub.radioName(); this.meNote = ""; this._focusName = true; this.render(); };
    const adv = root.querySelector("[data-advert]");
    if (adv) adv.onclick = () => this._advertise();
    const cancel = root.querySelector("[data-cancelname]");
    if (cancel) cancel.onclick = () => { this.renaming = false; this.error = null; this.render(); };
    const save = root.querySelector("[data-savename]");
    if (save) save.onclick = () => this._saveName();
    const nameIn = root.querySelector(".me input");
    if (nameIn) {
      nameIn.oninput = () => {
        this.nameDraft = nameIn.value;
        const used = byteLength(nameIn.value.trim());
        const c = root.querySelector("[data-namecount]");
        c.textContent = `${used}/31`;
        c.classList.toggle("over", used > 31);
        root.querySelector("[data-savename]").disabled = this.busy || !used || used > 31;
      };
      nameIn.onkeydown = (ev) => {
        if (ev.key === "Enter") { ev.preventDefault(); this._saveName(); }
        if (ev.key === "Escape") { ev.stopPropagation(); this.renaming = false; this.render(); }
      };
    }
    const back = root.querySelector("[data-back]");
    if (back) back.onclick = () => { this.picking = false; this.managing = false; this.sel = null; this.error = null; this.render(); };
    const gr = root.querySelector("[data-groups]");
    if (gr) gr.onclick = () => this._openGroups();
    this._wireGroups(root);
    const nw = root.querySelector("[data-new]");
    if (nw) nw.onclick = () => { this.managing = false; this.picking = true; this.sel = null; this.filter = ""; this.error = null; this.render(); this._loadDirectory(); };
    for (const b of root.querySelectorAll("[data-conv]")) b.onclick = () => this._select(b.dataset.conv);
    for (const b of root.querySelectorAll("[data-pick]")) b.onclick = () => this._select(b.dataset.pick);
    for (const b of root.querySelectorAll("[data-who]")) {
      b.onclick = () => { const id = Number(b.dataset.who); this.who = this.who === id ? null : id; this.render(); };
    }
    for (const b of root.querySelectorAll("[data-dm]")) b.onclick = () => this._select(b.dataset.dm);
    for (const b of root.querySelectorAll("[data-ask]")) b.onclick = () => this._askToConnect(b.dataset.ask);
    for (const b of root.querySelectorAll("[data-mention]")) b.onclick = () => this._mention(b.dataset.mention);
    const search = root.querySelector(".search input");
    if (search) search.oninput = () => { this.filter = search.value; this.render(); };
    const ta = root.querySelector("textarea");
    const send = root.querySelector("[data-send]");
    if (ta && send) {
      ta.oninput = () => { this.drafts[this.sel] = ta.value; this._sizeTa(ta); this._updateCounter(); };
      ta.onkeydown = (ev) => {
        if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
          ev.preventDefault();
          if (!send.disabled) this._send(ta.value);
        }
      };
      send.onclick = () => this._send(ta.value);
    }
  }

  /* ---------------- groups and rooms ---------------- */

  async _openGroups() {
    this.managing = true;
    this.picking = false;
    this.sel = null;
    this.error = null;
    this.gform = null;
    this.gshare = null;
    this.gleave = null;
    this.gnote = "";
    this.render();
    await this._loadGroups();
  }

  async _loadGroups() {
    try {
      this.gdata = await this.hass.callWS({ type: `${DOMAIN}/groups` });
    } catch (e) {
      this.error = e.message || String(e);
    }
    this.render();
  }

  async _groupCall(msg, done) {
    this.busy = true;
    this.error = null;
    this.render();
    try {
      const res = await this.hass.callWS(msg);
      done(res);
      this._dirLoaded = false;
      await hub.reload();
      await this._loadGroups();
    } catch (e) {
      this.error = e.message || String(e);
    }
    this.busy = false;
    this.render();
  }

  _groupsHtml() {
    const admin = !!this.hass?.user?.is_admin;
    const g = this.gdata;
    if (!g) return `<div class="empty">Reading your radio…</div>`;
    const dis = this.busy ? "disabled" : "";
    const rows = g.groups.map((x) => {
      const leaving = this.gleave === x.channel_idx;
      const acts = !admin ? "" : leaving
        ? `<button class="link strong" data-gleaveok="${x.channel_idx}" ${dis}>Leave</button><button class="link" data-gleavecancel ${dis}>Cancel</button>`
        : `<button class="link" data-gshare="${x.channel_idx}" ${dis}>Share</button>${x.public ? "" : `<button class="link" data-gleave="${x.channel_idx}" ${dis}>Leave</button>`}`;
      const kind = x.public ? "Everyone on the mesh" : x.hashtag ? "Open hashtag group" : "Private group";
      return `<div class="row"><span class="av ch"><ha-icon icon="mdi:account-group"></ha-icon></span>
        <span class="rt"><span class="rn"><b>${esc(x.name)}</b></span><span class="rp"><span class="pv">${leaving ? "Leave this group? Its messages are removed here." : kind}</span></span></span>
        <span class="acts">${acts}</span></div>`;
    }).join("");
    const share = this.gshare ? this._shareHtml(this.gshare) : "";
    const actions = admin
      ? `<div class="gacts">
          <button class="link strong" data-gform="create" ${dis || (g.free ? "" : "disabled")}><ha-icon icon="mdi:plus"></ha-icon>Create group</button>
          <button class="link" data-gform="join" ${dis || (g.free ? "" : "disabled")}>Join group</button>
          <button class="link" data-gform="room" ${dis}>Join room</button></div>
         ${g.free ? "" : `<div class="hint">Your radio holds at most ${g.max_groups} groups. Leave one to make room.</div>`}`
      : `<div class="hint">Only an administrator can create, join, share or leave groups.</div>`;
    const cap = contactsText(hub.data?.contacts);
    const capWarn = ["nearly_full", "full"].includes(hub.data?.contacts?.state);
    return `<div class="gpane">
      ${this.gnote ? `<div class="hint"><b>${esc(this.gnote)}</b></div>` : ""}
      ${share}
      <div class="sect">Groups on your radio (${g.groups.length} of ${g.max_groups})</div>
      ${rows || `<div class="hint">No groups.</div>`}
      ${actions}
      ${this.gform ? this._gformHtml(this.gform) : ""}
      <div class="hint">A private group has a secret key: everyone with the key reads it. A hashtag group (#name) is open to anyone who knows the name. A room is a server on the mesh that keeps posts for people who log in; its posts show up here like a conversation.</div>
      ${cap ? `<div class="cap ${capWarn ? "warn" : ""}">${esc(cap)}${capWarn ? ". Remove contacts you don't need (repeaters, people you never write to) in the MeshCore integration or app." : ""}</div>` : ""}
    </div>`;
  }

  _shareHtml(x) {
    const qr = customElements.get("ha-qr-code") ? `<ha-qr-code class="qr" data-qr></ha-qr-code>` : "";
    return `<div class="gform">
      <b>Share ${esc(x.name)}</b>
      <span class="note">Give the key, or the link, to the people you invite. MeshCore apps can scan the code or open the link. Anyone with the key can read the group, so share it privately.</span>
      ${qr}
      <label>Key<span class="keybox">${esc(x.key)}</span></label>
      <label>Link<span class="keybox">${esc(x.link)}</span></label>
      <div class="btns"><button class="link" data-gcopy="key">Copy key</button><button class="link" data-gcopy="link">Copy link</button><button class="link strong" data-gsharedone>Done</button></div>
    </div>`;
  }

  _gformHtml(kind) {
    const dis = this.busy ? "disabled" : "";
    if (kind === "create") {
      return `<div class="gform"><b>Create a private group</b>
        <label>Group name<input data-gname maxlength="31" placeholder="Family" value="${esc(this._gv?.name || "")}"></label>
        <span class="note">Your radio makes a new random key. Afterwards you get the key, a link and a QR code to share. A name starting with # makes an open hashtag group instead.</span>
        <div class="btns"><button class="link" data-gcancel ${dis}>Cancel</button><button class="link strong" data-gcreate ${dis}>${this.busy ? "Creating…" : "Create"}</button></div></div>`;
    }
    if (kind === "join") {
      return `<div class="gform"><b>Join a group</b>
        <label>Group name or link<input data-gname placeholder="#hiking, or meshcore://channel/…" value="${esc(this._gv?.name || "")}"></label>
        <label>Key (not needed for #hashtag groups or a link)<input data-gkey placeholder="32 characters, 0-9 and a-f" value="${esc(this._gv?.key || "")}"></label>
        <span class="note warn" data-gproblem></span>
        <div class="btns"><button class="link" data-gcancel ${dis}>Cancel</button><button class="link strong" data-gjoin ${dis}>${this.busy ? "Joining…" : "Join"}</button></div></div>`;
    }
    const rooms = this.gdata?.rooms || [];
    if (!rooms.length) {
      return `<div class="gform"><b>Join a room</b><span class="note">Your radio hasn't heard any room announce itself yet. Rooms announce themselves now and then; try again later.</span>
        <div class="btns"><button class="link" data-gcancel>Close</button></div></div>`;
    }
    return `<div class="gform"><b>Join a room</b>
      <label>Room<select data-groom>${rooms.map((r) => `<option value="${esc(r.pubkey_prefix)}">${esc(r.name)}${r.saved ? " (saved)" : ""}</option>`).join("")}</select></label>
      <label>Password<input data-gpass type="password" maxlength="15" placeholder="Leave empty for an open room" autocomplete="off"></label>
      <span class="note">Most rooms have a guest password; ask the room's owner. The room has to answer over the mesh, which can take a while.</span>
      <div class="btns"><button class="link" data-gcancel ${dis}>Cancel</button><button class="link strong" data-groomjoin ${dis}>${this.busy ? "Logging in…" : "Join"}</button></div></div>`;
  }

  _wireGroups(root) {
    const val = (sel) => root.querySelector(sel)?.value ?? "";
    const keep = () => { this._gv = { name: val("[data-gname]"), key: val("[data-gkey]") }; };
    for (const b of root.querySelectorAll("[data-gform]")) {
      b.onclick = () => { this.gform = b.dataset.gform; this.gshare = null; this.gnote = ""; this._gv = null; this.error = null; this.render(); root.querySelector("[data-gname]")?.focus(); };
    }
    const cancel = root.querySelector("[data-gcancel]");
    if (cancel) cancel.onclick = () => { this.gform = null; this._gv = null; this.error = null; this.render(); };
    for (const inp of root.querySelectorAll("[data-gname], [data-gkey]")) inp.oninput = keep;
    const create = root.querySelector("[data-gcreate]");
    if (create) {
      create.onclick = () => {
        keep();
        const name = this._gv.name.trim();
        if (!name) { this.error = "Give the group a name."; this.render(); return; }
        this._groupCall({ type: `${DOMAIN}/create_group`, name }, (res) => {
          this.gform = null; this._gv = null; this.gshare = res; this.gnote = `Group ${res.name} created.`;
        });
      };
    }
    const join = root.querySelector("[data-gjoin]");
    if (join) {
      join.onclick = () => {
        keep();
        const problem = joinProblem(this._gv.name, this._gv.key);
        if (problem) { root.querySelector("[data-gproblem]").textContent = problem; return; }
        const msg = { type: `${DOMAIN}/join_group`, name: this._gv.name.trim() };
        if (this._gv.key.trim()) msg.key = this._gv.key.trim();
        this._groupCall(msg, (res) => { this.gform = null; this._gv = null; this.gnote = `You joined ${res.name}. Its messages show up in your conversations.`; });
      };
    }
    const roomJoin = root.querySelector("[data-groomjoin]");
    if (roomJoin) {
      roomJoin.onclick = () => this._groupCall(
        { type: `${DOMAIN}/join_room`, pubkey_prefix: val("[data-groom]"), password: val("[data-gpass]") },
        (res) => { this.gform = null; this.gnote = `Logged in to ${res.name}. Its posts show up in your conversations; write there to post.`; },
      );
    }
    for (const b of root.querySelectorAll("[data-gshare]")) {
      b.onclick = () => this._groupCall({ type: `${DOMAIN}/share_group`, channel_idx: Number(b.dataset.gshare) }, (res) => { this.gshare = res; this.gform = null; this.gnote = ""; });
    }
    for (const b of root.querySelectorAll("[data-gleave]")) b.onclick = () => { this.gleave = Number(b.dataset.gleave); this.render(); };
    const lc = root.querySelector("[data-gleavecancel]");
    if (lc) lc.onclick = () => { this.gleave = null; this.render(); };
    const lo = root.querySelector("[data-gleaveok]");
    if (lo) {
      lo.onclick = () => {
        const idx = Number(lo.dataset.gleaveok);
        const name = this.gdata?.groups.find((x) => x.channel_idx === idx)?.name || "the group";
        this._groupCall({ type: `${DOMAIN}/leave_group`, channel_idx: idx }, () => { this.gleave = null; this.gshare = null; this.gnote = `You left ${name}.`; });
      };
    }
    const done = root.querySelector("[data-gsharedone]");
    if (done) done.onclick = () => { this.gshare = null; this.render(); };
    for (const b of root.querySelectorAll("[data-gcopy]")) {
      b.onclick = async () => {
        try { await navigator.clipboard.writeText(this.gshare[b.dataset.gcopy]); b.textContent = "Copied"; } catch (e) { b.textContent = "Select and copy it"; }
      };
    }
    const qr = root.querySelector("[data-qr]");
    if (qr && this.gshare) { qr.data = this.gshare.link; qr.width = 200; qr.scale = 4; }
  }

  _sizeTa(ta) {
    ta.style.height = "auto";
    ta.style.height = `${Math.min(140, ta.scrollHeight + 2)}px`;
  }

  _updateCounter() {
    const root = this.el.shadowRoot;
    const ta = root.querySelector("textarea");
    const count = root.querySelector("[data-count]");
    const send = root.querySelector("[data-send]");
    if (!ta || !count || !send) return;
    const limit = byteLimit(this.sel, hub.radioName());
    const used = byteLength(ta.value.trim());
    count.textContent = `${used}/${limit}`;
    count.classList.toggle("over", used > limit);
    count.title = "MeshCore messages are short: this counts bytes (an emoji takes 4).";
    send.disabled = !used || used > limit;
  }
}

/* ------------------------------------------------------------------ */
/* Visual editors                                                      */
/* ------------------------------------------------------------------ */

/** The whole message center as a card, for a page of its own. */
class MeshCoreMessengerPageCard extends Base {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  static getStubConfig() {
    return {};
  }

  static getConfigElement() {
    return document.createElement("meshcore-messenger-page-card-editor");
  }

  getCardSize() {
    return 12;
  }

  getGridOptions() {
    return { columns: "full", rows: 9, min_columns: 6, min_rows: 5 };
  }

  setConfig(config) {
    const redo = this._center && config.look !== this._config?.look;
    this._config = config;
    if (redo && this.isConnected) { this.disconnectedCallback(); this.connectedCallback(); }
  }

  set hass(hass) {
    hub.setHass(hass);
  }

  connectedCallback() {
    this.shadowRoot.innerHTML = "<style>:host { display: block; height: 100%; min-height: 320px; box-sizing: border-box; }</style>";
    this._center = this._center || new MessageCenter({ page: true });
    this._center.mount(this.shadowRoot, this._config?.look);
  }

  disconnectedCallback() {
    this._center?.unmount();
  }
}

class FormEditor extends Base {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => this.constructor.labels[s.name];
      this._form.addEventListener("value-changed", (ev) => {
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: ev.detail.value }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = this._config;
    this._form.schema = this.constructor.schema;
  }
}

const BG_SELECT = { select: { mode: "dropdown", options: [
  { value: "none", label: "Transparent (like a tile inside a list)" },
  { value: "glass", label: "Glass card" }] } };
const LOOK = { name: "look", selector: { select: { mode: "dropdown", options: [
  { value: "theme", label: "Your theme" },
  { value: "dusk", label: "Dusk (charcoal and gold)" }] } } };

class MeshCoreMessengerCardEditor extends FormEditor {
  static labels = { name: "Name", icon: "Icon (optional)", color: "Colour when there are new messages", background: "Background", look: "Look" };
  static schema = [
    { name: "name", selector: { text: {} } },
    { name: "icon", selector: { icon: {} } },
    { name: "color", selector: { ui_color: {} } },
    { name: "background", selector: BG_SELECT },
    LOOK,
  ];
}

class MeshCoreMessengerCenterCardEditor extends FormEditor {
  static labels = { name: "Name", icon: "Icon", color: "Icon colour", background: "Background", look: "Look" };
  static schema = [
    { name: "name", selector: { text: {} } },
    { name: "icon", selector: { icon: {} } },
    { name: "color", selector: { ui_color: {} } },
    { name: "background", selector: BG_SELECT },
    LOOK,
  ];
}

class MeshCoreMessengerPageCardEditor extends FormEditor {
  static labels = { look: "Look" };
  static schema = [LOOK];
}

if (typeof customElements !== "undefined") {
  const define = (n, c) => customElements.get(n) || customElements.define(n, c);
  define("meshcore-messenger-card", MeshCoreMessengerCard);
  define("meshcore-messenger-center-card", MeshCoreMessengerCenterCard);
  define("meshcore-messenger-page-card", MeshCoreMessengerPageCard);
  define("meshcore-messenger-page-card-editor", MeshCoreMessengerPageCardEditor);
  define("meshcore-messenger-card-editor", MeshCoreMessengerCardEditor);
  define("meshcore-messenger-center-card-editor", MeshCoreMessengerCenterCardEditor);
  window.customCards = window.customCards || [];
  for (const c of [
    { type: "meshcore-messenger-card", name: "MeshCore Messenger: new messages", description: "Shows new MeshCore messages; tap to read and answer them." },
    { type: "meshcore-messenger-center-card", name: "MeshCore Messenger: message center", description: "Button that opens the message center to write to a person or a group." },
    { type: "meshcore-messenger-page-card", name: "MeshCore Messenger: page", description: "The whole message center as a card: conversations on one side, the open one on the other." },
  ]) {
    if (!window.customCards.some((x) => x.type === c.type)) window.customCards.push({ ...c, preview: false });
  }
  console.info(`%c MESHCORE-MESSENGER %c ${VERSION} `, "background:#6a74d3;color:#fff;border-radius:3px 0 0 3px", "background:#333;color:#fff;border-radius:0 3px 3px 0");
}
