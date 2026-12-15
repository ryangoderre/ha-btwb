"""Beyond the Whiteboard (btwb.com) integration.

Signs in on setup so bad credentials and outages surface in the UI, then
backfills the workout history into local storage in the background.
Platforms (calendar, sensors) arrive in later phases.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_call_later

from .api import BtwbAuthError, BtwbClient, BtwbError
from .const import BACKFILL_RETRY
from .history import async_backfill
from .store import HistoryStore

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[str] = []


@dataclass
class BtwbData:
    client: BtwbClient
    store: HistoryStore


type BtwbConfigEntry = ConfigEntry[BtwbData]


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
    entry.runtime_data = BtwbData(client, store)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info(
        "BTWB signed in as member %s; %d results stored", member_id, len(store.results)
    )

    if not store.meta.get("backfill_complete"):
        _start_backfill(hass, entry)
    return True


@callback
def _start_backfill(hass: HomeAssistant, entry: BtwbConfigEntry) -> None:
    # Background task: cancelled automatically if the entry unloads.
    entry.async_create_background_task(
        hass, _async_run_backfill(hass, entry), "btwb history backfill"
    )


async def _async_run_backfill(hass: HomeAssistant, entry: BtwbConfigEntry) -> None:
    data = entry.runtime_data
    try:
        await async_backfill(hass, data.client, data.store)
    except BtwbAuthError:
        _LOGGER.warning("BTWB history backfill stopped: sign-in rejected")
        entry.async_start_reauth(hass)
    except BtwbError as err:
        _LOGGER.warning(
            "BTWB history backfill stopped (%s); retrying in %d minutes",
            err,
            BACKFILL_RETRY // 60,
        )
        entry.async_on_unload(
            async_call_later(
                hass, BACKFILL_RETRY, callback(lambda _now: _start_backfill(hass, entry))
            )
        )


async def async_unload_entry(hass: HomeAssistant, entry: BtwbConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: BtwbConfigEntry) -> None:
    """Delete the stored history when the integration is removed."""
    await HistoryStore(hass, entry.entry_id).async_remove()
