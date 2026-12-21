from pathlib import Path

import pytest

from custom_components.btwb import fitness

_FIXTURES = Path(__file__).parent / "fixtures"
OVERVIEW = (_FIXTURES / "fitness_overview.html").read_text()
CATEGORY = (_FIXTURES / "fitness_category.html").read_text()


def test_overview():
    o = fitness.parse_overview(OVERVIEW)
    assert {k: v for k, v in o.items() if k != "categories"} == {
        "level": 58,
        "confidence": "High",
        "change": 0,
        "change_period": "16 days",
        "last_updated": "2026-12-14",
    }
    assert o["categories"]["powerlifts"] == {
        "name": "Power Lifts", "level": 63, "confidence": "High",
        "change": -3, "change_period": "16 days",
    }
    assert o["categories"]["body_weight_metcon"]["change"] == 4
    assert o["categories"]["body_weight_metcon"]["confidence"] == "Medium"
    heavy = o["categories"]["heavy_metcon"]
    assert heavy["level"] is None and heavy["confidence"] == "Low"
    assert heavy["change"] is None and heavy["change_period"] is None


def test_overview_layout_change_raises():
    with pytest.raises(ValueError):
        fitness.parse_overview("<html><body>Maintenance</body></html>")


def _cards():
    return {c["name"]: c for c in fitness.parse_category(CATEGORY)}


def test_lift_card():
    assert _cards()["Back Squat"] == {
        "name": "Back Squat",
        "level": 70,
        "date": "2026-08-03",
        "expires": "2027-08-03",
        "expired": False,
        "added": False,
        "score": "321 lbs",
        "rx": None,
        "source": "Back Squat : 5-5-5",
        "session_id": "2001",
        "change": None,
        "improved": None,
    }


def test_feb_29_result_expires_feb_28():
    c = _cards()["5K Row"]
    assert c["score"] == "19 mins 38 secs" and c["source"] == "Row 5 km TT"
    assert c["expires"] == "2025-02-28"


def test_metcon_card_uses_title_as_source():
    c = _cards()["Chelsea"]
    assert (c["score"], c["rx"], c["source"]) == ("28.0 rounds", True, "Chelsea")
    assert (c["change"], c["improved"]) == ("2.0 rounds", True)


def test_expired_card():
    c = _cards()['"Death By" - Pull-ups : 1 rep + 1 rep / 1 min']
    assert c["expired"] is True and c["level"] is None
    assert c["score"] == "9 + (8 Pull-ups)"
    assert c["improved"] is False
    assert not fitness.is_pending(c)  # no level because it expired


def test_added_badge_is_not_part_of_the_level():
    # BTWB's real markup for a new result: "77 <div ...--added>Added</div>".
    c = _cards()["Cindy"]
    assert (c["level"], c["added"], c["expired"]) == (77, True, False)
    assert (c["score"], c["rx"], c["change"]) == ("21 rounds", True, "-1 rounds")
    assert not fitness.is_pending(c)


def test_card_without_a_level_yet_is_pending():
    c = _cards()["Grace"]
    assert (c["level"], c["expired"], c["added"]) == (None, False, False)
    assert fitness.is_pending(c)
    assert c["score"] == "3 mins 2 secs" and c["date"] == "2026-12-20"


def test_only_result_cards_not_the_update_list():
    assert len(fitness.parse_category(CATEGORY)) == 6


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (None, None), (-1, None), (0, "Rabbit"), (9, "Rabbit"),
        (10, "Fox"), (19, "Fox"), (20, "Wolf"), (34, "Cheetah"), (40, "Tiger"),
        (59, "Lion"), (60, "Grizzly"), (76, "Griffin"), (80, "Phoenix"),
        (99, "Dragon"), (120, "Dragon"),
    ],
)
def test_level_type(level, expected):
    assert fitness.level_type(level) == expected
