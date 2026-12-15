"""Diagnostics download: sync state and counts, no credentials or workout text."""
from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from . import BtwbConfigEntry

TO_REDACT = {CONF_EMAIL, CONF_PASSWORD, "title"}  # the title is the email


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BtwbConfigEntry
) -> dict[str, Any]:
    history, fitness = entry.runtime_data.history, entry.runtime_data.fitness
    store = history.store
    results = list(store.results.values())
    dates = sorted(r["date"] for r in results)
    snapshot = fitness.data or {}
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "history": {
            "meta": store.meta,
            "results": len(results),
            "oldest": dates[0] if dates else None,
            "newest": dates[-1] if dates else None,
            "per_year": dict(sorted(Counter(d[:4] for d in dates).items())),
            "rx": dict(Counter(str(r["rx"]) for r in results)),
            "completed": sum(not r["result"] or r["result"] == "Completed" for r in results),
            "last_update_success": history.last_update_success,
            "rescan_due": history.rescan_due,
            "full_resync_running": history.full_resync_running,
        },
        "fitness": {
            "fetched_at": snapshot.get("fetched_at"),
            "last_updated": snapshot.get("last_updated"),
            "level": snapshot.get("level"),
            "confidence": snapshot.get("confidence"),
            "categories": {
                slug: {
                    "level": cat.get("level"),
                    "confidence": cat.get("confidence"),
                    "results": len(cat.get("results", [])),
                    "expired": sum(r["expired"] for r in cat.get("results", [])),
                }
                for slug, cat in snapshot.get("categories", {}).items()
            },
            "is_stale": fitness.is_stale,
            "last_update_success": fitness.last_update_success,
        },
    }
