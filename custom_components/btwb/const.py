DOMAIN = "btwb"
NAME = "Beyond the Whiteboard"
VERSION = "0.1.0"  # keep in step with manifest.json

BASE_URL = "https://btwb.com"
SIGNIN_PATH = "/signin"
SESSION_PATH = "/session"

# Sent on every request so BTWB can tell who is calling.
USER_AGENT = f"ha-btwb/{VERSION} (Home Assistant custom integration)"
REQUEST_TIMEOUT = 30  # seconds

CONF_MEMBER_ID = "member_id"
