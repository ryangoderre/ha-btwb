"""How stored results are shown: calendar text and "on this day".

Plain Python (no Home Assistant imports) so it can be unit tested.
"""
from __future__ import annotations

from calendar import isleap
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
import re
from typing import Any

from .const import BASE_URL

# "5625 lbs | 105 lbs, 125 lbs, ..." -> total volume, then the loads.
_WEIGHT_TOTAL_RE = re.compile(r"^[\d.,]+ (lbs|kg)$")


def display_result(result: str) -> str:
    """The score as a person reads it.

    Lift results lead with total volume, which nobody remembers; the loads
    after "|" are the interesting part. Everything else is shown as is.
    """
    if not result:
        return "Completed"
    total, sep, rest = result.partition(" | ")
    if sep and _WEIGHT_TOTAL_RE.match(total):
        return rest
    return result


def rx_label(rx: bool | None) -> str:
    return {True: "Rx'd", False: "Scaled"}.get(rx, "")


def session_url(session_id: str) -> str:
    return f"{BASE_URL}/workout_sessions/{session_id}"


def result_item(r: dict[str, Any]) -> dict[str, Any]:
    """A stored result as the sidebar panel shows it."""
    return {
        "id": r["id"],
        "date": r["date"],
        "workout": r["workout"],
        "result": display_result(r["result"]),
        "rx": r["rx"],
        "description": r.get("description") or "",
        "notes": r.get("notes") or "",
        "change": r.get("change"),
        "improved": r.get("improved"),
        "url": session_url(r["id"]),
    }


def same_day_all_years(
    by_date: dict[str, list[dict[str, Any]]], month: int, day: int, today: date
) -> list[dict[str, Any]]:
    """Every year's results on this month and day, newest first (for the panel).

    Unlike on_this_day this works for any date and includes the current
    year; only today's own results are left out (they aren't history yet).
    """
    suffix = f"-{month:02d}-{day:02d}"
    days = sorted(
        (d for d in by_date if d.endswith(suffix) and d != today.isoformat()),
        reverse=True,
    )
    return [
        {**result_item(r), "year": int(d[:4]), "years_ago": today.year - int(d[:4])}
        for d in days
        for r in reversed(by_date[d])  # later-logged first, like search
    ]


def index_by_date(results: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """ISO date -> that day's results, in the order they were logged."""
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_date[r["date"]].append(r)
    for day in by_date.values():
        day.sort(key=lambda r: int(r["id"]))  # session IDs grow over time
    return dict(by_date)


def event_description(r: dict[str, Any]) -> str:
    """Calendar event body: score, then the workout, then notes, then a link."""
    score = " · ".join(p for p in (display_result(r["result"]), rx_label(r["rx"])) if p)
    parts = [score]
    if r.get("description"):
        parts.append(r["description"])
    if r.get("notes"):
        parts.append(f"Notes: {r['notes']}")
    parts.append(session_url(r["id"]))
    return "\n\n".join(parts)


def _same_day_dates(today: date, first_year: int) -> list[date]:
    """This calendar day in each past year, newest first.

    Feb 29 results show on Feb 28 in non-leap years, so they stay in February.
    """
    days = []
    for year in range(today.year - 1, first_year - 1, -1):
        if today.month == 2 and today.day == 29 and not isleap(year):
            continue  # shown on that year's Feb 28 instead (see below)
        days.append(date(year, today.month, today.day))
        if today.month == 2 and today.day == 28 and not isleap(today.year) and isleap(year):
            days.append(date(year, 2, 29))
    return days


def on_this_day(
    by_date: dict[str, list[dict[str, Any]]], today: date
) -> list[dict[str, Any]]:
    """Past years' results on today's month and day, newest first."""
    if not by_date:
        return []
    first_year = int(min(by_date)[:4])
    workouts = []
    for day in _same_day_dates(today, first_year):
        for r in by_date.get(day.isoformat(), []):
            workouts.append(
                {
                    "date": r["date"],
                    "year": day.year,
                    "years_ago": today.year - day.year,
                    "workout": r["workout"],
                    "result": display_result(r["result"]),
                    "rx": r["rx"],
                    "notes": r["notes"],
                    "url": session_url(r["id"]),
                }
            )
    return workouts


def backfill_message(results: Iterable[dict[str, Any]]) -> str:
    """The notification text when the first history download finishes."""
    dates = sorted(r["date"] for r in results if r.get("date"))
    if not dates:
        return (
            "Your BTWB history is downloaded, but it has no results yet. New "
            "results show up after the daily sync."
        )
    first, last = dates[0][:4], dates[-1][:4]
    years = first if first == last else f"{first} to {last}"
    count = f"{len(dates):,} result{'' if len(dates) == 1 else 's'}"
    return (
        f"Your BTWB history is downloaded: {count} from {years}.\n\n"
        "Open [BTWB](/btwb) in the sidebar to see your Fitness Level, what you did "
        "on this day in past years, search your workouts and see your records. "
        "New results are picked up every day."
    )
