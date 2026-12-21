"""Parse BTWB's Fitness Level pages (/analyze/members/<id>/fitness_level[/<slug>]).

Plain Python (no Home Assistant imports) so it can be unit tested.

Overview: overall level + one ``.fl-category-level`` block per category, each
with a change (direction in the class name, number unsigned) and a confidence
shown only as an image, ``confidence_level_small_<1-3>.png``.

Category page: one ``.fl-category-level`` card per result that feeds the
level. Two layouts:
  lifts / speed / endurance: ``<strong>321 lbs</strong><br/>Back Squat : 5-5-5``
  metcons (title is the workout): ``169 reps | Rx'd<br/><span class="improved">1 reps</span>``
Badges sit inside the level element, after the number: expired cards show
"NA" plus ``__value--removed`` "Expired"; a result that just started counting
shows ``__value--added`` "Added" ("77 Added"). Strip every badge before
reading the number. A card that isn't expired but still has no number is
*pending* (``is_pending``): its level shows up on a later refresh.

Results count for one year: the page's default report window is "1 year",
and a Jan 2026 result still counted in Dec 2026 while a Dec 2025 one had
expired (the page text saying "6 months" is wrong).
"""
from __future__ import annotations

from datetime import date, datetime
import re
from typing import Any

from bs4 import BeautifulSoup, Tag

from .parser import DATE_FORMAT, _split_result

CONFIDENCE = {"1": "Low", "2": "Medium", "3": "High"}

# Levels 0-9, 10-19, ... 90-99. BTWB leaves 0-9 blank; "Rabbit" is this
# integration's own name for it (with its own icon), so every level has a type.
LEVEL_TYPES = (
    "Rabbit", "Fox", "Wolf", "Cheetah", "Tiger", "Lion",
    "Grizzly", "Griffin", "Phoenix", "Dragon",
)

_CONFIDENCE_RE = re.compile(r"confidence_level_small_(\d)")
_CATEGORY_HREF_RE = re.compile(r"/fitness_level/([a-z_]+)")
_SESSION_HREF_RE = re.compile(r"/workout_sessions/(\d+)")
_CHANGE_CLASS_RE = re.compile(r"fitness-level__change--(positive|negative|no-change)")
_UPDATED_RE = re.compile(r"([A-Z][a-z]+ \d{1,2}, \d{4})")
_BADGE_PREFIX = "fl-category-level__value--"


def _text(el: Tag | None) -> str:
    return " ".join(el.get_text(" ").split()) if el is not None else ""


def _int(text: str) -> int | None:
    try:
        return int(text.replace(",", ""))
    except ValueError:
        return None  # "NA" and the like


def _date(text: str) -> str | None:
    try:
        return datetime.strptime(text.strip(), DATE_FORMAT).date().isoformat()
    except ValueError:
        return None


def _confidence(el: Tag | None) -> str | None:
    img = el.find("img", src=_CONFIDENCE_RE) if el is not None else None
    return CONFIDENCE.get(_CONFIDENCE_RE.search(img["src"]).group(1)) if img else None


def _change(el: Tag | None) -> tuple[int | None, str | None]:
    """(signed change, period) from a ``.fitness-level__change`` block."""
    if el is None:
        return None, None
    period_el = el.find("span", class_="fitness-level__change--timeframe")
    period = _text(period_el).strip("()") or None
    span = el.find("span", class_=_CHANGE_CLASS_RE)
    if span is None:
        return None, period
    kind = next(m.group(1) for c in span["class"] if (m := _CHANGE_CLASS_RE.match(c)))
    if kind == "no-change":
        return 0, period
    amount = _int(_text(span).lstrip("+-"))
    if amount is None:
        return None, period
    return (-amount if kind == "negative" else amount), period


def level_type(level: int | None) -> str | None:
    """The animal for a level: one per 10 levels (Rabbit below 10, our own).

    Not in the page data: Fox to Dragon are the labelled bands behind BTWB's
    Fitness Level chart (Highcharts ``plotBands`` in btwb.com's
    application.js, Dec 2026), where 0-9 has no label.
    """
    if level is None or level < 0:
        return None
    return LEVEL_TYPES[min(level // 10, len(LEVEL_TYPES) - 1)]


def expires_on(day: str) -> str:
    """One year after the result; Feb 29 results expire on Feb 28."""
    d = date.fromisoformat(day)
    try:
        return d.replace(year=d.year + 1).isoformat()
    except ValueError:
        return date(d.year + 1, 2, 28).isoformat()


def parse_overview(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    box = soup.select_one(".fitness-level-box")
    if box is None:
        raise ValueError("No .fitness-level-box on the Fitness Level page")
    change, period = _change(box.select_one(".fitness-level__change"))
    updated = _UPDATED_RE.search(_text(soup.select_one(".fitness-levels__report-date")))

    categories: dict[str, dict[str, Any]] = {}
    for block in soup.select(".fl-category-level"):
        link = block.select_one("a.fl-category-level__title--name")
        if link is None or not (m := _CATEGORY_HREF_RE.search(link["href"])):
            continue
        cat_change, cat_period = _change(block.select_one(".fitness-level__change"))
        categories[m.group(1)] = {
            "name": _text(link),
            "level": _int(_text(block.select_one(".fl-category-level__value"))),
            "confidence": _confidence(block.select_one(".fl-category-level__title")),
            "change": cat_change,
            "change_period": cat_period,
        }

    return {
        "level": _int(_text(box.select_one(".fitness-level-box__value"))),
        "confidence": _confidence(box.select_one(".fitness-level-box__title")),
        "change": change,
        "change_period": period,
        "last_updated": _date(updated.group(1)) if updated else None,
        "categories": categories,
    }


def _parse_card(card: Tag) -> dict[str, Any] | None:
    name = _text(card.select_one(".fl-category-level__title"))
    value_el = card.select_one(".fl-category-level__value")
    link = card.select_one("a.fl-category-level__result--value")
    date_el = card.select_one(".fl-category-level__result--date")
    if not name or value_el is None or link is None or date_el is None:
        return None

    # "Expired", "Added", ...: remove them all, so only the number is left.
    badges: set[str] = set()
    for badge in value_el.find_all(
        class_=lambda c: c is not None and c.startswith(_BADGE_PREFIX)
    ):
        badges.update(
            c.removeprefix(_BADGE_PREFIX) for c in badge["class"] if c.startswith(_BADGE_PREFIX)
        )
        badge.extract()
    expired = "removed" in badges or (
        "fl-category-level__result--date--expired" in date_el.get("class", [])
    )

    change_el = link.find("span", class_=("improved", "worsened"))
    change = _text(change_el) or None
    improved = ("improved" in change_el["class"]) if change_el is not None else None
    if change_el is not None:
        change_el.extract()

    if (strong := link.find("strong")) is not None:
        # Lift / speed / endurance: the score, then the workout it came from.
        score = _text(strong)
        strong.extract()
        source = _text(link) or name
    else:
        # Metcon: the card title is the workout.
        score, source = _text(link), name
    score, rx = _split_result(score)

    day = _date(_text(date_el))
    session = _SESSION_HREF_RE.search(link.get("href", ""))
    return {
        "name": name,
        "level": _int(_text(value_el)),
        "date": day,
        "expires": expires_on(day) if day else None,
        "expired": expired,
        "added": "added" in badges,  # BTWB's "Added": newly counting
        "score": score,
        "rx": rx,
        "source": source,
        "session_id": session.group(1) if session else None,
        "change": change,
        "improved": improved,
    }


def is_pending(card: dict[str, Any]) -> bool:
    """A result that counts (not expired) but has no level yet."""
    return card.get("level") is None and not card.get("expired")


def parse_category(html: str) -> list[dict[str, Any]]:
    """The result cards that feed a category's level."""
    soup = BeautifulSoup(html, "html.parser")
    return [
        result
        for card in soup.select(".fitness-levels__category-levels .fl-category-level")
        if (result := _parse_card(card)) is not None
    ]
