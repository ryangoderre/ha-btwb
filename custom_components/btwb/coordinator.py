"""Keep local data current from BTWB and tell entities when it changes.

HistoryCoordinator: entities read the store directly (it is local); a refresh
is the incremental sync, or every RESCAN_DAYS a re-scan of the first
RESCAN_PAGES pages that also picks up edits and deletions. Runs at startup,
daily at SYNC_TIME, and on ``homeassistant.update_entity`` for the calendar
or "on this day" sensor. ``btwb.full_resync`` re-reads everything.

FitnessCoordinator: fetches the Fitness Level overview + 8 category pages
every FITNESS_INTERVAL and keeps the snapshot in the store, so a restart shows
the last values without re-fetching.

Both stay available when BTWB can't be reached: what they show is the last
data fetched, and the next run catches up.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ServiceValidationError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .api import BtwbAuthError, BtwbClient, BtwbError
from .const import (
    BACKFILL_RETRY,
    DOMAIN,
    FITNESS_CATEGORIES,
    FITNESS_INTERVAL,
    FITNESS_PATH,
    RESCAN_DAYS,
    RESCAN_PAGES,
)
from .display import backfill_message
from .fitness import is_pending, parse_category, parse_overview
from .history import async_backfill, async_rescan, async_sync_recent
from .store import HistoryStore

_LOGGER = logging.getLogger(__name__)


@dataclass
class BtwbData:
    """What an entry keeps in runtime_data."""

    history: HistoryCoordinator
    fitness: FitnessCoordinator


class HistoryCoordinator(DataUpdateCoordinator[None]):
    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BtwbClient,
        store: HistoryStore,
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} history",
            update_interval=None,
        )
        self.client = client
        self.store = store
        self.full_resync_running = False

    @property
    def rescan_due(self) -> bool:
        last = self.store.meta.get("last_rescan") or self.store.meta.get("last_full_sync")
        if not last:
            return True
        return dt_util.utcnow() - datetime.fromisoformat(last) >= timedelta(days=RESCAN_DAYS)

    async def _async_update_data(self) -> None:
        if not self.store.meta.get("backfill_complete"):
            return  # the backfill is still fetching everything
        try:
            if self.rescan_due:
                await async_rescan(self.hass, self.client, self.store, RESCAN_PAGES)
                now = dt_util.utcnow().isoformat()
                self.store.async_set_meta(last_rescan=now, last_sync=now)
            else:
                await async_sync_recent(self.hass, self.client, self.store)
        except BtwbAuthError as err:
            raise ConfigEntryAuthFailed("BTWB rejected the email or password") from err
        except BtwbError as err:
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
        # Only the first download gets here (later syncs and resyncs don't), so
        # this says once that the history is ready.
        persistent_notification.async_create(
            self.hass,
            backfill_message(self.store.results.values()),
            title="BTWB history downloaded",
            notification_id=f"{DOMAIN}_backfill_{self.config_entry.entry_id}",
        )
        # Pick up anything logged on page 1 while the backfill was paging.
        await self.async_refresh()

    @callback
    def async_start_full_resync(self) -> None:
        """Re-read every page in the background (btwb.full_resync)."""
        if not self.store.meta.get("backfill_complete"):
            raise ServiceValidationError(
                "The first download of the BTWB history is still running"
            )
        if self.full_resync_running:
            raise ServiceValidationError("A BTWB full resync is already running")
        self.full_resync_running = True
        self.config_entry.async_create_background_task(
            self.hass, self._async_full_resync(), "btwb full resync"
        )

    async def _async_full_resync(self) -> None:
        notification_id = f"{DOMAIN}_full_resync_{self.config_entry.entry_id}"
        title = "BTWB full resync"
        _LOGGER.info("BTWB full resync started")
        try:
            stats = await async_rescan(self.hass, self.client, self.store, None)
        except BtwbAuthError:
            self.config_entry.async_start_reauth(self.hass)
            message = "Stopped: BTWB rejected the saved password. Sign in again, then retry."
        except BtwbError as err:
            message = f"Stopped: {err}. Nothing was deleted; try again later."
        else:
            now = dt_util.utcnow().isoformat()
            self.store.async_set_meta(last_full_sync=now, last_rescan=now, last_sync=now)
            await self.store.async_save()
            self.async_update_listeners()
            message = (
                f"Read {stats['pages']} pages: {len(self.store.results)} results stored "
                f"({stats['new']} new, {stats['changed']} changed, "
                f"{stats['removed']} removed)."
            )
        finally:
            self.full_resync_running = False
        persistent_notification.async_create(
            self.hass, message, title=title, notification_id=notification_id
        )


async def async_fetch_fitness(hass: HomeAssistant, client: BtwbClient) -> dict[str, Any]:
    """Overview + every category page -> one snapshot."""
    base = FITNESS_PATH.format(member_id=client.member_id)
    overview = await hass.async_add_executor_job(
        parse_overview, await client.async_get_html(base)
    )
    for slug in FITNESS_CATEGORIES:
        html = await client.async_get_html(f"{base}/{slug}")
        results = await hass.async_add_executor_job(parse_category, html)
        overview["categories"].setdefault(slug, {})["results"] = results
    overview["fetched_at"] = dt_util.utcnow().isoformat()
    return overview


class FitnessCoordinator(DataUpdateCoordinator[dict[str, Any] | None]):
    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BtwbClient,
        store: HistoryStore,
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} fitness level",
            update_interval=timedelta(seconds=FITNESS_INTERVAL),
        )
        self.client = client
        self.store = store
        self.data = store.fitness

    @property
    def is_stale(self) -> bool:
        if not self.data or not (fetched := self.data.get("fetched_at")):
            return True
        age = dt_util.utcnow() - datetime.fromisoformat(fetched)
        return age >= timedelta(seconds=FITNESS_INTERVAL)

    @property
    def has_pending(self) -> bool:
        """A result counts but BTWB hasn't given it a level yet."""
        return any(
            is_pending(card)
            for cat in (self.data or {}).get("categories", {}).values()
            for card in cat.get("results", [])
        )

    async def _async_update_data(self) -> dict[str, Any] | None:
        try:
            snapshot = await async_fetch_fitness(self.hass, self.client)
        except BtwbAuthError as err:
            raise ConfigEntryAuthFailed("BTWB rejected the email or password") from err
        except (BtwbError, ValueError) as err:
            # ValueError: the page layout changed. Keep the last snapshot.
            _LOGGER.warning("BTWB Fitness Level refresh failed: %s", err)
            return self.data
        self.store.async_set_fitness(snapshot)
        return snapshot
