"""Websocket commands for the BTWB sidebar panel.

All answers come from the local store: the panel never causes a request to
btwb.com. Any signed-in Home Assistant user may call them (the panel is open
to everyone).
"""
from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, FITNESS_CATEGORIES
from .display import result_item, same_day_all_years, session_url
from .fitness import is_pending, level_type
from .search import search
from .store import HistoryStore

MAX_LIMIT = 200
_ISO_DATE = vol.Match(r"^\d{4}-\d{2}-\d{2}$")
_ENTRY = vol.Optional("entry_id")


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    for command in (ws_entries, ws_fitness, ws_on_this_day, ws_search, ws_records, ws_record):
        websocket_api.async_register_command(hass, command)


def _store(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> HistoryStore | None:
    """The requested account's store (default: the first), or None after an error."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if entry_id := msg.get("entry_id"):
        entries = [e for e in entries if e.entry_id == entry_id]
    if not entries:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No BTWB account is set up")
        return None
    return entries[0].runtime_data.history.store


@websocket_api.websocket_command({vol.Required("type"): "btwb/entries"})
@callback
def ws_entries(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The BTWB accounts that are set up, for the panel's account picker."""
    connection.send_result(
        msg["id"],
        [
            {
                "entry_id": e.entry_id,
                "title": e.title,
                "results": len(e.runtime_data.history.store.results),
            }
            for e in hass.config_entries.async_loaded_entries(DOMAIN)
        ],
    )


@websocket_api.websocket_command({vol.Required("type"): "btwb/fitness", _ENTRY: str})
@callback
def ws_fitness(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The latest Fitness Level snapshot, with the type of every level."""
    if (store := _store(hass, connection, msg)) is None:
        return
    snapshot = store.fitness
    if not snapshot:
        connection.send_result(msg["id"], None)
        return
    categories = {
        slug: {
            **cat,
            # Full names, as the sensors use ("Light Metcon", not "Light").
            "name": FITNESS_CATEGORIES.get(slug, cat.get("name") or slug),
            "type": level_type(cat.get("level")),
            "results": [
                {
                    **card,
                    "type": level_type(card.get("level")),
                    "pending": is_pending(card),
                    "url": session_url(card["session_id"]) if card.get("session_id") else None,
                    # Speed / endurance cards are titled by distance ("400M Run");
                    # their source workout names the group then.
                    "group": store.records.key_for_name(card.get("name") or "")
                    or store.records.key_for_name(card.get("source") or ""),
                }
                for card in cat.get("results", [])
            ],
        }
        for slug, cat in snapshot.get("categories", {}).items()
    }
    connection.send_result(
        msg["id"],
        {**snapshot, "type": level_type(snapshot.get("level")), "categories": categories},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "btwb/on_this_day",
        _ENTRY: str,
        vol.Required("month"): vol.All(int, vol.Range(1, 12)),
        vol.Required("day"): vol.All(int, vol.Range(1, 31)),
    }
)
@callback
def ws_on_this_day(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Every year's results on a month and day, newest first."""
    if (store := _store(hass, connection, msg)) is None:
        return
    today: date = dt_util.now().date()
    items = same_day_all_years(store.by_date, msg["month"], msg["day"], today)
    connection.send_result(msg["id"], _with_groups(store, items))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "btwb/search",
        _ENTRY: str,
        vol.Optional("query", default=""): str,
        vol.Optional("start"): _ISO_DATE,
        vol.Optional("end"): _ISO_DATE,
        vol.Optional("rx"): vol.Any(None, bool),
        vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0)),
        vol.Optional("limit", default=50): vol.All(int, vol.Range(1, MAX_LIMIT)),
    }
)
@callback
def ws_search(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Results matching the query and filters, newest first, one page at a time."""
    if (store := _store(hass, connection, msg)) is None:
        return
    hits = search(
        store.results.values(),
        store.search_texts,
        msg["query"],
        msg.get("start"),
        msg.get("end"),
        msg.get("rx"),
    )
    page = hits[msg["offset"] : msg["offset"] + msg["limit"]]
    connection.send_result(
        msg["id"],
        {"total": len(hits), "results": _with_groups(store, [result_item(r) for r in page])},
    )


def _with_groups(store: HistoryStore, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each result's lift / workout group, so the panel can open its records."""
    keys = store.records.key_by_id
    return [{**item, "group": keys.get(item["id"])} for item in items]


@websocket_api.websocket_command({vol.Required("type"): "btwb/records", _ENTRY: str})
@callback
def ws_records(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Every lift, and every workout done twice or more, with its best."""
    if (store := _store(hass, connection, msg)) is None:
        return
    connection.send_result(msg["id"], store.records.summaries())


@websocket_api.websocket_command(
    {vol.Required("type"): "btwb/record", _ENTRY: str, vol.Required("key"): str}
)
@callback
def ws_record(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """One lift or workout: bests, every attempt and the series to chart."""
    if (store := _store(hass, connection, msg)) is None:
        return
    if (detail := store.records.detail(msg["key"])) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No such lift or workout")
        return
    connection.send_result(msg["id"], detail)
