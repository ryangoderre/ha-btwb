// BTWB Fitness Level card for Home Assistant: a gauge through the 10 level
// bands, with the level and its type icon side by side underneath.
// Served and loaded by the btwb integration; use it as
//   type: custom:btwb-level-card
//   entity: sensor.btwb_fitness_level     (or any btwb *_level sensor)
// Options: name (text, or false to hide), icon (false to hide),
// colors (10 colours, levels 0-9 ... 90+), compact (true: smaller text).
// The sidebar panel uses it without an entity, passing level, type and name
// in the config instead (level null = unknown); then it isn't clickable.
// The type icons (btwb:grizzly etc.) come from the optional icon set; see the
// README. Without it the card shows no icon.

const DEFAULT_COLORS = [
  "#e8161b", "#f4511e", "#ff9800", "#ffd600", "#a8d61a",
  "#22c55e", "#14c9b5", "#0ea5e9", "#2f4fe0", "#7c3aed",
];
const TYPES = ["Fox", "Wolf", "Cheetah", "Tiger", "Lion", "Grizzly", "Griffin", "Phoenix", "Dragon"];

// Gauge geometry (SVG units): a half circle around (CX, CY).
const CX = 110, CY = 110, R = 90, WIDTH = 20, GAP = 0.35;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// The point at `value` (0-100) along the arc, at distance r from the centre.
function point(value, r) {
  const a = Math.PI * (value / 100);
  return [CX - r * Math.cos(a), CY - r * Math.sin(a)];
}

function arc(from, to) {
  const [x0, y0] = point(from, R);
  const [x1, y1] = point(to, R);
  return `M ${x0.toFixed(2)} ${y0.toFixed(2)} A ${R} ${R} 0 0 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

function needle(value) {
  const a = Math.PI * (value / 100);
  const [tx, ty] = point(value, R - WIDTH / 2 - 4);
  const nx = Math.sin(a) * 5, ny = -Math.cos(a) * 5; // half the base, across the needle
  return `${tx.toFixed(2)},${ty.toFixed(2)} ${(CX + nx).toFixed(2)},${(CY + ny).toFixed(2)} ${(CX - nx).toFixed(2)},${(CY - ny).toFixed(2)}`;
}

function nextType(level) {
  if (level >= 90) return "Top of the scale";
  const band = Math.floor(level / 10);
  const left = (band + 1) * 10 - level;
  return `${left} level${left === 1 ? "" : "s"} to ${TYPES[band]}`;
}

class BtwbLevelCard extends HTMLElement {
  static getStubConfig() {
    return { entity: "sensor.btwb_fitness_level" };
  }

  setConfig(config) {
    if (!config || (!config.entity && !("level" in config))) {
      throw new Error("Set entity, e.g. sensor.btwb_fitness_level");
    }
    if (config.colors !== undefined && (!Array.isArray(config.colors) || config.colors.length !== 10)) {
      throw new Error("colors must be a list of 10 colours (levels 0-9, 10-19, ... 90+)");
    }
    this._config = config;
    this._key = undefined;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.addEventListener("click", () => this._config.entity && this._moreInfo());
    }
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (!this._config.entity) {
      if (first) this._render();
      return;
    }
    const st = hass.states[this._config.entity];
    const key = st ? `${st.state}|${st.attributes.type}|${st.attributes.friendly_name}` : "";
    if (key !== this._key) {
      this._key = key;
      this._render();
    }
  }

  getCardSize() {
    return 4;
  }

  getGridOptions() {
    return { columns: 6, min_columns: 4 };
  }

  _moreInfo() {
    this.dispatchEvent(new CustomEvent("hass-more-info", {
      detail: { entityId: this._config.entity }, bubbles: true, composed: true,
    }));
  }

  // level, type and default name: from the entity, or from the config.
  _values() {
    const c = this._config;
    if (!c.entity) {
      const level = Number.isInteger(c.level) ? c.level : null;
      return { level, type: c.type || null, name: c.name ?? "" };
    }
    const st = this._hass.states[c.entity];
    if (!st) return null;
    return {
      level: /^\d+$/.test(st.state) ? Number(st.state) : null,
      type: st.attributes.type || null,
      name: (st.attributes.friendly_name || "").replace(/^BTWB /, ""),
    };
  }

  _render() {
    if (!this._config || !this._hass || !this.shadowRoot) return;
    const values = this._values();
    if (!values) {
      this.shadowRoot.innerHTML = `<ha-card><div class="warning">Entity not found: ${esc(this._config.entity)}</div></ha-card>`;
      return;
    }
    const { level, type } = values;
    const colors = this._config.colors || DEFAULT_COLORS;
    const name = this._config.name === false ? null : (this._config.name ?? values.name);
    const showIcon = type && this._config.icon !== false;

    const bands = colors.map((color, i) => {
      const from = i * 10 + (i ? GAP : 0);
      const to = i === 9 ? 100 : (i + 1) * 10 - GAP;
      return `<path d="${arc(from, to)}" stroke="${esc(color)}" />`;
    }).join("");
    const pointer = level === null ? "" : `
      <polygon class="needle" points="${needle(Math.min(level, 100))}" />
      <circle class="needle" cx="${CX}" cy="${CY}" r="8" />`;

    this.shadowRoot.innerHTML = `
      <style>
        ha-card { padding: 16px 16px 14px; text-align: center; height: 100%; box-sizing: border-box;
                  cursor: ${this._config.entity ? "pointer" : "default"}; }
        .name { color: var(--secondary-text-color); font-size: 0.95em; margin-bottom: 4px; }
        svg { display: block; width: 100%; max-width: 260px; margin: 0 auto; }
        svg path { fill: none; stroke-width: ${WIDTH}; }
        .needle { fill: var(--primary-text-color); }
        .value { display: flex; align-items: center; justify-content: center; gap: 10px;
                 margin-top: 6px; color: var(--primary-text-color); }
        .level { font-size: ${this._config.compact ? "2.2em" : "3em"}; font-weight: 500; line-height: 1; }
        .value ha-icon { --mdc-icon-size: ${this._config.compact ? "40px" : "56px"}; color: var(--primary-text-color); }
        .type { font-size: ${this._config.compact ? "1.1em" : "1.3em"}; font-weight: 500; margin-top: 6px; color: var(--primary-text-color); }
        .next { color: var(--secondary-text-color); margin-top: 2px; }
        .warning { padding: 8px; color: var(--error-color); }
      </style>
      <ha-card>
        ${name ? `<div class="name">${esc(name)}</div>` : ""}
        <svg viewBox="0 0 220 ${CY + 10}" role="img" aria-label="${esc(`Level ${level ?? "unknown"}`)}">
          ${bands}${pointer}
        </svg>
        <div class="value">
          <span class="level">${level ?? "–"}</span>
          ${showIcon ? `<ha-icon icon="btwb:${esc(type.toLowerCase())}"></ha-icon>` : ""}
        </div>
        ${type ? `<div class="type">${esc(type)}</div>` : ""}
        ${level !== null ? `<div class="next">${esc(nextType(level))}</div>` : ""}
      </ha-card>`;
  }
}

if (!customElements.get("btwb-level-card")) {
  customElements.define("btwb-level-card", BtwbLevelCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "btwb-level-card",
    name: "BTWB Fitness Level",
    description: "Fitness Level gauge with the level and its type icon side by side.",
    preview: true,
  });
}
