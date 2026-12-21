# ha-btwb — Beyond the Whiteboard integration for Home Assistant

Custom Home Assistant integration (domain `btwb`) that pulls a user's BTWB (btwb.com) data into HA:

1. **Workout history** — every logged result, stored locally, shown as a calendar and an "on this day in past years" sensor/card.
2. **Fitness Level** — overall level, the 8 category levels, and the per-lift / per-workout results that feed them.

Out of scope for now: other BTWB stats (leaderboards, movement history, imbalances, lifestyle).

## Dev environment

- Repo: `~/Documents/GitHub/ha-btwb`, GitHub `ryangoderre/ha-btwb`, **public** (for HACS), pushed with GitHub Desktop. Anything committed is visible to everyone: test fixtures stay anonymized (member 42, made-up results).
- Integration code: `custom_components/btwb/`
- Test HA runs in Docker on the Mac (`:stable` image, keep it on production's HA version — 2026.12.2 as of Dec 15, 2026): the `ha-test` container, defined in `~/Documents/GitHub/ha-bills/docker-compose.yml` and shared with ha-bills (config dir `ha-bills/config`). `custom_components/btwb` is bind-mounted to `/config/custom_components/btwb`. Restart with `docker restart ha-test` to pick up changes. The two integrations share only this test container, nothing in code or production.
- Same setup pattern as the user's existing `ha-bills` integration (`~/Documents/GitHub/ha-bills`) — follow its conventions where sensible.
- Production: HA OS on a Raspberry Pi 4 (SSD), HA 2026.12.2 (Dec 2026), installed through **HACS** as a custom repository, like ha-bills-budget.
  - Release: bump `version` in `manifest.json` **and `VERSION` in `const.py`** (it goes into the User-Agent), commit, then publish a GitHub release whose tag matches (`0.1.0`, no `v`, like ha-bills). HACS offers the update in HA.
  - `hacs.json` (name, minimum HA 2026.11.0, the oldest version tested) and `.github/workflows/validate.yml` (HACS action, hassfest, pytest on Python 3.13; copied from ha-bills). hassfest passes locally: `docker run --rm --platform linux/amd64 -v "$PWD":/github/workspace ghcr.io/home-assistant/hassfest`.
  - Integration icon: `custom_components/btwb/brand/icon.png` (256) + `icon@2x.png` (512), HA's local brand folder like ha-bills. Our own drawing (a B with a barbell, indigo, not BTWB's orange or logo); source `scripts/brand_icon.svg`, rendered with `rsvg-convert`.
  - README has a **Disclaimer** (not affiliated; trademarks of BTWB, LLC; read-only, own data only; throttling and ~20 page loads/day; data stays local; personal use, follow BTWB's terms, takedown on request; level icons not shared; MIT, no warranty). Keep it true when behaviour changes. BTWB's terms (btwb.com/terms, updated Oct 27, 2023) don't mention scraping or bots and robots.txt disallows nothing; they restrict use to personal non-commercial, forbid reverse engineering/circumventing security, and use of their marks without permission.
  - Manual copy (fallback): only `custom_components/btwb/`, **without `__pycache__/`** (the test HA writes `.pyc` files into the bind-mounted repo folder). `tests/`, `scripts/` and `examples/` never go to HA.
  - For the type icons, `/config/www/btwb/btwb-icons.js` is the only file HA needs. The `<type>-white/-black.svg` next to it (test HA: `ha-bills/config/www/btwb/`) are the traced source for `make_level_icons.py --from-svg`: keep them on the Mac, don't deploy them. The user's original type-chart picture isn't kept here.
- Never commit credentials, the BTWB CSV export, or personal workout data. `.gitignore` excludes `*.csv`, `.env`, `secrets.yaml`.

## BTWB has no public/JSON API — scrape the website

The site is Rails + Turbo + Stimulus, server-rendered. JSON requests return 406. All data comes from HTML pages using a logged-in session cookie.

### Auth
- Log in via the web login form: GET the login page, read the Rails `authenticity_token` (CSRF), POST credentials, keep the session cookie (aiohttp `ClientSession` with cookie jar).
- After login, discover the member ID from the page (e.g. links like `/members/<id>`, `/analyze/members/<id>`). Do not hardcode it.
- Detect expired sessions (redirect to login) and re-login; raise `ConfigEntryAuthFailed` on bad credentials → reauth flow.

### Fitness Level (parsed in `fitness.py`, verified Dec 2026)
- Overview: `/analyze/members/<id>/fitness_level`
  - Overall: `.fitness-level-box` (`__value`, `.fitness-level__change`). Categories: one `.fl-category-level` each, slug from the `__title--name` link.
  - Change: direction is the span class `fitness-level__change--positive|negative|no-change`, the number is unsigned; period in `--timeframe` ("(16 days)").
  - Confidence is only an image: `confidence_level_small_<1|2|3>.png` = Low / Medium / High (matches the chart's `confidence` field).
  - "Levels last updated : <date>" in `.fitness-levels__report-date`.
  - History chart JSON in `data-series` of `.fitness-level-line-chart` (~7 points; not used — sensors build long-term stats themselves).
  - The level "type" (Grizzly etc.) is **not** in the HTML: it's the chart's Highcharts `plotBands` in `/assets/application.js` — 0–9 none, then Fox, Wolf, Cheetah, Tiger, Lion, Grizzly, Griffin, Phoenix, Dragon per 10 levels. 0–9 is our own **Rabbit** (icon drawn for this project, path in `scripts/make_level_icons.py`, so it can be committed). Derived in `fitness.level_type`; used for overall and categories. Icons for the card are cut from the user's picture of BTWB's type chart by `scripts/make_level_icons.py` (potrace → `btwb-icons.js` icon set `btwb:<type>` + `-white`/`-black` SVGs) into `/config/www/btwb/`; `__init__.async_setup` loads the icon set via `add_extra_js_url` when the file exists. Don't use `prefers-color-scheme` in `<img>` SVGs: HA sets `meta[name=color-scheme]` late, so icons came out mixed black/white — BTWB artwork, never commit them.
- Category pages: `/analyze/members/<id>/fitness_level/<slug>`
  - Slugs: `powerlifts`, `olympiclifts`, `speed`, `endurance`, `body_weight_metcon`, `heavy_metcon`, `light_metcon`, `long_metcon`
  - Result cards: `.fitness-levels__category-levels .fl-category-level` (the "Update your scores" list below is `.fl-workout`, ignored). Two layouts:
    - Lifts / speed / endurance: title = movement or distance; `<strong>321 lbs</strong><br/>Back Squat : 5-5-5` (score, then source workout).
    - Metcons: title = the workout; `169 reps | Rx'd<br/><span class="improved">1 reps</span>`.
  - Expired card: level `NA` + `.fl-category-level__value--removed` "Expired", date div gets `--expired`.
  - New result: the level is followed by a badge **inside the same div**, `77 <div class="fl-category-level__value--added">Added</div>` (seen Dec 2026 on Fight Gone Bad; reading the whole text gave "77 Added" → no level). `_parse_card` strips every `fl-category-level__value--*` child before reading the number and keeps `added`.
  - **Pending** (`fitness.is_pending`): not expired but no level. Result sensor stays unknown with icon `mdi:timer-sand` and `pending: true`; the panel shows the hourglass + "Pending". The daily sync refreshes Fitness Level early while anything is pending (`FitnessCoordinator.has_pending`).
  - **Results count for 1 year**, not 6 months: the default report window is "1 year" (buttons: 1 year / 6 months `d=1` / 3 months `d=0`); a Jan 2026 result still counted on Dec 14, 2026 and a Dec 7, 2025 one was expired. The page text saying "within the last 6 months" is wrong. `expires = date + 1 year` (Feb 29 → Feb 28).
  - 29 cards total as of Dec 2026. Metcon card names change when a different workout's result replaces one.

### Workout history (list page)
- `/members/<id>/workout_sessions?page=N` — 15 results per page, newest first. 189 pages / 2,835 results (Dec 2026).
- Each result is `li.workout_session` with id `workout_session_<session_id>`:
  - Date: `.post-privacy-text` → "December 09, 2026" (parse `%B %d, %Y`)
  - Title: `.item_title` holds two links (parsed in `parser.py`, verified Dec 2026):
    `<a href="/workouts/<workout_id>-slug">Workout name</a> : <b><a href="/workout_sessions/<id>">Formatted Result | Rx'd</a></b>`
    - Workout names can contain " : " — take them from the `/workouts/` link, never split the text.
    - Long names are truncated with "..." on the list page (~2% of results).
    - Last `|` part of the result is the Rx flag: `Rx'd` or `Not Rx'd` (scaled).
    - A change vs. the previous attempt is a sibling `span.improved` / `span.worsened` (e.g. `1 min 32.5 secs`).
  - Pagination: a "Load next 15 workout posts" link to `?page=N+1`; the last page has none, pages past the end are empty.
  - Sorted by **workout date, newest first** (verified on 5 pages across the range); session IDs are *not* in order, so key by session ID but never infer order from it. A result logged today for an old date lands deep in the list.
  - Description: `.workout-description` (movements, loads, rep scheme)
  - Athlete notes: `.feed_item_info > i` (plain text, multi-line)
- Session detail `/workout_sessions/<id>` has per-set loads, per-set levels, overall Workout Level, Rx flag (not needed for phase 1).
- **Export** is a POST button on the list page and the CSV is **emailed**, not downloaded — not usable for automated sync.

### CSV export format (for reference / validation)
Columns: `Date, Formatted Result, Result, Performed, Workout, Description, Notes`
- `Formatted Result` is human-readable ("3 mins 30 secs", "8 rounds + 30 Rows | 760 reps", "175 lbs | 175 lbs"); `Result` is raw numeric (ms, kg, meters).
- `Performed`: `prescribed` | `modified`.
- No session IDs, no time of day, rows not date-sorted. 3 exact duplicate rows — real separate sessions on BTWB, keep them. 237 `Completed` results + 6 with an empty score.
- Lift results lead with total volume: `5625 lbs | 225 lbs, 225 lbs, ...` — the part after `|` is the interesting display value.

## Design

- **Storage:** integration's own `Store` (JSON in `.storage/`), keyed by BTWB session ID. ~6k results ≈ 1–3 MB — fine. Keep the full list in memory, index by `MM-DD` for on-this-day. Save only when data changes, with `async_delay_save`. Search (phase 6) and records (phase 7) run in memory over the store, with cached indexes rebuilt only when results change; SQLite isn't needed at this size.
- **Never put the full history in entity attributes** (recorder 16 KB attribute limit, websocket bloat).
- **Backfill:** on first setup, page through all list pages with ≥1 s between requests (~8 min in practice; resumable via `meta.backfill_next_page`). Validated Dec 2026 with `scripts/compare_csv.py`: every date matches the user's CSV (2,834 rows; the store had 1 newer result). When it finishes, `HistoryCoordinator._async_backfill` posts a persistent notification "BTWB history downloaded" (`display.backfill_message`: count, year range, link to the `/btwb` panel), once per entry; full resyncs have their own notification.
- **Daily sync:** fetch page 1; go on only while a whole page is unseen. Back-dated results older than page 1 (~2 weeks) are missed until a re-scan or full resync.
- **Edits/deletes:** every `RESCAN_DAYS` (7) the daily sync re-scans `RESCAN_PAGES` (4, ~2 months) instead; `btwb.full_resync` re-reads everything. Deleted = stored before the scan, not seen, and dated after the oldest date the scan reached (`parser.deleted_ids`). Deletions are skipped if the scan read nothing, any result was unreadable, or it would remove > 2% (min 10) — a BTWB glitch must never wipe the local history.
- **Fitness Level refresh:** a few times a day (9 page loads).

### Entities
- `calendar.btwb_workouts` — each result is an all-day event (title = workout name, description = score, Rx, workout description, notes). Serve from the store in `async_get_events` for the requested range.
- `sensor.btwb_on_this_day` — state = count of past results on today's MM-DD; attribute `workouts` = list of `{year, name, score, performed, notes}` (newest first). Refresh at local midnight. Exclude the attribute from the recorder (`_unrecorded_attributes`).
- `sensor.btwb_fitness_level` + one sensor per category (state_class `measurement` for long-term stats). Attributes: type, confidence, change, last updated.
- `custom:btwb-level-card` — vanilla JS (no Lit/imports) in `frontend/btwb-level-card.js`, served at `/btwb_static/` and loaded with `add_extra_js_url` in `async_setup` (manifest depends on `frontend`, `http`). Exists because the built-in gauge can only show text in its centre, not an icon.
- `sensor.btwb_fitness_type` + `sensor.btwb_<category>_type` — enum sensors with the level's animal (derived, no extra requests).
- Per-result sensors from category cards (e.g. `sensor.btwb_back_squat`): state = level; attributes = score/weight, date set, source workout, expiration date.
- Optional later: next-expiring-result sensor for re-test reminders; morning "on this day" notification.

### Edge cases
- Feb 29 results in non-leap years show on **Feb 28** (`display._same_day_dates`).
- Dates with no history (currently only Dec 25): card shows "Nothing logged on this day in past years."
- Results with empty score → show "Completed".

## Build phases

1. **Skeleton + config flow** — `manifest.json` (requirements: `beautifulsoup4`), `const.py`, `config_flow.py` (email + password, validates real login, unique_id = member ID), `api.py` (login/CSRF/session, member ID discovery), strings/translations. Goal: "Beyond the Whiteboard" can be added in the test HA.
2. **Scraper + store + backfill** — list-page parser, `store.py`, backfill with throttling, count check vs CSV.
3. **Calendar + on-this-day sensor** + example Markdown dashboard card (`examples/`), plus the daily incremental sync (pulled forward from phase 5): startup + daily at `SYNC_TIME`, manual via `homeassistant.update_entity`.
4. **Fitness Level sensors** — overview + 8 categories + per-result cards; snapshot kept in the store, refreshed every `FITNESS_INTERVAL` (12 h; levels only change with new or expiring results).
5. **Sync polish** — weekly re-scan, `btwb.full_resync` action (background, persistent notification when done), diagnostics (credentials and title redacted, counts only). Reauth flow was done in phase 1.
6. **BTWB sidebar panel** — a "BTWB" sidebar entry for every user (not admin-only; the data isn't sensitive) with three tabs (phase 7 adds a fourth, Records):
   - **Fitness Level**: the level card for overall + each category, a key of the 10 type icons with their ranges (current type outlined), and every result card with its level, score, date and expiry (what to re-test, and when).
   - **On this day**: like the card, but any date (‹ › and a date picker).
   - **Search**: text over workout name, description and notes (all words must match), filters for date range and Rx'd/scaled, newest first, linking to the session on BTWB.
   - **Lists show 15 items** (`PAGE` in the panel) with Show N more / Show less and "Showing X of Y": Fitness results, On this day, Search, Records, detail attempts. Search fetches 15 at a time (`offset`/`limit` on `btwb/search`); the others are already in memory. Changing a filter, sort, date or category goes back to 15.
   Served from the integration (`frontend/btwb-panel.js`, vanilla JS like the card) and registered with `panel_custom`; data comes over websocket commands (`btwb/…`) from the local store, so it makes **no** BTWB requests. In-memory search is fast enough at this size; no SQLite. The dashboard cards stay for dashboards.
7. **Records + drill-down** — personal bests per movement and per repeated workout (`records.py`, pure; computed locally from stored results, no BTWB requests):
   - **Scores** read from the formatted result: load (heaviest set; the part after `|` when the head is total volume or "Completed"), time (lower is better), reps, rounds (+ partial), distance/calories. "Completed"/empty can't be ranked (~12%).
   - **Grouping:** lifts by movement (part before " : ", e.g. all "Front Squat : …" rep schemes together) when any of its results is a load; everything else by exact workout name. ~2% truncated names ("…") may split a group.
   - **Bests:** a group's main score kind is its most common one; best = Rx'd (or no Rx flag) results of that kind, best scaled separately. Lifts also get the heaviest set per rep count (from "1x3", "5-5-5", "1 Rep Max"). PR = better than every earlier attempt. Bests can differ from BTWB's own PR markers.
   - **Panel:** a **Records** tab (every lift, and every workout done 2+ times, with best/date/attempts, filterable) and a detail page opened by clicking any workout name in the panel (best, best scaled, rep bests, chart over time, all attempts with PRs marked). Names keep a small ↗ link to BTWB.
   - Verified Dec 2026: heaviest Front Squat = 315 lbs, first on 2023-06-12 and matched on 2025-10-10 ("Front Squat : 1 Rep Max"; equal later scores are listed as `ties`, shown "Matched"); 71 Front Squat results once rep-scheme names like "Front Squat 2-2" are grouped in. Records lists 162 groups.

Be polite to btwb.com: throttle requests, set a clear User-Agent (`const.USER_AGENT`: name, version, repo link; never the user's account or email: BTWB already knows the account from the session cookie), cache, and never scrape more than needed.
