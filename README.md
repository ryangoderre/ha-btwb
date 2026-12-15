# ha-btwb

Beyond the Whiteboard (btwb.com) integration for Home Assistant. It signs in to
the BTWB website with your account and keeps a local copy of your workout history.

## Setup

Copy `custom_components/btwb` to your Home Assistant `config/custom_components/`,
restart, then **Settings → Devices & services → Add integration → Beyond the
Whiteboard** and sign in with your BTWB email and password.

The first time, it downloads your whole history in the background (about 8
minutes for ~2,800 results; it resumes if Home Assistant restarts). After that
it checks for new results at startup and every day at 21:00. To check right now,
run the `homeassistant.update_entity` action on any BTWB entity.

## Entities

| Entity | What it shows |
| --- | --- |
| `calendar.btwb_workouts` | Every result as an all-day event: score, Rx'd or scaled, the workout and your notes. |
| `sensor.btwb_on_this_day` | How many results you logged on today's date in past years. The `workouts` attribute lists them, newest first. |

Results logged on Feb 29 show on Feb 28 in non-leap years.

## Dashboard card

[`examples/on_this_day_card.yaml`](examples/on_this_day_card.yaml) is a Markdown
card for "on this day". Add a card, choose **Manual**, and paste it in.

## Development

Tests cover the page parser and display logic and need no Home Assistant:

```sh
pip install pytest beautifulsoup4
pytest -q
```

`scripts/compare_csv.py` checks the stored history against a BTWB CSV export.
