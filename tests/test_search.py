from datetime import date

from custom_components.btwb import display, search


def _r(sid, day, workout, notes="", description="", rx=True, result="5:00"):
    return {"id": sid, "date": day, "workout": workout, "notes": notes,
            "description": description, "rx": rx, "result": result}


RESULTS = [
    _r("10", "2024-03-01", "Fran", notes="Felt strong"),
    _r("11", "2024-03-01", "Back Squat : 5-5-5", result="1125 lbs | 225 lbs, 225 lbs"),
    _r("12", "2025-06-10", "Crème Brûlée WOD", description="21-15-9 thrusters", rx=False),
    _r("13", "2023-01-05", "Grace", notes="Strong finish\nback felt fine"),
]
TEXTS = {r["id"]: search.search_text(r) for r in RESULTS}


def ids(hits):
    return [r["id"] for r in hits]


def test_all_words_any_field_any_order():
    assert ids(search.search(RESULTS, TEXTS, "squat back")) == ["11"]  # both words, in the name
    assert ids(search.search(RESULTS, TEXTS, "back")) == ["11", "13"]  # name, notes
    assert ids(search.search(RESULTS, TEXTS, "STRONG")) == ["10", "13"]
    assert ids(search.search(RESULTS, TEXTS, "thrusters")) == ["12"]  # description


def test_accents_ignored():
    assert ids(search.search(RESULTS, TEXTS, "creme brulee")) == ["12"]
    assert ids(search.search(RESULTS, TEXTS, "Crème")) == ["12"]


def test_empty_query_is_everything_newest_first():
    # Same day: the later-logged session (higher ID) first.
    assert ids(search.search(RESULTS, TEXTS)) == ["12", "11", "10", "13"]


def test_filters():
    assert ids(search.search(RESULTS, TEXTS, start="2024-01-01", end="2024-12-31")) == ["11", "10"]
    assert ids(search.search(RESULTS, TEXTS, start="2025-06-10")) == ["12"]  # inclusive
    assert ids(search.search(RESULTS, TEXTS, rx=False)) == ["12"]
    assert ids(search.search(RESULTS, TEXTS, "fran", rx=False)) == []


def test_result_item_and_same_day():
    idx = display.index_by_date(RESULTS + [_r("20", "2026-03-01", "Today's"), _r("21", "2025-03-01", "Later")])
    got = display.same_day_all_years(idx, 3, 1, date(2026, 3, 1))
    # Today's own result is left out; this year's earlier days would be in.
    assert [(w["year"], w["years_ago"], w["id"]) for w in got] == [
        (2025, 1, "21"), (2024, 2, "11"), (2024, 2, "10"),
    ]
    item = got[1]
    assert item["result"] == "225 lbs, 225 lbs"  # display_result
    assert item["url"].endswith("/workout_sessions/11")
    assert display.same_day_all_years(idx, 12, 25, date(2026, 3, 1)) == []
