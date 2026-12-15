import importlib.util
import sys
from pathlib import Path

# Load parser.py directly by path so the test doesn't import the package's
# __init__.py (which needs Home Assistant installed).
_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "btwb_parser", _ROOT / "custom_components" / "btwb" / "parser.py"
)
parser = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = parser  # dataclasses look the module up here
_spec.loader.exec_module(parser)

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
