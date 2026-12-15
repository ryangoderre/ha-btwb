"""Beyond the Whiteboard (btwb.com) integration.

Phase 1: sign in on setup so bad credentials and outages surface in the UI.
Platforms (calendar, sensors) arrive in later phases.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import BtwbAuthError, BtwbClient, BtwbError

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[str] = []

type BtwbConfigEntry = ConfigEntry[BtwbClient]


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

    entry.runtime_data = client
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info("BTWB signed in as member %s", member_id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BtwbConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
