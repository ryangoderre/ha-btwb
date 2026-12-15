"""Local copy of the account's workout history and latest Fitness Level
(JSON in .storage/)."""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, SAVE_DELAY, STORAGE_VERSION
from .display import index_by_date
from .records import Records
from .search import search_text


class HistoryStore:
    """Results keyed by BTWB session ID, plus sync bookkeeping in ``meta``."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}"
        )
        self.results: dict[str, dict[str, Any]] = {}
        # e.g. backfill_complete, backfill_next_page, last_full_sync, last_sync
        self.meta: dict[str, Any] = {}
        self._by_date: dict[str, list[dict[str, Any]]] | None = None
        self._texts: dict[str, str] | None = None
        self._records: Records | None = None
        # Latest Fitness Level snapshot, so sensors have values right after a
        # restart without re-fetching 9 pages.
        self.fitness: dict[str, Any] | None = None

    async def async_load(self) -> None:
        if data := await self._store.async_load():
            self.results = data.get("results", {})
            self.meta = data.get("meta", {})
            self.fitness = data.get("fitness")
        self._changed()

    def _changed(self) -> None:
        """Drop the lookups built from the results; they're rebuilt on use."""
        self._by_date = None
        self._texts = None
        self._records = None

    @property
    def search_texts(self) -> dict[str, str]:
        """Session ID -> normalized text the panel's search looks in."""
        if self._texts is None:
            self._texts = {sid: search_text(r) for sid, r in self.results.items()}
        return self._texts

    @property
    def records(self) -> Records:
        """Results grouped by lift / workout with their bests (for the panel)."""
        if self._records is None:
            self._records = Records(self.results.values())
        return self._records

    @property
    def by_date(self) -> dict[str, list[dict[str, Any]]]:
        """ISO date -> that day's results; rebuilt lazily after changes."""
        if self._by_date is None:
            self._by_date = index_by_date(self.results.values())
        return self._by_date

    def _data(self) -> dict[str, Any]:
        return {"meta": self.meta, "fitness": self.fitness, "results": self.results}

    def async_add(self, results: list[dict[str, Any]]) -> tuple[int, int]:
        """Insert or update results. Returns (new, changed); saves if either."""
        new = changed = 0
        for result in results:
            old = self.results.get(result["id"])
            if old == result:
                continue
            if old is None:
                new += 1
            else:
                changed += 1
            self.results[result["id"]] = result
        if new or changed:
            self._changed()
            self._schedule_save()
        return new, changed

    def async_delete(self, ids: set[str]) -> int:
        """Remove results by session ID. Returns how many were removed."""
        removed = sum(self.results.pop(i, None) is not None for i in ids)
        if removed:
            self._changed()
            self._schedule_save()
        return removed

    def async_set_fitness(self, snapshot: dict[str, Any]) -> None:
        self.fitness = snapshot
        self._schedule_save()

    def async_set_meta(self, **values: Any) -> None:
        self.meta.update(values)
        self._schedule_save()

    def _schedule_save(self) -> None:
        # Batched; HA also flushes pending writes on shutdown.
        self._store.async_delay_save(self._data, SAVE_DELAY)

    async def async_save(self) -> None:
        await self._store.async_save(self._data())

    async def async_remove(self) -> None:
        await self._store.async_remove()
