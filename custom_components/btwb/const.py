DOMAIN = "btwb"
NAME = "Beyond the Whiteboard"
VERSION = "0.1.2"  # keep in step with manifest.json

BASE_URL = "https://btwb.com"
SIGNIN_PATH = "/signin"
SESSION_PATH = "/session"

# Sent on every request so BTWB can tell what is calling and where to find the
# project. Software only: never put the user's account or email in here.
PROJECT_URL = "https://github.com/ryangoderre/ha-btwb"
USER_AGENT = f"ha-btwb/{VERSION} (Home Assistant custom integration; +{PROJECT_URL})"
REQUEST_TIMEOUT = 30  # seconds
REQUEST_INTERVAL = 1.0  # min seconds between requests to btwb.com

CONF_MEMBER_ID = "member_id"

HISTORY_PATH = "/members/{member_id}/workout_sessions"  # ?page=N, 15 per page
MAX_HISTORY_PAGES = 2000  # safety stop; ~190 pages as of Dec 2026
BACKFILL_RETRY = 30 * 60  # seconds before retrying a failed backfill
SYNC_TIME = (21, 0)  # local (hour, minute) of the daily sync; also runs at startup
RESCAN_DAYS = 7  # the daily sync becomes a re-scan (edits, deletes) this often
RESCAN_PAGES = 4  # pages a re-scan reads: ~60 results, about 2 months
# A re-scan deletes at most this many results at once (2%, or 10 if more),
# so a glitch that hides results on BTWB can't wipe the local history.
MAX_DELETES_SHARE = 0.02
MAX_DELETES_MIN = 10

FITNESS_PATH = "/analyze/members/{member_id}/fitness_level"  # + /<slug>
FITNESS_INTERVAL = 12 * 60 * 60  # seconds between Fitness Level refreshes (9 pages)
# Category slug -> sensor name ("<name> level").
FITNESS_CATEGORIES = {
    "powerlifts": "Power Lifts",
    "olympiclifts": "Olympic Lifts",
    "speed": "Speed",
    "endurance": "Endurance",
    "body_weight_metcon": "Bodyweight Metcon",
    "heavy_metcon": "Heavy Metcon",
    "light_metcon": "Light Metcon",
    "long_metcon": "Long Metcon",
}

STORAGE_VERSION = 1
SAVE_DELAY = 10  # seconds; batches the many small writes during a backfill

# frontend/ (the custom:btwb-level-card card and the sidebar panel) is served
# by the integration at STATIC_URL.
STATIC_URL = "/btwb_static"
FRONTEND_DIR = "frontend"
CARD_FILE = "btwb-level-card.js"
PANEL_FILE = "btwb-panel.js"
PANEL_PATH = "btwb"  # the panel's URL: /btwb
PANEL_TITLE = "BTWB"
PANEL_ICON = "mdi:weight-lifter"

# Optional icon set for the Fitness Level types (btwb:fox ... btwb:dragon),
# made locally by scripts/make_level_icons.py from BTWB's artwork. Loaded into
# the frontend when present; never shipped with the integration.
ICONS_FILE = "www/btwb/btwb-icons.js"
ICONS_URL = "/local/btwb/btwb-icons.js"
DATA_ICONS = f"{DOMAIN}_icons"
