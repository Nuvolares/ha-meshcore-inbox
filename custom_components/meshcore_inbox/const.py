"""Constants for MeshCore Inbox."""

from homeassistant.const import Platform

DOMAIN = "meshcore_inbox"
MESHCORE_DOMAIN = "meshcore"
VERSION = "0.3.0"

PLATFORMS = [Platform.SENSOR]

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1

CONF_MESHCORE_ENTRY = "meshcore_entry_id"
CONF_NOTIFY = "notify_channels"
CONF_KEEP = "keep_messages"
DEFAULT_KEEP = 100
CONF_AUTO_ADD = "auto_add_people"
DEFAULT_AUTO_ADD = True

EVENT_MESSAGE = "meshcore_message"
EVENT_DELIVERY = "meshcore_delivery_update"
EVENT_CHANGED = f"{DOMAIN}_changed"

FRONTEND_FILE = "meshcore-inbox-card.js"
FRONTEND_URL = f"/{DOMAIN}/{FRONTEND_FILE}"
