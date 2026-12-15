"""Actions (services) for the BTWB integration."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN

FULL_RESYNC_SCHEMA = vol.Schema({vol.Optional("config_entry_id"): cv.string})


async def _async_full_resync(call: ServiceCall) -> None:
    """Re-read the whole history in the background; a notification says when done."""
    hass = call.hass
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
        and call.data.get("config_entry_id") in (None, e.entry_id)
    ]
    if not entries:
        raise ServiceValidationError("No loaded BTWB account matches")
    for entry in entries:
        entry.runtime_data.history.async_start_full_resync()


def async_register_services(hass: HomeAssistant) -> None:
    hass.services.async_register(
        DOMAIN, "full_resync", _async_full_resync, schema=FULL_RESYNC_SCHEMA
    )
