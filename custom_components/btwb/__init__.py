"""Beyond the Whiteboard (btwb.com) integration.

Signs in on setup so bad credentials and outages surface in the UI, keeps a
local copy of the workout history (backfilled once, then synced daily) and
serves it as a calendar and an "on this day" sensor, plus Fitness Level
sensors refreshed every few hours.
"""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .api import BtwbAuthError, BtwbClient, BtwbError
from .const import (
    CARD_FILE,
    DATA_ICONS,
    DOMAIN,
    FRONTEND_DIR,
    ICONS_FILE,
    ICONS_URL,
    PANEL_FILE,
    PANEL_ICON,
    PANEL_PATH,
    PANEL_TITLE,
    STATIC_URL,
    SYNC_TIME,
)
from .coordinator import BtwbData, FitnessCoordinator, HistoryCoordinator
from .services import async_register_services
from .store import HistoryStore
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.CALENDAR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type BtwbConfigEntry = ConfigEntry[BtwbData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    # Actions are registered once for the integration, not per account.
    async_register_services(hass)

    async_register_websocket(hass)

    # frontend/ holds the dashboard card and the sidebar panel; the card is
    # loaded on every page, the panel when it's opened. The type icon set is
    # loaded too if the user has made one (see README). File times in the
    # URLs make browsers fetch them again after a change.
    frontend = Path(__file__).parent / FRONTEND_DIR
    icons = Path(hass.config.path(ICONS_FILE))

    def _mtimes() -> tuple[int, int, int | None]:
        return (
            int((frontend / CARD_FILE).stat().st_mtime),
            int((frontend / PANEL_FILE).stat().st_mtime),
            int(icons.stat().st_mtime) if icons.is_file() else None,
        )

    card_v, panel_v, icons_v = await hass.async_add_executor_job(_mtimes)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(frontend), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{STATIC_URL}/{CARD_FILE}?v={card_v}")
    if icons_v is not None:
        add_extra_js_url(hass, f"{ICONS_URL}?v={icons_v}")
        hass.data[DATA_ICONS] = True
        _LOGGER.debug("Loaded the BTWB type icons from %s", icons)

    # The BTWB sidebar panel, for every user.
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="btwb-panel",
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/{PANEL_FILE}?v={panel_v}",
        require_admin=False,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BtwbConfigEntry) -> bool:
    # Own cookie jar per account; HA detaches it when the entry unloads.
    session = async_create_clientsession(hass)
    client = BtwbClient(session, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    try:
        member_id = await client.async_login()
    except BtwbAuthError as err:
        raise ConfigEntryAuthFailed("BTWB rejected the email or password") from err
    except BtwbError as err:
        raise ConfigEntryNotReady(f"Could not sign in to BTWB: {err}") from err

    if member_id != entry.unique_id:
        _LOGGER.warning(
            "BTWB signed in as member %s, but this entry is for member %s",
            member_id,
            entry.unique_id,
        )

    store = HistoryStore(hass, entry.entry_id)
    await store.async_load()
    history = HistoryCoordinator(hass, entry, client, store)
    fitness = FitnessCoordinator(hass, entry, client, store)
    entry.runtime_data = BtwbData(history, fitness)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info(
        "BTWB signed in as member %s; %d results stored", member_id, len(store.results)
    )

    async def _on_started(_hass: HomeAssistant) -> None:
        # After startup, so the first fetches don't slow HA's boot.
        if store.meta.get("backfill_complete"):
            await history.async_refresh()
        else:
            history.async_start_backfill()
        if fitness.is_stale:  # else the stored snapshot is recent enough
            await fitness.async_refresh()

    async def _daily_sync(_now) -> None:
        await history.async_refresh()
        # A result without its level yet: look again now instead of waiting
        # out the rest of FITNESS_INTERVAL (9 page loads, once a day at most).
        if fitness.has_pending:
            await fitness.async_refresh()

    async def _midnight(_now) -> None:
        history.async_update_listeners()  # "on this day" moves to the new date

    entry.async_on_unload(async_at_started(hass, _on_started))
    entry.async_on_unload(
        async_track_time_change(
            hass, _daily_sync, hour=SYNC_TIME[0], minute=SYNC_TIME[1], second=0
        )
    )
    entry.async_on_unload(
        async_track_time_change(hass, _midnight, hour=0, minute=0, second=1)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BtwbConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: BtwbConfigEntry) -> None:
    """Delete the stored history when the integration is removed."""
    await HistoryStore(hass, entry.entry_id).async_remove()
