"""Parse BTWB's workout-history list page (/members/<id>/workout_sessions).

Plain Python (no Home Assistant imports) so it can be unit tested.

Each result is an ``li.workout_session`` whose title looks like::

    <div class="item_title">
      <a href="/workouts/93-back-squat-3-3-3-3-3">Back Squat : 3-3-3-3-3</a> :
      <b><a href="/workout_sessions/133310745">3225 lbs | 215 lbs, ... | Rx'd</a></b>
      <span class="worsened">-577.974 lbs</span>
    </div>

so the workout name and the result are separate links; no need to split the
text on " : " (workout names contain it too).

The list is sorted by workout date, newest first (session IDs are not in
order), so a scan of pages 1..N covers every result dated after the oldest
date it reached.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
import logging
import re
from typing import Any

from bs4 import BeautifulSoup, Tag

_LOGGER = logging.getLogger(__name__)

DATE_FORMAT = "%B %d, %Y"  # "December 09, 2026"
RX_FLAGS = {"Rx'd": True, "Not Rx'd": False}

_SESSION_ID_RE = re.compile(r"^workout_session_(\d+)$")
_WORKOUT_HREF_RE = re.compile(r"^/workouts/(\d+)")
_NEXT_HREF_RE = re.compile(r"workout_sessions\?page=(\d+)")


@dataclass
class HistoryPage:
    results: list[dict[str, Any]] = field(default_factory=list)
    next_page: int | None = None  # from the "Load next 15" link; None on the last page
    skipped: int = 0  # results that couldn't be parsed


def _multiline(el: Tag | None) -> str:
    """Element text with line breaks kept and indentation trimmed."""
    if el is None:
        return ""
    for br in el.find_all("br"):
        br.replace_with("\n")
    lines = [line.strip() for line in el.get_text().splitlines()]
    return "\n".join(lines).strip()


def _split_result(text: str) -> tuple[str, bool | None]:
    """'225 lbs | 225 lbs | Rx'd' -> ('225 lbs | 225 lbs', True)."""
    parts = [p.strip() for p in text.split("|")]
    if parts and parts[-1] in RX_FLAGS:
        return " | ".join(parts[:-1]), RX_FLAGS[parts[-1]]
    return " | ".join(parts), None


def parse_result(li: Tag) -> dict[str, Any] | None:
    """One ``li.workout_session`` -> a result dict, or None if unusable."""
    if not (m := _SESSION_ID_RE.match(li.get("id", ""))):
        return None
    session_id = m.group(1)

    date_el = li.select_one(".post-privacy-text")
    date_text = date_el.get_text(strip=True) if date_el else ""
    try:
        day = datetime.strptime(date_text, DATE_FORMAT).date()
    except ValueError:
        _LOGGER.warning("BTWB result %s: unreadable date %r", session_id, date_text)
        return None

    title = li.select_one(".item_title")
    workout_link = title.find("a", href=_WORKOUT_HREF_RE) if title else None
    result_el = title.find("b") if title else None
    if workout_link is None or result_el is None:
        _LOGGER.warning("BTWB result %s: unexpected title layout", session_id)
        return None

    result, rx = _split_result(" ".join(result_el.get_text().split()))
    change_el = title.find("span", class_=("improved", "worsened"))

    return {
        "id": session_id,
        "date": day.isoformat(),
        "workout": " ".join(workout_link.get_text().split()),
        "workout_id": _WORKOUT_HREF_RE.match(workout_link["href"]).group(1),
        "result": result,
        "rx": rx,
        "description": _multiline(li.select_one(".workout-description")),
        "notes": _multiline(li.select_one(".feed_item_info > i")),
        "change": change_el.get_text(strip=True) if change_el else None,
        "improved": ("improved" in change_el["class"]) if change_el else None,
    }


def parse_history_page(html: str) -> HistoryPage:
    soup = BeautifulSoup(html, "html.parser")
    page = HistoryPage()
    for li in soup.select("li.workout_session"):
        if (result := parse_result(li)) is not None:
            page.results.append(result)
        else:
            page.skipped += 1
    for link in soup.find_all("a", href=_NEXT_HREF_RE):
        if "next" in link.get_text().lower():
            page.next_page = int(_NEXT_HREF_RE.search(link["href"]).group(1))
            break
    return page


def deleted_ids(
    stored: Mapping[str, Mapping[str, Any]],
    known_before: Iterable[str],
    seen: set[str],
    oldest_seen: str | None,
    reached_end: bool,
) -> set[str]:
    """Stored results a re-scan shows were deleted on BTWB.

    Only results that were stored before the scan started count (anything
    added meanwhile, e.g. by a sync, stays). A scan that reached the last page
    covers everything; one that stopped early covers only dates *after* the
    oldest it saw (that day may continue on the next page).
    """
    candidates = {i for i in known_before if i in stored and i not in seen}
    if reached_end:
        return candidates
    if oldest_seen is None:
        return set()
    return {i for i in candidates if stored[i]["date"] > oldest_seen}
