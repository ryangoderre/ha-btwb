from datetime import date

from custom_components.btwb import display


def _r(id_, day, workout="Fran", result="3 mins", rx=True, notes="", description=""):
    return {"id": id_, "date": day, "workout": workout, "result": result, "rx": rx,
            "notes": notes, "description": description}


def test_display_result():
    assert display.display_result("") == "Completed"
    assert display.display_result("Completed") == "Completed"
    assert display.display_result("225 lbs | 225 lbs") == "225 lbs"
    assert display.display_result("5,625 lbs | 105 lbs, 125 lbs, and 145 lbs") == "105 lbs, 125 lbs, and 145 lbs"
    assert display.display_result("100 kg | 50 kg and 50 kg") == "50 kg and 50 kg"
    # Not a weight total: keep both parts.
    assert display.display_result("5 rounds | 200 reps") == "5 rounds | 200 reps"
    assert display.display_result("8 rounds + 30 Rows | 760 reps") == "8 rounds + 30 Rows | 760 reps"


def test_index_orders_each_day_by_session_id():
    idx = display.index_by_date([_r("20", "2024-01-02"), _r("3", "2024-01-02"), _r("7", "2023-05-05")])
    assert [r["id"] for r in idx["2024-01-02"]] == ["3", "20"]
    assert set(idx) == {"2024-01-02", "2023-05-05"}


def test_event_description():
    text = display.event_description(
        _r("9", "2024-01-02", result="225 lbs | 225 lbs", rx=False, notes="felt good",
           description="Sets\n1 Clean")
    )
    assert text == ("225 lbs · Scaled\n\nSets\n1 Clean\n\nNotes: felt good\n\n"
                    "https://btwb.com/workout_sessions/9")


def test_on_this_day_newest_first_and_excludes_this_year():
    idx = display.index_by_date([
        _r("1", "2016-12-14", workout="Old"),
        _r("2", "2024-12-14", workout="Newer"),
        _r("3", "2026-12-14", workout="Today"),  # this year: not "past"
        _r("4", "2024-12-15", workout="Other day"),
    ])
    got = display.on_this_day(idx, date(2026, 12, 14))
    assert [(w["year"], w["years_ago"], w["workout"]) for w in got] == [
        (2024, 2, "Newer"), (2016, 10, "Old")
    ]
    assert got[0]["url"] == "https://btwb.com/workout_sessions/2"


def test_feb_29_shows_on_feb_28_in_non_leap_years():
    idx = display.index_by_date([
        _r("1", "2024-02-29", workout="Leap"),
        _r("2", "2024-02-28", workout="Day before"),
        _r("3", "2025-02-28", workout="Last year"),
    ])
    # 2026 is not a leap year: Feb 28 also shows 2024's Feb 29.
    got = display.on_this_day(idx, date(2026, 2, 28))
    assert [w["workout"] for w in got] == ["Last year", "Day before", "Leap"]
    assert display.on_this_day(idx, date(2026, 3, 1)) == []
    # 2028 is a leap year: Feb 29 shows its own day, Feb 28 doesn't.
    assert [w["workout"] for w in display.on_this_day(idx, date(2028, 2, 29))] == ["Leap"]
    assert [w["workout"] for w in display.on_this_day(idx, date(2028, 2, 28))] == [
        "Last year", "Day before"
    ]


def test_on_this_day_empty():
    assert display.on_this_day({}, date(2026, 12, 25)) == []


def test_backfill_message():
    results = [_r("1", "2015-03-02"), _r("2", "2026-12-14")]
    results += [_r(str(i), "2020-01-01") for i in range(3, 1201)]
    msg = display.backfill_message(results)
    assert msg.startswith("Your BTWB history is downloaded: 1,200 results from 2015 to 2026.")
    assert "[BTWB](/btwb)" in msg
    assert "1 result from 2026." in display.backfill_message([_r("1", "2026-12-14")])
    assert "no results yet" in display.backfill_message([])
