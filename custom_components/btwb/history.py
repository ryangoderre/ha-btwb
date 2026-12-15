"""Fetch workout history from BTWB into the store."""
from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import BtwbClient
from .const import HISTORY_PATH, MAX_HISTORY_PAGES
from .parser import HistoryPage, parse_history_page
from .store import HistoryStore

_LOGGER = logging.getLogger(__name__)


async def async_fetch_history_page(
    hass: HomeAssistant, client: BtwbClient, page: int
) -> HistoryPage:
    html = await client.async_get_html(
        f"{HISTORY_PATH.format(member_id=client.member_id)}?page={page}"
    )
    # bs4 on a ~140 KB page is slow enough (more so on a Pi) to keep off the loop.
    return await hass.async_add_executor_job(parse_history_page, html)


async def async_backfill(
    hass: HomeAssistant, client: BtwbClient, store: HistoryStore
) -> None:
    """Page through the whole history, oldest page last.

    Resumable: the next page is saved after each one, so a restart picks up
    where it stopped. The client spaces requests out (REQUEST_INTERVAL), so
    ~190 pages take a few minutes. Results posted meanwhile push the list
    down, which only means seeing a few results twice: nothing is missed.
    """
    page = store.meta.get("backfill_next_page", 1)
    _LOGGER.info(
        "BTWB history backfill %s at page %d",
        "starting" if page == 1 else "resuming",
        page,
    )
    while True:
        parsed = await async_fetch_history_page(hass, client, page)
        new, changed = store.async_add(parsed.results)
        _LOGGER.debug(
            "BTWB history page %d: %d results, %d new, %d changed",
            page,
            len(parsed.results),
            new,
            changed,
        )
        if not parsed.results or parsed.next_page is None:
            break
        if parsed.next_page <= page or parsed.next_page > MAX_HISTORY_PAGES:
            _LOGGER.warning("BTWB history: stopping at odd next page %s", parsed.next_page)
            break
        page = parsed.next_page
        store.async_set_meta(backfill_next_page=page)
        if page % 25 == 0:
            _LOGGER.info(
                "BTWB history backfill: page %d, %d results so far",
                page,
                len(store.results),
            )

    store.meta.pop("backfill_next_page", None)
    store.async_set_meta(
        backfill_complete=True,
        backfill_pages=page,
        last_full_sync=dt_util.utcnow().isoformat(),
    )
    await store.async_save()
    _LOGGER.info(
        "BTWB history backfill complete: %d results from %d pages",
        len(store.results),
        page,
    )


async def async_sync_recent(
    hass: HomeAssistant, client: BtwbClient, store: HistoryStore
) -> int:
    """Fetch results logged since the last sync. Returns how many are new.

    Newest results are on page 1. Go on to the next page only while a whole
    page was unseen, so a normal day costs one request.
    """
    page, total_new = 1, 0
    while True:
        parsed = await async_fetch_history_page(hass, client, page)
        new, changed = store.async_add(parsed.results)
        total_new += new
        _LOGGER.debug("BTWB sync page %d: %d new, %d changed", page, new, changed)
        if (
            not parsed.results
            or new < len(parsed.results)
            or parsed.next_page is None
            or parsed.next_page <= page
            or parsed.next_page > MAX_HISTORY_PAGES
        ):
            break
        page = parsed.next_page
    store.async_set_meta(last_sync=dt_util.utcnow().isoformat())
    if total_new:
        _LOGGER.info("BTWB sync: %d new results", total_new)
    return total_new
