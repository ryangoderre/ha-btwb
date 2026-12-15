"""Keeps the stored history current and tells entities when it changes.

Entities read the store directly (it is local); the coordinator's refresh is
the incremental sync from BTWB. It runs at startup, daily at SYNC_TIME, and on
``homeassistant.update_entity`` for any BTWB entity.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .api import BtwbAuthError, BtwbClient, BtwbError
from .const import BACKFILL_RETRY, DOMAIN
from .history import async_backfill, async_sync_recent
from .store import HistoryStore

_LOGGER = logging.getLogger(__name__)


class BtwbCoordinator(DataUpdateCoordinator[None]):
    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BtwbClient,
        store: HistoryStore,
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None
        )
        self.client = client
        self.store = store

    async def _async_update_data(self) -> None:
        if not self.store.meta.get("backfill_complete"):
            return  # the backfill is still fetching everything
        try:
            await async_sync_recent(self.hass, self.client, self.store)
        except BtwbAuthError as err:
            raise ConfigEntryAuthFailed("BTWB rejected the email or password") from err
        except BtwbError as err:
            # Everything shown comes from local storage, so stay available and
            # catch up on the next sync.
            _LOGGER.warning("BTWB sync failed: %s", err)

    @callback
    def async_start_backfill(self) -> None:
        # Background task: cancelled automatically if the entry unloads.
        self.config_entry.async_create_background_task(
            self.hass, self._async_backfill(), "btwb history backfill"
        )

    async def _async_backfill(self) -> None:
        try:
            await async_backfill(self.hass, self.client, self.store)
        except BtwbAuthError:
            _LOGGER.warning("BTWB history backfill stopped: sign-in rejected")
            self.config_entry.async_start_reauth(self.hass)
            return
        except BtwbError as err:
            _LOGGER.warning(
                "BTWB history backfill stopped (%s); retrying in %d minutes",
                err,
                BACKFILL_RETRY // 60,
            )
            self.config_entry.async_on_unload(
                async_call_later(
                    self.hass,
                    BACKFILL_RETRY,
                    callback(lambda _now: self.async_start_backfill()),
                )
            )
            return
        self.async_update_listeners()
        # Pick up anything logged on page 1 while the backfill was paging.
        await self.async_refresh()
