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
run the `homeassistant.update_entity` action on `calendar.btwb_workouts`.

Once a week that daily check re-reads the last ~2 months instead, to pick up
results you edited or deleted on BTWB. Edited or deleted something older, or
logged a result for a date more than ~2 weeks back? Run the **BTWB: Full
resync** action (`btwb.full_resync`): it re-reads everything in the background
and shows a notification when it's done.

To protect your history, a re-scan never deletes much at once: if more than 2%
of your results seem to have vanished from BTWB, it keeps them and logs a warning.

**Diagnostics:** Settings → Devices & services → Beyond the Whiteboard → ⋮ →
Download diagnostics gives sync state and counts, without your email, password
or workout details.

## Entities

| Entity | What it shows |
| --- | --- |
| `calendar.btwb_workouts` | Every result as an all-day event: score, Rx'd or scaled, the workout and your notes. |
| `sensor.btwb_on_this_day` | How many results you logged on today's date in past years. The `workouts` attribute lists them, newest first. |
| `sensor.btwb_fitness_level` | Your overall Fitness Level, with confidence and recent change. |
| `sensor.btwb_<category>_level` | One per category (Power Lifts, Olympic Lifts, Speed, Endurance and the four metcon types). `next_expiry` is when the next result stops counting. |
| `sensor.btwb_<result>` | One per result that feeds a category, e.g. `sensor.btwb_back_squat`: state is its level; attributes have the score, date, source workout and `expires`. |

Fitness Level is refreshed every 12 hours. Results count toward it for one year;
after that BTWB marks them expired and the sensor's state becomes unknown. When
a new result replaces one in a category, a sensor for it is added automatically
and the old one becomes unavailable (delete it under Settings → Entities if you
like).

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
