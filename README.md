# ha-btwb

<img src="custom_components/btwb/brand/icon.png" alt="" width="96" align="right">

Beyond the Whiteboard (btwb.com) integration for Home Assistant. It signs in to
the BTWB website with your account and keeps a local copy of your workout history.

> **Unofficial.** This is a personal project. It is not affiliated with,
> endorsed by or supported by Beyond the Whiteboard (BTWB, LLC). It only
> *reads* your own data from btwb.com, as you would in a browser. See the
> [Disclaimer](#disclaimer).

## Requirements

Home Assistant 2026.11 or newer, and a BTWB account.

## Installation

### HACS (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ryangoderre&repository=ha-btwb&category=integration)

Or by hand:

1. In HACS, open the **⋮** menu → **Custom repositories**.
2. Add `https://github.com/ryangoderre/ha-btwb` with the type **Integration**.
3. Find **Beyond the Whiteboard** in HACS, download it, and restart Home Assistant.

### Manual

Copy `custom_components/btwb` into your Home Assistant `config/custom_components/`
folder (leave out any `__pycache__` folder) and restart Home Assistant.

The type icons are optional and installed separately, see
[Level type icons](#level-type-icons).

## Setup

[![Open your Home Assistant instance and start setting up Beyond the Whiteboard.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=btwb)

Or go to **Settings → Devices & services → Add integration → Beyond the
Whiteboard**, and sign in with your BTWB email and password.

The first time, it downloads your whole history in the background (about 8
minutes for ~2,800 results; it resumes if Home Assistant restarts), and shows a
notification when it's done. Your Fitness Level shows up within a minute, before
the history is complete. After that it checks for new results at startup and every day at 21:00. To check right now,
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
| `sensor.btwb_fitness_type`, `sensor.btwb_<category>_type` | The animal for the level: Rabbit (0–9, this integration's own; BTWB leaves it blank), Fox (10–19), Wolf, Cheetah, Tiger, Lion, Grizzly, Griffin, Phoenix, Dragon (90–99). Also the `type` attribute of each level sensor. |
| `sensor.btwb_<result>` | One per result that feeds a category, e.g. `sensor.btwb_back_squat`: state is its level; attributes have the score, date, source workout and `expires`. A result BTWB hasn't given a level yet is *pending*: unknown state, an hourglass icon and `pending: true` ("Pending" in the panel); the daily sync checks it again. |

Fitness Level is refreshed every 12 hours. Results count toward it for one year;
after that BTWB marks them expired and the sensor's state becomes unknown. When
a new result replaces one in a category, a sensor for it is added automatically
and the old one becomes unavailable (delete it under Settings → Entities if you
like).

The type isn't sent by BTWB: it's worked out from the level using the bands
drawn behind BTWB's Fitness Level chart, so it would need an update if BTWB
changes them.

Results logged on Feb 29 show on Feb 28 in non-leap years.

## BTWB panel

The integration adds **BTWB** to the sidebar, for every user, with four tabs:

- **Fitness Level**: your overall level and each category as gauges with
  their type, and every result behind them with its level, score, date and
  when it expires (soonest first, so you know what to re-test). Tap a
  category to show only its results. A key shows every type icon with its
  range (Rabbit 0–9 … Dragon 90–99), with your current type outlined.
- **On this day**: what you logged on a date in every year. Defaults to
  today; use ‹ › or the date picker for any other day.
- **Search**: searches workout names, descriptions and your notes. Every word
  must appear, in any order; case and accents don't matter. Filter by date
  range and Rx'd or scaled. Results are newest first.
- **Records**: every lift and workout you've done at least twice, with your
  best, its date and how often you've done it. Filter by name, e.g.
  "front squat".

Each list shows 15 items at first; **Show N more** adds 15 at a time and
**Show less** goes back to 15. Changing a search, filter or date starts the
list over.

Click any workout name in the panel to open its page: personal best (and
best scaled), the latest result, best by rep count for lifts (heaviest single,
double, triple, …), a chart of every result with your PRs, and all results.
The small ↗ next to a name opens it on BTWB.

How bests are worked out:
- Lifts are grouped by movement: "Front Squat : 1x3", "Front Squat : 5-5-5"
  and "Front Squat 2-2" are all Front Squat. The score is the heaviest set
  (kg results are compared in lbs, shown as logged).
- Other workouts are grouped by exact name. Lower is better for times; more is
  better for reps, rounds, distance and calories.
- The best counts Rx'd results (and lifts, which have no Rx flag); the best
  scaled result is shown separately. Equal scores later are shown as
  "Matched"; the first one is the PR.
- "Completed" results without a score can't be ranked. Bests are worked out
  in Home Assistant and can occasionally differ from BTWB's own PR markers.

The panel reads the history stored in Home Assistant; it never contacts
BTWB. With several accounts, pick one at the top right.

## Dashboard cards

Two ready-made cards are in [`examples/`](examples/). To add one, edit a
dashboard, add a card, choose **Manual**, and paste the file's contents in.

- [`on_this_day_card.yaml`](examples/on_this_day_card.yaml): the results you
  logged on today's date in past years, grouped by year, with scores and notes.
  The newest 4 are shown; the rest are behind **Show N more** (change `limit`).
- [`fitness_level_card.yaml`](examples/fitness_level_card.yaml): the
  Fitness Level card below with your level and type icon side by side,
  progress to the next type, categories
  ranked strongest first, a warning when a result stops counting within 30
  days, and a graph of the overall level over time.

### Fitness Level card

The integration comes with a dashboard card, `custom:btwb-level-card`: a gauge
through the level bands (red to violet), with the level and its type icon side
by side underneath, then the type and how far to the next one. It's loaded
automatically; find it as **BTWB Fitness Level** when adding a card, or:

```yaml
type: custom:btwb-level-card
entity: sensor.btwb_fitness_level   # or any sensor.btwb_*_level
name: Fitness Level                 # optional; false hides it
icon: false                         # optional; hides the type icon
colors: ["#e8161b", "#f4511e", "#ff9800", "#ffd600", "#a8d61a",
         "#22c55e", "#14c9b5", "#0ea5e9", "#2f4fe0", "#7c3aed"]  # optional, 0-9 … 90+
```

Tapping it opens the sensor's details. After updating the integration, reload
the browser to get the new card.

### Level type icons

The Fitness Level card and the `*_type` sensors can show BTWB's icon for each
type, as Home Assistant icons `btwb:rabbit`, `btwb:fox` … `btwb:dragon`. Like all icons they
are drawn in the theme's text colour: white on dark themes, black on light.
They're BTWB's artwork, so they aren't in this repo. Make them from a picture
of BTWB's 3×3 type chart (orange icons on white, Fox to Dragon in reading
order):

```sh
python3 scripts/make_level_icons.py levels.jpg /config/www/btwb
```

This writes `btwb-icons.js` (the icon set) plus plain `-white` and `-black`
SVGs of each icon. Home Assistant only needs `btwb-icons.js`; keep the SVGs
somewhere safe instead, as `--from-svg <folder>` rebuilds the icon set from
the `-black` ones without tracing the picture again. The rabbit for levels 0–9 is drawn for this project and
included by the script. Restart Home Assistant: the integration loads the icon set
when `/config/www/btwb/btwb-icons.js` exists, then reload the browser.
The script needs Pillow and the `potrace` program, both easy to get in the
Home Assistant Docker image (`apk add potrace`). Without the icon set the card
still works, just without the icons, and the type sensors use a paw icon.

## Development

Tests cover the page parsers, display logic, search and records, and need no Home Assistant:

```sh
pip install pytest beautifulsoup4
pytest -q
```

`scripts/compare_csv.py` checks the stored history against a BTWB CSV export.

## Disclaimer

**Not affiliated with BTWB.** This integration is an independent, unofficial
project. It is not affiliated with, endorsed, sponsored or supported by BTWB,
LLC. BEYOND THE WHITEBOARD® and BTWB® are registered trademarks of BTWB, LLC.
The names are used here only to say which service the integration works with.
The integration's icon is this project's own drawing, not BTWB's logo. For help
with this integration, open an issue here; please don't contact BTWB support
about it.

**Read-only, your own data.** You sign in with your own BTWB account, the same
way you would in a browser. The integration then reads two kinds of pages that
you can already see when signed in: your workout history and your Fitness
Level. It never posts, edits or deletes anything on BTWB, and it never looks
at other members' data. The only thing it sends to BTWB is your sign-in.
BTWB has no public API, so the integration reads those web pages instead.

**Gentle on BTWB's servers.**
- It loads at most one page per second.
- It identifies itself in every request, with a link back to this project
  (User-Agent `ha-btwb/<version> (Home Assistant custom integration;
  +https://github.com/ryangoderre/ha-btwb)`), so BTWB can see what it is and
  how to reach its author.
- After a one-time download of your history (about 190 pages, roughly 8
  minutes), it loads about 20 pages a day: the first page of your history
  once a day, a few more once a week, and the Fitness Level pages twice a day.
- Everything it reads is saved in Home Assistant, so the panel, cards and
  search never contact BTWB.

**Your data stays with you.** Your email, password and workout data are
stored only in your own Home Assistant. They are sent nowhere except to
btwb.com when signing in and loading pages. There are no analytics and no
other servers.

**Personal, non-commercial use.** It's meant for your own BTWB account in your
own Home Assistant. You're responsible for using it in line with
[BTWB's terms](https://www.btwb.com/terms). If BTWB would like this project
changed or taken down, please open an issue and it will be done promptly.

**Level type icons.** BTWB's artwork is not included in this repository. The
[icon script](#level-type-icons) only converts a picture you supply, for use
in your own Home Assistant. Please don't share the icons it makes.

**No warranty.** Provided as-is under the [MIT License](LICENSE). It may stop
working, or show wrong data, if BTWB changes its website.
