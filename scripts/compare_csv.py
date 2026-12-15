"""Compare the integration's stored history with a BTWB CSV export.

    python3 scripts/compare_csv.py <export.csv> <config>/.storage/btwb.<entry_id>

The CSV has no session IDs, so results are matched per date. Prints totals,
then every date where the two disagree. Output contains your workout data:
don't paste it anywhere public. Stdlib only; nothing is written.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
import sys

DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%B %d, %Y", "%d/%m/%Y")


def _date(text: str) -> str:
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    # e.g. "2026-12-09 00:00:00 -0800"
    return datetime.fromisoformat(text.split(" ")[0]).date().isoformat()


def _norm(name: str) -> str:
    """Workout names on the list page are cut off with '...'; compare a prefix."""
    return " ".join(name.split()).rstrip(".").strip()[:40].lower()


def main(csv_path: str, store_path: str) -> int:
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    store = json.load(open(store_path, encoding="utf-8"))["data"]["results"]

    exact_dupes = sum(n - 1 for n in Counter(tuple(r.values()) for r in rows).values() if n > 1)
    csv_by_day: dict[str, list[tuple[str, bool]]] = defaultdict(list)
    for r in rows:
        csv_by_day[_date(r["Date"])].append(
            (_norm(r["Workout"]), r["Performed"].strip().lower() == "prescribed")
        )
    ha_by_day: dict[str, list[tuple[str, bool]]] = defaultdict(list)
    for r in store.values():
        ha_by_day[r["date"]].append((_norm(r["workout"]), r["rx"] is not False))

    print(f"CSV rows: {len(rows)} ({exact_dupes} exact duplicate rows)")
    print(f"Stored results: {len(store)}")
    csv_rx = sum(rx for day in csv_by_day.values() for _, rx in day)
    ha_rx = sum(rx for day in ha_by_day.values() for _, rx in day)
    print(f"Rx'd: CSV {csv_rx}, stored {ha_rx}")

    mismatched = 0
    for day in sorted(set(csv_by_day) | set(ha_by_day)):
        c, h = Counter(csv_by_day.get(day, [])), Counter(ha_by_day.get(day, []))
        if c == h:
            continue
        mismatched += 1
        print(f"\n{day}: CSV {sum(c.values())}, stored {sum(h.values())}")
        for (name, rx), n in (c - h).items():
            print(f"  only in CSV    x{n}  {'Rx ' if rx else 'scaled'}  {name}")
        for (name, rx), n in (h - c).items():
            print(f"  only in store  x{n}  {'Rx ' if rx else 'scaled'}  {name}")
    print(f"\nDates that differ: {mismatched} of {len(set(csv_by_day) | set(ha_by_day))}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
