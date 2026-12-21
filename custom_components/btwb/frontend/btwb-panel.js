// BTWB sidebar panel: Fitness Level, On this day (any date), Search and
// Records, plus a detail page per lift / workout (bests, chart, attempts)
// opened by clicking a workout name anywhere in the panel.
// Registered by the btwb integration (panel_custom, open to every user).
// Data comes from the integration's websocket commands (btwb/...), which
// read the local store: opening the panel never contacts btwb.com.

import "./btwb-level-card.js";

const TABS = [
  ["fitness", "Fitness Level"],
  ["day", "On this day"],
  ["search", "Search"],
  ["records", "Records"],
];
const PAGE = 15; // items per list at first, and per "Show more"
// The level types and their ranges, for the key on the Fitness Level tab.
// Rabbit (0-9) is this integration's own; BTWB leaves that band blank.
const LEVEL_KEY = [
  ["Rabbit", "0–9"], ["Fox", "10–19"], ["Wolf", "20–29"], ["Cheetah", "30–39"], ["Tiger", "40–49"],
  ["Lion", "50–59"], ["Grizzly", "60–69"], ["Griffin", "70–79"], ["Phoenix", "80–89"], ["Dragon", "90–99"],
];
const SOON_DAYS = 30; // results expiring within this many days are highlighted

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const reEsc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

const pad = (n) => String(n).padStart(2, "0");
const isoOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const dateOf = (iso) => new Date(`${iso}T12:00:00`); // midday: no DST edge cases
const isoToday = () => isoOf(new Date());
const addDays = (iso, n) => {
  const d = dateOf(iso);
  d.setDate(d.getDate() + n);
  return isoOf(d);
};
const daysUntil = (iso) => Math.round((dateOf(iso) - dateOf(isoToday())) / 86400000);

// A charted score value as text (values as records.py compares them).
function fmtValue(kind, v) {
  const n = (x) => Math.round(x).toLocaleString();
  if (kind === "load") return `${n(v)} lbs`;
  if (kind === "time") {
    const s = Math.round(v), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return h ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
  }
  if (kind === "rounds") {
    const rounds = Math.floor(v / 100000), partial = Math.round(v % 100000);
    return partial ? `${rounds} rds + ${partial}` : `${rounds} rds`;
  }
  if (kind === "reps") return `${n(v)} reps`;
  if (kind === "distance") return `${n(v)} m`;
  return `${n(v)} cal`;
}

const words = (text) => text.toLowerCase().split(/\s+/).filter(Boolean);

// Text with the search words marked, HTML-escaped.
function highlight(text, words) {
  if (!text) return "";
  if (!words.length) return esc(text);
  const re = new RegExp(`(${words.map(reEsc).join("|")})`, "gi");
  return text.split(re).map((part, i) => (i % 2 ? `<mark>${esc(part)}</mark>` : esc(part))).join("");
}

const plural = (n, one, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

class BtwbPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    const saved = localStorage.getItem("btwb-panel-tab");
    this._tab = TABS.some(([key]) => key === saved) ? saved : "fitness";
    this._entries = null; // [{entry_id, title, results}] once loaded
    this._entry = null;
    this._reset();
  }

  // Everything that belongs to one account.
  _reset() {
    this._fitness = undefined; // undefined: not loaded; null: no snapshot yet
    this._category = null; // fitness results filtered to one category
    this._sort = "expires";
    this._day = isoToday();
    this._q = { query: "", start: "", end: "", rx: "" };
    this._results = null; // null: no search run yet
    this._total = 0;
    this._seq = 0; // ignore answers to superseded searches
    this._records = undefined; // the Records list, once loaded
    this._rec = { filter: "", type: "", sort: "name" };
    this._shown = { fitness: PAGE, day: PAGE, records: PAGE, detail: PAGE }; // items shown per list
    this._dayItems = null; // the On this day answer being shown
    this._detailData = null; // the record page being shown
    this._detail = null; // the lift / workout key whose page is open
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._build();
      this._loadEntries();
    }
    if (this._menu) this._menu.hass = hass;
    this.shadowRoot.querySelectorAll("btwb-level-card").forEach((card) => (card.hass = hass));
  }

  get hass() {
    return this._hass;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set route(_route) {}

  set panel(_panel) {}

  get _lang() {
    return this._hass?.locale?.language || this._hass?.language || undefined;
  }

  _fmtDate(iso, opts = { year: "numeric", month: "short", day: "numeric" }) {
    return iso ? dateOf(iso).toLocaleDateString(this._lang, opts) : "–";
  }

  _ws(type, extra = {}) {
    return this._hass.callWS({ type, ...(this._entry ? { entry_id: this._entry } : {}), ...extra });
  }

  // ---- layout -------------------------------------------------------------

  _build() {
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="header">
        <div class="toolbar">
          <span class="menu"></span>
          <div class="title">BTWB</div>
          <select class="account" hidden></select>
        </div>
        <div class="tabs" role="tablist">
          ${TABS.map(([key, label]) => `<button role="tab" data-tab="${key}">${label}</button>`).join("")}
        </div>
      </div>
      <div class="content"></div>`;
    this._content = this.shadowRoot.querySelector(".content");

    this._menu = document.createElement("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this.shadowRoot.querySelector(".menu").appendChild(this._menu);

    this.shadowRoot.querySelectorAll("[data-tab]").forEach((button) =>
      button.addEventListener("click", () => this._setTab(button.dataset.tab)));
    this.shadowRoot.querySelector(".account").addEventListener("change", (ev) => {
      this._entry = ev.target.value;
      this._reset();
      this._show();
    });
    this._content.addEventListener("click", (ev) => this._onClick(ev));
    this._content.addEventListener("change", (ev) => this._onChange(ev));
    this._content.addEventListener("input", (ev) => this._onInput(ev));
    this._markTab();
  }

  async _loadEntries() {
    try {
      this._entries = await this._hass.callWS({ type: "btwb/entries" });
    } catch (err) {
      this._entries = [];
      this._error = err.message || String(err);
    }
    this._entry = this._entries[0]?.entry_id ?? null;
    const picker = this.shadowRoot.querySelector(".account");
    picker.hidden = this._entries.length < 2;
    picker.innerHTML = this._entries
      .map((e) => `<option value="${esc(e.entry_id)}">${esc(e.title)}</option>`)
      .join("");
    this._show();
  }

  _setTab(tab) {
    this._detail = null;
    this._tab = tab;
    localStorage.setItem("btwb-panel-tab", tab);
    this._markTab();
    this._show();
  }

  _markTab() {
    this.shadowRoot.querySelectorAll("[data-tab]").forEach((button) => {
      const active = button.dataset.tab === this._tab;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active);
    });
  }

  _show() {
    if (this._entries === null) {
      this._content.innerHTML = `<div class="empty">Loading…</div>`;
    } else if (!this._entries.length) {
      this._content.innerHTML = `<div class="empty">${
        this._error
          ? `Couldn't load BTWB data: ${esc(this._error)}`
          : "No BTWB account is set up. Add the Beyond the Whiteboard integration under Settings → Devices &amp; services."
      }</div>`;
    } else if (this._detail) {
      this._showDetail();
    } else if (this._tab === "fitness") {
      this._showFitness();
    } else if (this._tab === "day") {
      this._showDay();
    } else if (this._tab === "records") {
      this._showRecords();
    } else {
      this._showSearch();
    }
  }

  // Level cards in the panel are configured with level/type directly.
  _levelCard(cfg) {
    return `<btwb-level-card data-cfg="${esc(JSON.stringify(cfg))}"></btwb-level-card>`;
  }

  _wireCards() {
    this._content.querySelectorAll("btwb-level-card[data-cfg]").forEach((card) => {
      card.setConfig(JSON.parse(card.dataset.cfg));
      card.hass = this._hass;
    });
  }

  // A workout name that opens its records page, plus a small link to BTWB.
  _name(name, group, url, marked = null) {
    const text = marked ?? esc(name);
    const ext = url ? `<a class="ext" href="${esc(url)}" target="_blank" rel="noreferrer" title="Open on BTWB">↗</a>` : "";
    return group
      ? `<a class="workout" href="#" data-group="${esc(group)}" title="Records for ${esc(name)}">${text}</a>${ext}`
      : `<span class="workout plain">${text}</span>${ext}`;
  }

  // One logged result (On this day, Search and record pages).
  // opts.link false: the name doesn't open a records page (already on it).
  _item(r, words = [], showDate = true, opts = {}) {
    const rx = r.rx === true ? `<span class="chip rx">Rx'd</span>`
      : r.rx === false ? `<span class="chip scaled">Scaled</span>` : "";
    const change = r.change
      ? `<span class="${r.improved ? "up" : "down"}">${r.improved ? "▲" : "▼"} ${esc(r.change)}</span>`
      : "";
    const inDescription = words.length && words.some((w) => (r.description || "").toLowerCase().includes(w.toLowerCase()));
    return `
      <div class="item">
        <div class="item-head">
          <span class="name">${this._name(r.workout, opts.link === false ? null : r.group, r.url, highlight(r.workout, words))}</span>
          ${showDate ? `<span class="date">${esc(this._fmtDate(r.date))}</span>` : ""}
        </div>
        <div class="score">${esc(r.result)} ${rx} ${change}${
          r.best ? ` <span class="badge best">Best</span>` : r.pr ? ` <span class="badge">PR</span>` : ""}</div>
        ${r.notes ? `<div class="notes">${highlight(r.notes, words)}</div>` : ""}
        ${r.description ? `<details ${inDescription ? "open" : ""}><summary>Workout</summary><div class="desc">${highlight(r.description, words)}</div></details>` : ""}
      </div>`;
  }

  // ---- Fitness Level ------------------------------------------------------

  async _showFitness() {
    if (this._fitness === undefined) {
      this._content.innerHTML = `<div class="empty">Loading…</div>`;
      try {
        this._fitness = await this._ws("btwb/fitness");
      } catch (err) {
        this._content.innerHTML = `<div class="empty">Couldn't load the Fitness Level: ${esc(err.message || err)}</div>`;
        return;
      }
      if (this._tab !== "fitness") return;
    }
    const f = this._fitness;
    if (!f) {
      this._content.innerHTML = `<div class="empty">No Fitness Level yet. It's fetched from BTWB shortly after Home Assistant starts.</div>`;
      return;
    }

    const categories = Object.entries(f.categories || {})
      .map(([slug, c]) => ({ slug, ...c }))
      .sort((a, b) => (b.level ?? -1) - (a.level ?? -1));
    const allCards = categories.flatMap((c) =>
      (c.results || []).map((r) => ({ ...r, category: c.name, slug: c.slug })));
    const counting = allCards.filter((r) => !r.expired);
    const soon = counting.filter((r) => r.expires && daysUntil(r.expires) <= SOON_DAYS);
    const change = f.change == null ? "–"
      : f.change > 0 ? `<span class="up">▲ ${f.change}</span>`
      : f.change < 0 ? `<span class="down">▼ ${-f.change}</span>` : "No change";

    this._content.innerHTML = `
      <div class="overview">
        <div class="overall">${this._levelCard({ level: f.level, type: f.type, name: "Fitness Level" })}</div>
        <div class="panel-card facts">
          <dl>
            <dt>Change</dt><dd>${change}${f.change_period ? ` <span class="sub">in the last ${esc(f.change_period)}</span>` : ""}</dd>
            <dt>Confidence</dt><dd>${esc(f.confidence || "–")}</dd>
            <dt>Results counting</dt><dd>${counting.length}</dd>
            <dt>Expiring in ${SOON_DAYS} days</dt><dd>${soon.length ? `<span class="soon">${soon.length}</span>` : "None"}</dd>
            <dt>Levels updated</dt><dd>${esc(this._fmtDate(f.last_updated))}</dd>
          </dl>
          <p class="sub">Results count for one year. Re-test before one expires to keep it counting.</p>
          <div class="key" aria-label="Level types">
            ${LEVEL_KEY.map(([t, range]) => `
              <div class="key-item ${t === f.type ? "current" : ""}" title="${t}: levels ${range}">
                <ha-icon icon="btwb:${t.toLowerCase()}"></ha-icon>
                <div class="key-name">${t}</div>
                <div class="sub">${range}</div>
              </div>`).join("")}
          </div>
        </div>
      </div>
      <h2>Categories</h2>
      <div class="cats">
        ${categories.map((c) => `
          <div class="cat ${this._category === c.slug ? "selected" : ""}" data-cat="${esc(c.slug)}" title="Show ${esc(c.name)} results">
            ${this._levelCard({ level: c.level, type: c.type, name: c.name, compact: true })}
          </div>`).join("")}
      </div>
      <div class="results-head">
        <h2>Results${this._category ? ` · ${esc(categories.find((c) => c.slug === this._category)?.name)}` : ""}</h2>
        ${this._category ? `<button class="btn" data-action="all-categories">Show all</button>` : ""}
        <span class="spacer"></span>
        <select data-action="sort" aria-label="Sort">
          ${[["expires", "Expiring soonest"], ["level", "Highest level"], ["date", "Newest"]]
            .map(([v, l]) => `<option value="${v}" ${this._sort === v ? "selected" : ""}>${l}</option>`).join("")}
        </select>
      </div>
      ${this._resultsTable(allCards)}`;
    this._wireCards();
  }

  _resultsTable(cards) {
    const shown = cards.filter((r) => !this._category || r.slug === this._category);
    const sorters = {
      // Expired last; then soonest expiry first.
      expires: (a, b) => (a.expired - b.expired) || String(a.expires || "9").localeCompare(String(b.expires || "9")),
      level: (a, b) => (b.level ?? -1) - (a.level ?? -1),
      date: (a, b) => String(b.date || "").localeCompare(String(a.date || "")),
    };
    shown.sort(sorters[this._sort]);
    if (!shown.length) return `<div class="empty">No results.</div>`;
    const total = shown.length;
    shown.splice(this._shown.fitness);
    return `
      <table>
        <thead><tr>
          <th>Level</th><th>Result</th><th class="wide">Category</th><th>Score</th>
          <th class="wide">Date</th><th>Expires</th>
        </tr></thead>
        <tbody>
          ${shown.map((r) => {
            const days = r.expires ? daysUntil(r.expires) : null;
            const expires = r.expired ? `<span class="sub">Expired</span>`
              : days === null ? "–"
              : `${esc(this._fmtDate(r.expires))}<div class="sub ${days <= SOON_DAYS ? "soon" : ""}">${
                days <= 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`}</div>`;
            const name = this._name(r.name, r.group, r.url);
            const source = r.source && r.source !== r.name ? `<div class="sub">${esc(r.source)}</div>` : "";
            const rx = r.rx === true ? ` <span class="chip rx">Rx'd</span>` : r.rx === false ? ` <span class="chip scaled">Scaled</span>` : "";
            return `
              <tr class="${r.expired ? "expired" : ""}">
                <td>${r.pending
                  ? `<div class="lvl pending" title="BTWB hasn't worked out this level yet; it's checked again at the next sync"><ha-icon icon="mdi:timer-sand"></ha-icon>Pending</div>`
                  : `<div class="lvl">${r.type ? `<ha-icon icon="btwb:${esc(r.type.toLowerCase())}" title="${esc(r.type)}"></ha-icon>` : ""}${r.level ?? "–"}</div>`}</td>
                <td>${name}${source}</td>
                <td class="wide">${esc(r.category)}</td>
                <td>${esc(r.score || "–")}${rx}</td>
                <td class="wide">${esc(this._fmtDate(r.date))}</td>
                <td>${expires}</td>
              </tr>`;
          }).join("")}
        </tbody>
      </table>
      ${this._pager("fitness", this._shown.fitness, total)}`;
  }

  // Show more / Show less under a list of `total` items, `shown` of them visible.
  _pager(list, shown, total) {
    if (total <= PAGE) return "";
    const left = total - shown;
    return `
      <div class="pager">
        ${left > 0 ? `<button class="btn" data-action="more" data-list="${list}">Show ${Math.min(PAGE, left)} more</button>` : ""}
        ${shown > PAGE ? `<button class="btn" data-action="less" data-list="${list}">Show less</button>` : ""}
        <span class="sub">Showing ${Math.min(shown, total).toLocaleString()} of ${total.toLocaleString()}</span>
      </div>`;
  }

  // ---- On this day --------------------------------------------------------

  async _showDay() {
    const day = this._day;
    this._dayItems = null;
    const title = this._fmtDate(day, { month: "long", day: "numeric" });
    this._content.innerHTML = `
      <div class="controls">
        <button class="btn" data-action="prev-day" aria-label="Previous day">‹</button>
        <input type="date" data-action="day" value="${esc(day)}" aria-label="Date">
        <button class="btn" data-action="next-day" aria-label="Next day">›</button>
        ${day !== isoToday() ? `<button class="btn" data-action="today">Today</button>` : ""}
      </div>
      <h2 class="day-title">${esc(title)}</h2>
      <div class="day-list"><div class="empty">Loading…</div></div>`;
    const [, month, dom] = day.split("-").map(Number);
    let items;
    try {
      items = await this._ws("btwb/on_this_day", { month, day: dom });
    } catch (err) {
      items = null;
      this._content.querySelector(".day-list").innerHTML = `<div class="empty">Couldn't load: ${esc(err.message || err)}</div>`;
    }
    if (this._tab !== "day" || this._day !== day || !items) return;
    this._dayItems = items;
    const years = [...new Set(items.map((w) => w.year))];
    this._content.querySelector(".day-title").innerHTML = `${esc(title)}${items.length
      ? ` <span class="sub">${plural(items.length, "result")} in ${plural(years.length, "year")}</span>` : ""}`;
    this._renderDay();
  }

  _renderDay() {
    const box = this._content.querySelector(".day-list");
    const all = this._dayItems;
    if (!box || !all) return;
    const items = all.slice(0, this._shown.day);
    const years = [...new Set(items.map((w) => w.year))];
    box.innerHTML = items.length
      ? years.map((year) => {
        const group = items.filter((w) => w.year === year);
        const ago = group[0].years_ago;
        const when = ago === 0 ? "this year" : ago === 1 ? "1 year ago" : `${ago} years ago`;
        return `<div class="year">${year}<span>${when}</span></div>${group.map((w) => this._item(w, [], false)).join("")}`;
      }).join("") + this._pager("day", this._shown.day, all.length)
      : `<div class="empty">Nothing logged on this day in any year.</div>`;
  }

  // ---- Search -------------------------------------------------------------

  _showSearch() {
    const q = this._q;
    this._content.innerHTML = `
      <div class="controls">
        <input type="search" data-action="query" value="${esc(q.query)}"
               placeholder="Search workouts, descriptions and notes" aria-label="Search">
      </div>
      <div class="controls">
        <label>From <input type="date" data-action="start" value="${esc(q.start)}"></label>
        <label>To <input type="date" data-action="end" value="${esc(q.end)}"></label>
        <select data-action="rx" aria-label="Rx'd or scaled">
          ${[["", "Rx'd and scaled"], ["rx", "Rx'd only"], ["scaled", "Scaled only"]]
            .map(([v, l]) => `<option value="${v}" ${q.rx === v ? "selected" : ""}>${l}</option>`).join("")}
        </select>
        ${q.query || q.start || q.end || q.rx ? `<button class="btn" data-action="clear">Clear</button>` : ""}
      </div>
      <div class="search-results"></div>`;
    if (!this._narrow) { // on phones focusing would pop up the keyboard
      const input = this._content.querySelector('[data-action="query"]');
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
    if (this._results === null) this._runSearch(true);
    else this._renderSearchResults();
  }

  async _runSearch(reset) {
    const seq = ++this._seq;
    const q = this._q;
    const msg = { query: q.query, offset: reset ? 0 : this._results.length, limit: PAGE };
    if (q.start) msg.start = q.start;
    if (q.end) msg.end = q.end;
    if (q.rx) msg.rx = q.rx === "rx";
    let res;
    try {
      res = await this._ws("btwb/search", msg);
    } catch (err) {
      const box = this._content.querySelector(".search-results");
      if (box) box.innerHTML = `<div class="empty">Search failed: ${esc(err.message || err)}</div>`;
      return;
    }
    if (seq !== this._seq) return; // a newer search is on its way
    this._results = reset ? res.results : this._results.concat(res.results);
    this._total = res.total;
    if (this._tab === "search") this._renderSearchResults();
  }

  _renderSearchResults() {
    const box = this._content.querySelector(".search-results");
    if (!box) return;
    const q = this._q;
    const words = q.query.trim().split(/\s+/).filter(Boolean);
    const filtered = words.length || q.start || q.end || q.rx;
    const summary = !this._total
      ? (filtered ? "No results match." : "No results stored yet.")
      : filtered ? `${plural(this._total, "result")}, newest first`
      : `All ${plural(this._total, "result")}, newest first`;
    box.innerHTML = `
      <div class="summary">${summary}</div>
      ${this._results.map((r) => this._item(r, words)).join("")}
      ${this._pager("search", this._results.length, this._total)}`;
  }

  // ---- Records -------------------------------------------------------------

  async _showRecords() {
    const q = this._rec;
    this._content.innerHTML = `
      <div class="controls">
        <input type="search" data-action="rec-filter" value="${esc(q.filter)}"
               placeholder="Filter lifts and workouts, e.g. front squat" aria-label="Filter">
        <select data-action="rec-type" aria-label="Show">
          ${[["", "Lifts and workouts"], ["lift", "Lifts"], ["workout", "Workouts"]]
            .map(([v, l]) => `<option value="${v}" ${q.type === v ? "selected" : ""}>${l}</option>`).join("")}
        </select>
        <select data-action="rec-sort" aria-label="Sort">
          ${[["name", "Name"], ["attempts", "Most attempts"], ["last", "Last done"], ["best", "Newest best"]]
            .map(([v, l]) => `<option value="${v}" ${q.sort === v ? "selected" : ""}>${l}</option>`).join("")}
        </select>
      </div>
      <div class="records-list"><div class="empty">Loading…</div></div>`;
    if (!this._narrow) this._content.querySelector('[data-action="rec-filter"]').focus();
    if (this._records === undefined) {
      try {
        this._records = await this._ws("btwb/records");
      } catch (err) {
        this._content.querySelector(".records-list").innerHTML = `<div class="empty">Couldn't load records: ${esc(err.message || err)}</div>`;
        return;
      }
      if (this._tab !== "records" || this._detail) return;
    }
    this._renderRecords();
  }

  _renderRecords() {
    const box = this._content.querySelector(".records-list");
    if (!box) return;
    const q = this._rec;
    const want = words(q.filter);
    const best = (s) => s.best || s.best_scaled;
    const rows = this._records.filter((s) =>
      (!q.type || s.type === q.type) && want.every((w) => s.name.toLowerCase().includes(w)));
    const sorters = {
      name: (a, b) => a.name.localeCompare(b.name, this._lang, { sensitivity: "base" }),
      attempts: (a, b) => b.attempts - a.attempts,
      last: (a, b) => b.last_date.localeCompare(a.last_date),
      best: (a, b) => best(b).date.localeCompare(best(a).date),
    };
    rows.sort(sorters[q.sort]);
    const total = rows.length;
    rows.splice(this._shown.records);
    if (!rows.length) {
      box.innerHTML = `<div class="empty">${this._records.length ? "Nothing matches." : "No records yet."}</div>`;
      return;
    }
    box.innerHTML = `
      <div class="summary">${plural(total, "lift or workout", "lifts and workouts")}. Listed once you've done them twice.</div>
      <table class="records">
        <thead><tr><th>Lift or workout</th><th>Best</th><th class="wide">Date</th><th>Attempts</th><th class="wide">Last done</th></tr></thead>
        <tbody>
          ${rows.map((s) => {
            const b = best(s);
            return `
              <tr class="link" data-group="${esc(s.key)}">
                <td><a class="workout" href="#" data-group="${esc(s.key)}">${highlight(s.name, want)}</a>
                    <div class="sub">${s.type === "lift" ? "Lift" : "Workout"}</div></td>
                <td>${esc(b.score)}${s.best ? "" : ` <span class="chip scaled">Scaled</span>`}
                    <div class="sub narrow-only">${esc(this._fmtDate(b.date))}</div></td>
                <td class="wide">${esc(this._fmtDate(b.date))}</td>
                <td>${s.attempts}</td>
                <td class="wide">${esc(this._fmtDate(s.last_date))}</td>
              </tr>`;
          }).join("")}
        </tbody>
      </table>
      ${this._pager("records", this._shown.records, total)}`;
  }

  // ---- Lift / workout page ------------------------------------------------

  _openDetail(key) {
    this._detail = key;
    this._shown.detail = PAGE;
    this._show();
    window.scrollTo({ top: 0 });
  }

  async _showDetail() {
    const key = this._detail;
    if (this._detailData && this._detailData.key === key) {
      this._renderDetail(); // e.g. back from another tab render
      return;
    }
    this._content.innerHTML = `<div class="empty">Loading…</div>`;
    let d;
    try {
      d = await this._ws("btwb/record", { key });
    } catch (err) {
      this._content.innerHTML = `${this._backButton()}<div class="empty">Couldn't load this record: ${esc(err.message || err)}</div>`;
      return;
    }
    if (this._detail !== key) return;
    this._detailData = d;
    this._renderDetail();
  }

  _renderDetail() {
    const d = this._detailData;
    const years = d.first_date.slice(0, 4) === d.last_date.slice(0, 4)
      ? d.first_date.slice(0, 4) : `${d.first_date.slice(0, 4)}–${d.last_date.slice(0, 4)}`;
    const prs = d.attempts.filter((a) => a.pr).length;
    const latest = d.attempts.find((a) => a.score);
    const tile = (label, b, extra = "") => !b ? "" : `
      <div class="tile">
        <div class="tile-label">${label}</div>
        <div class="tile-value">${esc(b.score)}</div>
        <div class="sub">${esc(this._fmtDate(b.date))}${d.type === "lift" && b.workout !== d.name ? ` · ${esc(b.workout.replace(`${d.name} : `, ""))}` : ""}
          ${b.url ? `<a class="ext" href="${esc(b.url)}" target="_blank" rel="noreferrer" title="Open on BTWB">↗</a>` : ""}</div>
        ${b.ties && b.ties.length ? `<div class="sub">Matched ${b.ties.map((t) => esc(this._fmtDate(t))).join(", ")}</div>` : ""}
        ${extra}
      </div>`;
    this._content.innerHTML = `
      ${this._backButton()}
      <div class="detail-title">
        <h1>${esc(d.name)}</h1>
        <div class="sub">${d.type === "lift" ? "Lift" : "Workout"} · ${plural(d.attempts.length, "result")} · ${years} ·
          ${d.better === "lower" ? "lower is better" : "higher is better"}</div>
      </div>
      <div class="tiles">
        ${tile(d.best_scaled && !d.best ? "Best (scaled)" : "Personal best", d.best || d.best_scaled)}
        ${d.best && d.best_scaled ? tile("Best scaled", d.best_scaled) : ""}
        ${latest ? tile("Latest", latest) : ""}
        <div class="tile">
          <div class="tile-label">Attempts</div>
          <div class="tile-value">${d.attempts.length}</div>
          <div class="sub">${plural(prs, "PR")} along the way</div>
        </div>
      </div>
      ${d.rep_bests.length ? `
        <h2>Best by reps</h2>
        <div class="reps">
          ${d.rep_bests.map((b) => `
            <div class="rep">
              <div class="tile-label">${plural(b.reps, "rep")}</div>
              <div class="rep-value">${esc(b.score)}</div>
              <div class="sub">${esc(this._fmtDate(b.date))}</div>
            </div>`).join("")}
        </div>` : ""}
      ${d.series.length > 1 ? `<h2>Progress</h2><div class="panel-card">${this._chart(d)}</div>` : ""}
      <h2>All results</h2>
      ${d.attempts.slice(0, this._shown.detail).map((a) => this._item(a, [], true, { link: false })).join("")}
      ${this._pager("detail", this._shown.detail, d.attempts.length)}`;
  }

  _backButton() {
    const tab = TABS.find(([key]) => key === this._tab)?.[1] ?? "";
    return `<button class="btn back" data-action="back">‹ ${esc(tab)}</button>`;
  }

  // Scores over time; better is always up. The line steps through each PR.
  _chart(d) {
    const pts = d.series;
    const W = 640, H = 230, L = 64, R = 16, T = 14, B = 28;
    const xs = pts.map((p) => dateOf(p.date).getTime());
    let x0 = Math.min(...xs), x1 = Math.max(...xs);
    if (x0 === x1) { x0 -= 864e5 * 30; x1 += 864e5 * 30; }
    const vals = pts.map((p) => p.value);
    let v0 = Math.min(...vals), v1 = Math.max(...vals);
    if (v0 === v1) { v0 -= 1; v1 += 1; }
    const lo = v0, hi = v1, padV = (v1 - v0) * 0.08;
    v0 -= padV; v1 += padV;
    const lower = d.better === "lower";
    const X = (t) => L + ((t - x0) / (x1 - x0)) * (W - L - R);
    const Y = (v) => { const f = (v - v0) / (v1 - v0); return T + (lower ? f : 1 - f) * (H - T - B); };

    // Grid: best and worst values, and a few year marks.
    const yTicks = [...new Set([lo, (lo + hi) / 2, hi])].map((v) => `
      <line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" />
      <text class="axis" x="${L - 8}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${esc(fmtValue(d.score_kind, v))}</text>`).join("");
    const y0 = new Date(x0).getFullYear() + 1, y1 = new Date(x1).getFullYear();
    const step = Math.max(1, Math.ceil((y1 - y0 + 1) / 6));
    let xTicks = "";
    for (let y = y0; y <= y1; y += step) {
      const x = X(new Date(y, 0, 1).getTime());
      xTicks += `<line class="grid" x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${T}" y2="${H - B}" />
        <text class="axis" x="${x.toFixed(1)}" y="${H - 8}" text-anchor="middle">${y}</text>`;
    }

    const line = pts.map((p, i) => `${i ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(p.value).toFixed(1)}`).join(" ");
    let steps = "", last = null;
    pts.forEach((p, i) => {
      if (!p.pr) return;
      const x = X(xs[i]).toFixed(1), y = Y(p.value).toFixed(1);
      steps += last ? ` H${x} V${y}` : `M${x},${y}`;
      last = p;
    });
    if (last) steps += ` H${(W - R).toFixed(1)}`;
    const dots = pts.map((p, i) => `
      <circle cx="${X(xs[i]).toFixed(1)}" cy="${Y(p.value).toFixed(1)}" r="${p.pr ? 5 : 3.5}"
              class="${p.pr ? "pr" : p.rx === false ? "scaled" : "dot"}">
        <title>${esc(this._fmtDate(p.date))}: ${esc(p.score)}${p.pr ? " · PR" : ""}${p.rx === false ? " · scaled" : ""}</title>
      </circle>`).join("");
    return `
      <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Results over time">
        ${yTicks}${xTicks}
        <path class="all" d="${line}" />
        <path class="steps" d="${steps}" />
        ${dots}
      </svg>
      <div class="legend">
        <span><i class="pr"></i>PR</span><span><i class="dot"></i>Result</span>
        ${pts.some((p) => p.rx === false) ? `<span><i class="scaled"></i>Scaled</span>` : ""}
        <span class="sub">${d.score_kind === "load" ? "Heaviest set per session" : ""}${d.better === "lower" ? "Faster is higher" : ""}</span>
      </div>`;
  }

  // ---- events -------------------------------------------------------------

  // Show more / less of a list, without fetching again (except search pages).
  _page(list, more) {
    if (list === "search") {
      if (more) {
        this._runSearch(false);
      } else {
        this._results = this._results.slice(0, PAGE);
        this._renderSearchResults();
      }
      return;
    }
    this._shown[list] = more ? this._shown[list] + PAGE : PAGE;
    ({ fitness: () => this._showFitness(), day: () => this._renderDay(),
       records: () => this._renderRecords(), detail: () => this._renderDetail() })[list]();
  }

  _onClick(ev) {
    if (ev.target.closest("a.ext")) return; // the BTWB link opens normally
    const group = ev.target.closest("[data-group]");
    if (group) {
      ev.preventDefault();
      this._openDetail(group.dataset.group);
      return;
    }
    const cat = ev.target.closest("[data-cat]");
    if (cat) {
      this._category = this._category === cat.dataset.cat ? null : cat.dataset.cat;
      this._shown.fitness = PAGE;
      this._showFitness();
      return;
    }
    const button = ev.target.closest("button[data-action]");
    const action = button?.dataset.action;
    if (action === "more" || action === "less") {
      this._page(button.dataset.list, action === "more");
    } else if (action === "back") {
      this._detail = null;
      this._show();
    } else if (action === "all-categories") {
      this._category = null;
      this._shown.fitness = PAGE;
      this._showFitness();
    } else if (action === "prev-day" || action === "next-day") {
      this._day = addDays(this._day, action === "prev-day" ? -1 : 1);
      this._shown.day = PAGE;
      this._showDay();
    } else if (action === "today") {
      this._day = isoToday();
      this._shown.day = PAGE;
      this._showDay();
    } else if (action === "clear") {
      this._q = { query: "", start: "", end: "", rx: "" };
      this._showSearch();
      this._runSearch(true);
    }
  }

  _onChange(ev) {
    const action = ev.target.dataset.action;
    if (action === "sort") {
      this._sort = ev.target.value;
      this._shown.fitness = PAGE;
      this._showFitness();
    } else if (action === "day" && ev.target.value) {
      this._day = ev.target.value;
      this._shown.day = PAGE;
      this._showDay();
    } else if (action === "rec-type" || action === "rec-sort") {
      this._rec[action === "rec-type" ? "type" : "sort"] = ev.target.value;
      this._shown.records = PAGE;
      this._renderRecords();
    } else if (["start", "end", "rx"].includes(action)) {
      this._q[action] = ev.target.value;
      this._showSearch(); // also updates the Clear button
      this._runSearch(true);
    }
  }

  _onInput(ev) {
    if (ev.target.dataset.action === "rec-filter") {
      this._rec.filter = ev.target.value;
      this._shown.records = PAGE;
      this._renderRecords();
      return;
    }
    if (ev.target.dataset.action !== "query") return;
    this._q.query = ev.target.value;
    clearTimeout(this._typing);
    this._typing = setTimeout(() => this._runSearch(true), 250);
  }
}

const STYLE = `
  :host {
    display: block;
    min-height: 100%;
    background: var(--primary-background-color);
    color: var(--primary-text-color);
    font-family: var(--ha-font-family-body, Roboto, sans-serif);
  }
  .header {
    position: sticky; top: 0; z-index: 2;
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, #fff);
    border-bottom: var(--app-header-border-bottom, none);
  }
  .toolbar { display: flex; align-items: center; gap: 4px; height: var(--header-height, 56px); padding: 0 8px; }
  .title { flex: 1; font-size: 20px; margin-left: 8px; }
  .account { font: inherit; color: inherit; background: transparent; border: 1px solid currentColor; border-radius: 6px; padding: 4px 6px; }
  .account option { color: var(--primary-text-color); background: var(--card-background-color); }
  .tabs { display: flex; padding: 0 8px; overflow-x: auto; }
  .tabs button {
    font: inherit; font-size: 14px; font-weight: 500; letter-spacing: 0.04em; text-transform: uppercase;
    color: inherit; opacity: 0.75; background: none; border: none; border-bottom: 2px solid transparent;
    padding: 12px 16px; cursor: pointer; white-space: nowrap;
  }
  .tabs button.active { opacity: 1; border-bottom-color: currentColor; }
  .content { max-width: 1100px; margin: 0 auto; padding: 16px; box-sizing: border-box; }
  h2 { font-size: 20px; font-weight: 400; margin: 24px 4px 12px; }
  a.workout { color: var(--primary-color); font-weight: 500; text-decoration: none; }
  a.workout:hover { text-decoration: underline; }
  .sub { color: var(--secondary-text-color); font-size: 13px; font-weight: 400; }
  .soon { color: var(--warning-color, #ffa600); font-weight: 500; }
  .up { color: var(--success-color, #43a047); }
  .down { color: var(--error-color, #db4437); }
  .empty { padding: 32px 16px; text-align: center; color: var(--secondary-text-color); }
  .panel-card, .item, table {
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color);
    border-radius: var(--ha-card-border-radius, 12px);
  }
  .panel-card { padding: 16px; box-sizing: border-box; }

  .overview { display: grid; grid-template-columns: minmax(260px, 380px) 1fr; gap: 16px; }
  .facts dl { display: grid; grid-template-columns: auto 1fr; gap: 10px 24px; margin: 0; }
  .facts dt { color: var(--secondary-text-color); }
  .facts dd { margin: 0; font-weight: 500; }
  .facts p { margin: 16px 0 0; }
  .cats { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; }
  .cat { cursor: pointer; border-radius: var(--ha-card-border-radius, 12px); outline: 2px solid transparent; outline-offset: 2px; }
  .cat:hover { outline-color: var(--divider-color); }
  .cat.selected { outline-color: var(--primary-color); }
  .results-head { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
  .results-head h2 { margin-right: 0; }
  .spacer { flex: 1; }
  table { width: 100%; border-collapse: separate; border-spacing: 0; overflow: hidden; }
  th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--divider-color); vertical-align: top; }
  tr:last-child td { border-bottom: none; }
  th { font-size: 13px; font-weight: 500; color: var(--secondary-text-color); }
  tr.expired td { opacity: 0.5; }
  .lvl { display: flex; align-items: center; gap: 6px; font-size: 16px; font-weight: 500; }
  .lvl ha-icon { --mdc-icon-size: 28px; }
  .lvl.pending { color: var(--secondary-text-color); font-size: 14px; }

  .controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; }
  .controls label { display: flex; align-items: center; gap: 6px; color: var(--secondary-text-color); }
  input, select, .btn {
    font: inherit; color: var(--primary-text-color); background: var(--card-background-color);
    border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; box-sizing: border-box;
  }
  input[type="search"] { flex: 1 1 280px; min-width: 0; font-size: 16px; }
  .btn { cursor: pointer; padding: 8px 14px; }
  .btn:hover { border-color: var(--primary-color); }
  .pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px 12px; margin: 16px 0; }
  .key { display: grid; grid-template-columns: repeat(auto-fill, minmax(68px, 1fr)); gap: 6px; margin-top: 16px; }
  .key-item { text-align: center; padding: 8px 4px 6px; border-radius: 10px; border: 2px solid transparent; }
  .key-item.current { border-color: var(--primary-color); }
  .key-item ha-icon { --mdc-icon-size: 34px; color: var(--primary-text-color); }
  .key-name { font-size: 13px; font-weight: 500; margin-top: 2px; }
  .summary { color: var(--secondary-text-color); margin: 4px 4px 12px; font-size: 14px; }
  .day-title .sub { margin-left: 8px; }
  .year { margin: 20px 4px 8px; font-size: 18px; font-weight: 500; }
  .year span { margin-left: 8px; color: var(--secondary-text-color); font-size: 14px; font-weight: 400; }

  .item { padding: 12px 16px; margin-bottom: 8px; }
  .item-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
  .item-head a.workout { font-size: 16px; }
  .date { color: var(--secondary-text-color); font-size: 13px; white-space: nowrap; }
  .score { margin-top: 4px; }
  .score .up, .score .down { font-size: 13px; margin-left: 4px; }
  .chip { font-size: 12px; border-radius: 10px; padding: 1px 8px; margin-left: 4px; white-space: nowrap; }
  .chip.rx { color: var(--success-color, #43a047); background: rgba(67, 160, 71, 0.15); }
  .chip.scaled { color: var(--secondary-text-color); background: rgba(158, 158, 158, 0.18); }
  .notes { margin-top: 6px; white-space: pre-line; font-style: italic; color: var(--secondary-text-color); }
  details { margin-top: 6px; }
  summary { cursor: pointer; color: var(--secondary-text-color); font-size: 13px; }
  .desc { margin-top: 4px; white-space: pre-line; font-size: 14px; }
  mark { background: rgba(255, 214, 0, 0.45); color: inherit; border-radius: 2px; }

  /* names open records pages; ↗ goes to BTWB */
  .name { min-width: 0; }
  a.ext { color: var(--secondary-text-color); text-decoration: none; margin-left: 6px; font-size: 13px; }
  a.ext:hover { color: var(--primary-color); }
  .workout.plain { font-weight: 500; }
  .badge { font-size: 11px; font-weight: 600; letter-spacing: 0.04em; padding: 1px 7px; border-radius: 10px;
           color: var(--text-primary-color, #fff); background: var(--primary-color); margin-left: 4px; }
  .badge.best { background: var(--warning-color, #ffa600); }
  tr.link { cursor: pointer; }
  tr.link:hover td { background: var(--secondary-background-color, rgba(127, 127, 127, 0.08)); }
  .narrow-only { display: none; }

  /* record page */
  .back { margin-bottom: 8px; }
  .detail-title h1 { font-size: 26px; font-weight: 400; margin: 8px 4px 2px; }
  .detail-title .sub { margin: 0 4px; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; margin-top: 16px; }
  .tile, .rep {
    background: var(--card-background-color, #fff); border: 1px solid var(--divider-color);
    border-radius: var(--ha-card-border-radius, 12px); padding: 14px 16px;
  }
  .tile-label { color: var(--secondary-text-color); font-size: 13px; }
  .tile-value { font-size: 26px; font-weight: 500; margin: 4px 0 2px; }
  .reps { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 8px; }
  .rep { padding: 10px 12px; }
  .rep-value { font-size: 18px; font-weight: 500; margin: 2px 0; }
  .chart { display: block; width: 100%; height: auto; }
  .chart .grid { stroke: var(--divider-color); stroke-width: 1; }
  .chart .axis { fill: var(--secondary-text-color); font-size: 12px; }
  .chart .all { fill: none; stroke: var(--secondary-text-color); stroke-width: 1.5; opacity: 0.45; }
  .chart .steps { fill: none; stroke: var(--primary-color); stroke-width: 2.5; }
  .chart circle { stroke: var(--card-background-color, #fff); stroke-width: 1.5; }
  .chart .dot, .legend .dot { fill: var(--secondary-text-color); background: var(--secondary-text-color); }
  .chart .pr, .legend .pr { fill: var(--primary-color); background: var(--primary-color); }
  .chart .scaled, .legend .scaled { fill: var(--disabled-text-color, #bdbdbd); background: var(--disabled-text-color, #bdbdbd); }
  .legend { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 8px; font-size: 13px; color: var(--secondary-text-color); }
  .legend i { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: middle; }

  @media (max-width: 700px) {
    .content { padding: 12px 8px; }
    .overview { grid-template-columns: 1fr; }
    .wide { display: none; }
    .narrow-only { display: block; }
    th, td { padding: 8px; }
  }
`;

if (!customElements.get("btwb-panel")) {
  customElements.define("btwb-panel", BtwbPanel);
}
