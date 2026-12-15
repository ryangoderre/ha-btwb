import pytest

from custom_components.btwb import records
from custom_components.btwb.records import Records, parse_score, set_reps


@pytest.mark.parametrize(
    ("result", "kind", "value", "display"),
    [
        ("315 lbs", "load", 315, "315 lbs"),
        ("315 lbs | 315 lbs", "load", 315, "315 lbs"),
        ("5625 lbs | 225 lbs, 245 lbs, 235 lbs", "load", 245, "245 lbs"),  # not the volume
        ("Completed | 195 lbs, 200 lbs", "load", 200, "200 lbs"),
        ("*1875 lbs | 105 lbs, 145 lbs", "load", 145, "145 lbs"),
        ("100 kg", "load", 220.462, "100 kg"),
        ("3 mins 30 secs", "time", 210, "3 mins 30 secs"),
        ("1 min 32.5 secs", "time", 92.5, "1 min 32.5 secs"),
        ("1 hr 2 mins", "time", 3720, "1 hr 2 mins"),
        ("45 secs", "time", 45, "45 secs"),
        ("169 reps", "reps", 169, "169 reps"),
        ("8 rounds + 30 Rows | 760 reps", "rounds", 800030, "8 rounds + 30 Rows"),
        ("5 rounds | 200 reps", "rounds", 500000, "5 rounds"),
        ("5095 m", "distance", 5095, "5095 m"),
        ("2 km", "distance", 2000, "2 km"),
        ("120 cal", "calories", 120, "120 cal"),
    ],
)
def test_parse_score(result, kind, value, display):
    s = parse_score(result)
    assert (s.kind, display) == (kind, s.display)
    assert s.value == pytest.approx(value)


@pytest.mark.parametrize("result", ["", "Completed", "Completed | ", "something odd"])
def test_parse_score_unrankable(result):
    assert parse_score(result) is None


def test_set_reps():
    assert set_reps("Front Squat : 1 Rep Max", 1) == [1]
    assert set_reps("Back Squat : 3RM", 2) == [3, 3]
    assert set_reps("Front Squat : 1x3", 1) == [3]
    assert set_reps("Bench Press : 3x5", 3) == [5, 5, 5]
    assert set_reps("Deadlift : 5-3-1", 3) == [5, 3, 1]
    assert set_reps("Deadlift : 5-5-5", 2) == [5, 5]  # list cut short: same reps
    assert set_reps("Deadlift : 5-3-1", 2) == [None, None]  # can't tell
    assert set_reps("Front Squat : 3x10 at 225/155 lbs", 3) == [10, 10, 10]
    assert set_reps("Front Squat", 1) == [None]
    assert set_reps("Front Squat 2-2", 2) == [2, 2]
    assert set_reps("Deadlift 8 Reps", 1) == [8]


def test_split_lift():
    assert records.split_lift("Front Squat : 1x3") == ("Front Squat", "1x3")
    assert records.split_lift("Front Squat 2-2-2") == ("Front Squat", "2-2-2")
    assert records.split_lift("Front Squat 8 Reps") == ("Front Squat", "8 Reps")
    assert records.split_lift("Back Squat 1RM") == ("Back Squat", "1RM")
    assert records.split_lift("Tempo Front Squat 4-4-4") == ("Tempo Front Squat", "4-4-4")
    assert records.split_lift("Front Squat + Jerk 1") == ("Front Squat + Jerk 1", "")
    assert records.split_lift("Murph") == ("Murph", "")
    assert records.split_lift("21-15-9") == ("21-15-9", "")  # no movement word before it


def _r(sid, day, workout, result, rx=None):
    return {"id": sid, "date": day, "workout": workout, "result": result, "rx": rx,
            "description": "", "notes": ""}


RESULTS = [
    _r("1", "2020-01-01", "Front Squat : 5-5-5", "3375 lbs | 215 lbs, 225 lbs, 235 lbs"),
    _r("2", "2021-01-01", "Front Squat : 1 Rep Max", "295 lbs | 295 lbs"),
    _r("3", "2025-10-10", "Front Squat : 1 Rep Max", "315 lbs | 315 lbs"),
    _r("4", "2026-01-01", "Front Squat : 1x3", "275 lbs | 275 lbs"),
    _r("6", "2026-03-01", "Front Squat : 1x1", "315 lbs"),  # ties the best
    _r("7", "2019-01-01", "Front Squat 2-2", "1000 lbs | 245 lbs, 255 lbs"),
    _r("5", "2026-02-01", "Front Squat : 1x1", "Completed"),
    _r("10", "2019-05-01", "Row 1000 m TT", "3 mins 40 secs", rx=True),
    _r("11", "2020-05-01", "Row 1000 m TT", "3 mins 31 secs", rx=True),
    _r("12", "2021-05-01", "Row 1000 m TT", "3 mins 35 secs", rx=True),
    _r("13", "2022-05-01", "Row 1000 m TT", "3 mins 20 secs", rx=False),
    _r("20", "2022-06-01", "Murph", "45 mins", rx=True),
    _r("30", "2023-01-01", "Run : 8x 400 m", "20 mins", rx=True),  # " : " but not a lift
    _r("31", "2023-02-01", "Run : 4x 800 m", "18 mins", rx=True),
]


def test_grouping():
    rec = Records(RESULTS)
    assert rec.key_by_id["2"] == rec.key_by_id["4"] == "lift:Front Squat"
    assert rec.key_by_id["5"] == "lift:Front Squat"  # "Completed" still in the group
    assert rec.key_by_id["7"] == "lift:Front Squat"  # no " : ", scheme at the end
    assert rec.key_by_id["10"] == "workout:Row 1000 m TT"
    assert rec.key_by_id["30"] == "workout:Run : 8x 400 m"  # not grouped as "Run"
    assert rec.key_for_name("Front Squat") == "lift:Front Squat"
    assert rec.key_for_name("Row 1000 m TT") == "workout:Row 1000 m TT"
    assert rec.key_for_name("Nothing") is None


def test_lift_detail():
    d = Records(RESULTS).detail("lift:Front Squat")
    assert (d["best"]["score"], d["best"]["date"]) == ("315 lbs", "2025-10-10")
    assert d["best"]["ties"] == ["2026-03-01"]  # matched later, not a new best
    assert d["attempts"][0]["id"] == "6"  # newest first
    assert [a["id"] for a in d["attempts"] if a["pr"]] == ["3", "2", "7"]  # 235 < 255: no PR
    assert [(b["reps"], b["score"], b["date"]) for b in d["rep_bests"]] == [
        (1, "315 lbs", "2025-10-10"), (2, "255 lbs", "2019-01-01"),
        (3, "275 lbs", "2026-01-01"), (5, "235 lbs", "2020-01-01"),
    ]
    assert len(d["series"]) == 6  # the "Completed" one isn't charted
    assert d["best_scaled"] is None


def test_workout_detail_lower_time_wins_scaled_separate():
    d = Records(RESULTS).detail("workout:Row 1000 m TT")
    assert d["better"] == "lower"
    assert d["best"]["score"] == "3 mins 31 secs"  # the scaled 3:20 doesn't count
    assert d["best_scaled"]["score"] == "3 mins 20 secs"
    assert [a["id"] for a in d["attempts"] if a["pr"]] == ["11", "10"]


def test_summaries_list_lifts_and_repeated_workouts():
    keys = [s["key"] for s in Records(RESULTS).summaries()]
    assert keys == ["lift:Front Squat", "workout:Row 1000 m TT"]  # Murph & runs: once each
    assert Records(RESULTS).detail("workout:Murph")["best"]["score"] == "45 mins"
    assert Records(RESULTS).detail("nope") is None
