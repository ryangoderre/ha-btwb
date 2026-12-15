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
"""
from __future__ import annotations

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
    for link in soup.find_all("a", href=_NEXT_HREF_RE):
        if "next" in link.get_text().lower():
            page.next_page = int(_NEXT_HREF_RE.search(link["href"]).group(1))
            break
    return page
