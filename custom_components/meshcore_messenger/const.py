"""Constants for MeshCore Messenger."""

from homeassistant.const import Platform

DOMAIN = "meshcore_messenger"
MESHCORE_DOMAIN = "meshcore"
VERSION = "0.7.0"

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]

STORAGE_KEY = DOMAIN
OLD_STORAGE_KEY = "meshcore_inbox"  # the name before 0.5.0
STORAGE_VERSION = 1

CONF_MESHCORE_ENTRY = "meshcore_entry_id"
CONF_NOTIFY = "notify_channels"
CONF_KEEP = "keep_messages"
DEFAULT_KEEP = 100
CONF_AUTO_ADD = "auto_add_people"
DEFAULT_AUTO_ADD = True
CONF_PROTECT_FIRMWARE = "keep_firmware_update_off"  # custom radio builds: never offer the stock firmware
DEFAULT_PROTECT_FIRMWARE = False
ISSUE_CONTACTS = "radio_contacts_nearly_full"

# Remote control over direct messages (see remote.py)
CONF_REMOTE_ENABLED = "remote_enabled"
CONF_REMOTE_AGENT = "remote_agent"
CONF_REMOTE_USERS = "remote_users"
CONF_REMOTE_DOMAINS = "remote_domains"
CONF_REMOTE_PREFIX = "remote_prefix"
CONF_REMOTE_SESSION = "remote_session_minutes"
CONF_REMOTE_CONFIRM = "remote_confirm_seconds"
CONF_REMOTE_LIMIT = "remote_hourly_limit"
CONF_REMOTE_NOTIFY = "remote_notify"
CONF_REMOTE_ANNOUNCE = "remote_announce"
REMOTE_API_ID = "meshcore_messenger_remote"
REMOTE_API_NAME = "MeshCore remote control"
ISSUE_REMOTE_AGENT = "remote_agent_unsafe"

EVENT_MESSAGE = "meshcore_message"
EVENT_DELIVERY = "meshcore_delivery_update"
EVENT_CHANGED = f"{DOMAIN}_changed"

FRONTEND_FILE = "meshcore-messenger-card.js"
FRONTEND_URL = f"/{DOMAIN}/{FRONTEND_FILE}"
