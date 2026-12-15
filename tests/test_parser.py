from pathlib import Path

from custom_components.btwb import parser

FIXTURE = (Path(__file__).parent / "fixtures" / "history_page.html").read_text()


def _by_id():
    return {r["id"]: r for r in parser.parse_history_page(FIXTURE).results}


def test_lift_result_with_name_containing_colon():
    r = _by_id()["1001"]
    assert r == {
        "id": "1001",
        "date": "2026-12-09",
        "workout": "Back Squat : 3-3-3-3-3",
        "workout_id": "93",
        "result": "3225 lbs | 215 lbs, 215 lbs, and 215 lbs",
        "rx": True,
        "description": "Sets\n3 Back Squats | 215 lbs\n3 Back Squats | 215 lbs",
        "notes": "",
        "change": "-577.974 lbs",
        "improved": False,
    }


def test_improvement_multiline_notes_and_br_description():
    r = _by_id()["1002"]
    assert r["date"] == "2024-02-29"
    assert r["result"] == "23 mins 30.5 secs"
    assert r["change"] == "1 min 32.5 secs" and r["improved"] is True
    assert r["notes"] == "10 - 25\n20 - 52"
    assert r["description"] == "Intervals\nRun, 5 km | 23:30.5"


def test_scaled_result_without_description():
    r = _by_id()["1003"]
    assert r["rx"] is False
    assert r["result"] == "6 mins 35 secs"
    assert r["notes"] == "Did it with just the bar."
    assert r["description"] == ""
    assert r["change"] is None and r["improved"] is None


def test_completed_without_notes_element():
    r = _by_id()["1004"]
    assert r["result"] == "Completed" and r["rx"] is True
    assert r["notes"] == ""


def test_unreadable_date_is_skipped():
    assert "1005" not in _by_id()


def test_next_page():
    assert parser.parse_history_page(FIXTURE).next_page == 3


def test_last_and_empty_pages():
    last = FIXTURE.replace("Load next 15 workout posts", "")
    assert parser.parse_history_page(last).next_page is None
    empty = parser.parse_history_page("<html><body><ul></ul></body></html>")
    assert empty.results == [] and empty.next_page is None


def test_split_result_without_rx_flag():
    assert parser._split_result("5 rounds | 200 reps") == ("5 rounds | 200 reps", None)


def test_unreadable_results_are_counted():
    # 1005 has an unreadable date; deletions are skipped when this is non-zero.
    assert parser.parse_history_page(FIXTURE).skipped == 1


def _stored(**dates):
    return {i: {"date": d} for i, d in dates.items()}


def test_deleted_ids_partial_scan_only_covers_dates_after_the_oldest_seen():
    stored = _stored(a="2026-12-10", b="2026-12-01", c="2026-11-20", d="2026-11-20", e="2026-10-01")
    # Scan saw a and c; it stopped at 2026-11-20, which may continue on the next page.
    gone = parser.deleted_ids(stored, stored, {"a", "c"}, "2026-11-20", reached_end=False)
    assert gone == {"b"}


def test_deleted_ids_full_scan_covers_everything():
    stored = _stored(a="2026-12-10", b="2015-01-01")
    assert parser.deleted_ids(stored, stored, {"a"}, "2026-12-10", reached_end=True) == {"b"}


def test_deleted_ids_keeps_results_added_during_the_scan():
    stored = _stored(a="2026-12-10", new="2026-12-14")
    assert parser.deleted_ids(stored, {"a"}, {"a"}, "2026-12-10", reached_end=True) == set()


def test_deleted_ids_with_nothing_seen():
    stored = _stored(a="2026-12-10")
    assert parser.deleted_ids(stored, stored, set(), None, reached_end=False) == set()
