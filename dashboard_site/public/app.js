import {
  projectedSavesFromPts,
  realityCheckTriadHtml,
  chipAdoptionChartSvg,
  clubXgHistoryChartSvg,
  clubXgScatterChartSvg,
  componentStackHtml,
  deltaComboChartSvg,
  fdrTier,
  gwProjectionBarsSvg,
  matchupTier,
  normalizeChip,
  percentBarSvg,
  pickStartingXI,
  summarizeClubXgScatter,
  summarizeScheduleAnomalies,
  trajectoryChartSvg,
  xpHeatClass,
} from "./charts.js";
import {
  SCATTER_COMPONENTS,
  SCATTER_GROUPS,
  computeScatterValue,
  mountExplorerScatter,
  scatterMetricLabel,
} from "./scatter3d.js";
import { helpButton, initHelpDialog, openHelpDialog } from "./help.js";
import {
  DEFAULT_DREAM_BUDGET,
  availableDreamBudgets,
  budgetLabel,
  hasStartPriceActual,
  playerDisplayPrice,
  resolveActualDreamTeam,
  resolveProjectedDreamTeam,
  summarizeDreamBudget,
} from "./dream-team.js";
import {
  formatLiveActualProgress,
  formatMultiSelectSummary,
  formatScheduledFixture,
  matchesMultiSelect,
  selectChronologicalHistory,
  selectComparisonGameweeks,
  selectLiveGameweeks,
  toggleMultiSelectValue,
} from "./explorer-helpers.js";
import { snapshotAge } from "./snapshot.js";
import { table } from "./table.js";
import { searchPlayers } from "./player-search.js";

const main = document.querySelector("#main");
const position = { G: "GKP", D: "DEF", M: "MID", F: "FWD" };
const formatted = new Intl.NumberFormat("en-GB");
const el = (selector, root = document) => root.querySelector(selector);
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const number = (value, digits = 0) => Number.isFinite(value) ? value.toFixed(digits) : "—";
const integer = (value) => Number.isFinite(value) ? formatted.format(value) : "—";
const percent = (value, digits = 1) => Number.isFinite(value) ? `${number(value, digits)}%` : "—";
const signed = (value, digits = 0) => Number.isFinite(value) ? `${value >= 0 ? "+" : ""}${value.toFixed(digits)}` : "—";
const timestamp = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
const stamp = (value) => Number.isFinite(Date.parse(value)) ? timestamp.format(new Date(value)) + " UTC" : "Unavailable";
const option = (value, label = value, selected = false) => `<option value="${escape(value)}"${selected ? " selected" : ""}>${escape(label)}</option>`;
const tile = (label, value, sub = "") => `<div class="tile"><small>${escape(label)}</small><b>${value}</b>${sub ? `<span class="sub">${sub}</span>` : ""}</div>`;
const empty = (message) => `<p class="muted">${escape(message)}</p>`;
const posPill = (pos) => `<span class="pill pos-${escape(pos)}">${escape(position[pos] || pos)}</span>`;
const chipBadge = (name) => {
  const code = normalizeChip(name);
  return code === "—" ? "—" : `<span class="chip-badge chip-${escape(code)}">${escape(code)}</span>`;
};
const moveArrow = (delta) => {
  if (!Number.isFinite(delta) || delta === 0) return `<span class="muted">—</span>`;
  return delta > 0
    ? `<span class="pos-text" title="Up ${integer(delta)}">▲ ${integer(delta)}</span>`
    : `<span class="neg-text" title="Down ${integer(Math.abs(delta))}">▼ ${integer(Math.abs(delta))}</span>`;
};
const statusLabel = { a: "Available", d: "Doubtful", i: "Injured", s: "Suspended", u: "Unavailable", n: "Not eligible" };
const availFlag = (p) => {
  if (!p.status || p.status === "a") return "";
  const pct = p.chance != null ? ` ${p.chance}%` : "";
  return `<span class="pill avail-${escape(p.status)}" title="${escape(p.news || statusLabel[p.status] || p.status)}">${escape((statusLabel[p.status] || p.status).slice(0, 3))}${pct}</span>`;
};

async function request(url, options) {
  const result = await fetch(url, options);
  if (!result.ok) {
    const body = await result.json().catch(() => ({}));
    throw new Error(body.error || `Could not load the dashboard (HTTP ${result.status}).`);
  }
  return result;
}

async function get(url, options) {
  const result = await request(url, options);
  return result.headers.get("Content-Type")?.includes("application/json") ? result.json() : result.text();
}

const MAX_COMPARE = 6;
const shortFixture = (cell) => String(cell?.fixture_label || "—").split(" [")[0];
const COMPONENT_TO_RAW = {
  xpAppearance: "xp_minutes", xpGoals: "xp_goals", xpAssists: "xp_assists",
  xpCs: "xp_clean_sheet", xpConceded: "xp_conceded", xpDefcon: "xp_defcon",
  xpSaves: "xp_saves", xpBonus: "xp_bonus",
};
const uiState = {
  horizonIndex: 0,
  selectedIds: [],
  explorerTab: "overview",
  dreamMode: "pitch",
  dreamPeriod: "actual",
  dreamPriceBasis: "start",
  dreamBudget: DEFAULT_DREAM_BUDGET,
  explorerDreamBudget: DEFAULT_DREAM_BUDGET,
  matchupMode: "overall",
  fdrSort: null,
  lastMatchupHasXg: null,
  clubPanelMode: "split",
  clubSplitPct: 48,
  clubScatterWindow: "season",
  clubScatterVenue: "all",
  clubScatterDiagonal: true,
  selectedClubId: null,
  clubVenueFilter: "all",
  clubHistoryWindow: 10,
  clubShareMetric: "xgi",
  clubShareWindow: "season",
  clubShareShowAll: false,
  scrollToDetails: false,
};
const playerCatalog = new Map();
let activeViewSync = null;
let railObserver;
let currentPage = "my-season";
let currentHelpContext = {};

function indexPlayers(players) {
  for (const p of players ?? []) {
    if (p?.id != null) playerCatalog.set(p.id, p);
  }
}

function getCompareDock() {
  let dock = document.getElementById("compare-dock");
  if (!dock) {
    dock = document.createElement("aside");
    dock.id = "compare-dock";
    dock.className = "compare-dock";
    dock.setAttribute("aria-label", "Player comparison tray");
    dock.hidden = true;
    dock.addEventListener("click", (event) => {
      const removeBtn = event.target.closest("[data-dock-remove]");
      if (removeBtn) {
        const id = Number(removeBtn.dataset.dockRemove);
        uiState.selectedIds = uiState.selectedIds.filter((x) => x !== id);
        syncCompareDock();
        activeViewSync?.();
        return;
      }
      if (event.target.closest("[data-dock-clear]")) {
        uiState.selectedIds = [];
        syncCompareDock();
        activeViewSync?.();
        return;
      }
      if (event.target.closest("[data-dock-go]")) {
        if (currentPage === "explorer" && uiState.explorerTab === "details") {
          uiState.explorerTab = "overview";
          activeViewSync?.();
          el("#workspace-card")?.scrollIntoView({ block: "start" });
        } else openCompareDetails();
      }
    });
    dock.innerHTML = '<span id="compare-limit" role="alert"></span><div class="dock-content"></div>';
    document.body.appendChild(dock);
  }
  return dock;
}

function syncCompareDock() {
  const dock = getCompareDock();
  const count = uiState.selectedIds.length;
  const onDetails = currentPage === "explorer" && uiState.explorerTab === "details";
  if (count < MAX_COMPARE) el("#compare-limit", dock).textContent = "";
  if (count === 0) {
    dock.hidden = true;
    return;
  }
  const chips = uiState.selectedIds.map((id) => {
    const p = playerCatalog.get(id);
    const name = p?.name ?? `#${id}`;
    const pos = p?.pos ? posPill(p.pos) : "";
    return `<span class="player-chip">${pos}<span>${escape(name)}</span><button type="button" data-dock-remove="${id}" aria-label="Remove ${escape(name)}">×</button></span>`;
  }).join("");
  const ctaLabel = onDetails ? "Back to Overview" : count === 1 ? "View Details →" : `Compare (${count}) →`;
  el(".dock-content", dock).innerHTML = `<span class="compare-dock-label">${count}/${MAX_COMPARE}</span>
    <div class="compare-dock-chips">${chips}</div>
    <div class="compare-dock-actions">
      <button type="button" class="chip-clear" data-dock-clear>Clear</button>
      <button type="button" class="primary" data-dock-go>${ctaLabel}</button>
    </div>`;
  dock.hidden = false;
}

function scrollToWorkspaceDetails(card) {
  if (!card) return;
  uiState.scrollToDetails = false;
  card.classList.remove("is-animating");
  void card.offsetWidth;
  card.classList.add("is-animating");
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  window.requestAnimationFrame(() => {
    card.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
  });
}

function inspectPlayerDetails(playerId) {
  uiState.selectedIds = [Number(playerId)];
  uiState.explorerTab = "details";
  uiState.scrollToDetails = true;
  if (currentPage === "explorer") {
    activeViewSync?.();
  } else {
    location.hash = "#explorer";
  }
}

function openCompareDetails() {
  if (!uiState.selectedIds.length) return;
  uiState.explorerTab = "details";
  uiState.scrollToDetails = true;
  if (currentPage === "explorer") {
    activeViewSync?.();
  } else {
    location.hash = "#explorer";
  }
}

function message(target, error) {
  target.classList.toggle("error", Boolean(error));
  target.textContent = error?.message ?? "";
}

function buildChipInventoryHtml(chips, nextGameweek) {
  const defs = [["wildcard", "WC"], ["bboost", "BB"], ["freehit", "FH"], ["3xc", "TC"]];
  const renderSet = (label, minGw, maxGw) => `<div class="chip-set"><h3>${label}</h3><div class="chip-pills">${
    defs.map(([name, code]) => {
      const hit = chips.find((c) => c.name === name && c.event >= minGw && c.event <= maxGw);
      if (hit) return `<span class="inv-pill inv-used">${code} · GW${hit.event}</span>`;
      const state = nextGameweek == null ? "Status unavailable"
        : nextGameweek > maxGw ? "Expired" : nextGameweek < minGw || (code === "FH" && nextGameweek === 1) ? "Upcoming" : "Ready";
      return `<span class="inv-pill ${state === "Ready" ? "inv-avail" : "inv-used"}">${code} · ${state}</span>`;
    }).join("")
  }</div></div>`;
  return `<div class="chip-inv">${renderSet("First half (GW1–19)", 1, 19)}${renderSet("Second half (GW20–38)", 20, 38)}</div>`;
}

function mySeason(root) {
  root.innerHTML = `<div class="season-intro">
    <svg class="hero-ascent" aria-hidden="true" viewBox="0 0 560 440" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <radialGradient id="ha-glow" cx="62%" cy="38%" r="54%">
          <stop stop-color="#60e5b2" stop-opacity=".15"/>
          <stop offset=".48" stop-color="#68b6ff" stop-opacity=".14"/>
          <stop offset="1" stop-color="#000" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="ha-line" x1="177" y1="292.8" x2="396.7" y2="135.8" gradientUnits="userSpaceOnUse">
          <stop stop-color="#68b6ff"/>
          <stop offset=".55" stop-color="#7fd5ff"/>
          <stop offset="1" stop-color="#60e5b2"/>
        </linearGradient>
        <linearGradient id="ha-fan" x1="177" y1="0" x2="396.7" y2="0" gradientUnits="userSpaceOnUse">
          <stop stop-color="#a8ccf5" stop-opacity=".34"/>
          <stop offset=".65" stop-color="#7fbdf7" stop-opacity=".18"/>
          <stop offset="1" stop-color="#60e5b2" stop-opacity=".08"/>
        </linearGradient>
        <linearGradient id="ha-floor" x1="110" y1="357" x2="462" y2="340" gradientUnits="userSpaceOnUse">
          <stop stop-color="#142336" stop-opacity=".38"/>
          <stop offset=".5" stop-color="#122b29" stop-opacity=".28"/>
          <stop offset="1" stop-color="#0e1b2d" stop-opacity=".32"/>
        </linearGradient>
      </defs>
      <ellipse cx="290" cy="222" rx="255" ry="198" fill="url(#ha-glow)"/>
      <polygon points="256.7,296.4 461.8,339.7 315.3,400.3 110.2,357" fill="url(#ha-floor)"/>
      <g stroke="#8fb6e8" stroke-opacity=".15" stroke-width="1">
        <line x1="256.7" y1="296.4" x2="110.2" y2="357"/>
        <line x1="256.7" y1="296.4" x2="461.8" y2="339.7"/>
        <line x1="307.9" y1="307.2" x2="161.5" y2="367.9"/>
        <line x1="220.1" y1="311.6" x2="425.2" y2="354.9"/>
        <line x1="359.2" y1="318.1" x2="212.8" y2="378.7"/>
        <line x1="183.5" y1="326.7" x2="388.5" y2="370"/>
        <line x1="410.5" y1="328.9" x2="264.1" y2="389.5"/>
        <line x1="146.8" y1="341.9" x2="351.9" y2="385.2"/>
        <line x1="461.8" y1="339.7" x2="315.3" y2="400.3"/>
        <line x1="110.2" y1="357" x2="315.3" y2="400.3"/>
      </g>
      <g stroke="#60e5b2" stroke-opacity=".19" stroke-width="1.15" fill="none">
        <polygon points="320.9,355.7 315.3,357.6 308.7,359.1 301.2,360.2 293.1,360.9 284.7,361 276.3,360.7 268.4,359.9 261.1,358.7 254.8,357 249.7,355.1 245.9,352.9 243.7,350.5 243.2,348 244.3,345.5 246.9,343.2 251.1,341 256.7,339.1 263.3,337.6 270.8,336.5 278.9,335.9 287.3,335.7 295.7,336 303.6,336.8 310.9,338.1 317.2,339.7 322.3,341.7 326.1,343.9 328.3,346.3 328.8,348.8 327.7,351.2 325.1,353.6"/>
        <line x1="359.2" y1="318.1" x2="212.8" y2="378.7"/>
        <polyline points="221.5,311 260.5,319.2 184.4,350.7 145.4,342.5"/>
        <polyline points="426.6,354.2 387.6,346 311.5,377.5 350.5,385.8"/>
      </g>
      <g stroke="#ababb3" stroke-opacity=".68" stroke-width="1.35">
        <line x1="256.7" y1="296.4" x2="461.8" y2="339.7"/>
        <line x1="256.7" y1="296.4" x2="256.7" y2="55.7"/>
        <line x1="256.7" y1="296.4" x2="110.2" y2="357"/>
      </g>
      <g fill="#c9ced8">
        <circle cx="256.7" cy="296.4" r="2.2"/><circle cx="307.9" cy="307.2" r="2.2"/><circle cx="359.2" cy="318.1" r="2.2"/><circle cx="410.5" cy="328.9" r="2.2"/><circle cx="461.8" cy="339.7" r="2.2"/>
        <circle cx="256.7" cy="236.2" r="2.2"/><circle cx="256.7" cy="176.1" r="2.2"/><circle cx="256.7" cy="115.9" r="2.2"/><circle cx="256.7" cy="55.7" r="2.2"/>
        <circle cx="220.1" cy="311.6" r="2.2"/><circle cx="183.5" cy="326.7" r="2.2"/><circle cx="146.8" cy="341.9" r="2.2"/><circle cx="110.2" cy="357" r="2.2"/>
      </g>
      <g stroke="url(#ha-fan)" stroke-width="1.05" fill="none">
        <path d="M177 292.8 Q284 282 396.7 298.4"/>
        <path d="M177 292.8 Q284 270 396.7 270.7"/>
        <path d="M177 292.8 Q284 256 396.7 244.2"/>
        <path d="M177 292.8 Q284 242 396.7 217.7"/>
        <path d="M177 292.8 Q284 228 396.7 191.2"/>
        <path d="M177 292.8 Q284 214 396.7 169.6"/>
        <path d="M177 292.8 Q284 202 396.7 150.3"/>
      </g>
      <g stroke-dasharray="2 4" stroke-width="1">
        <line x1="301" y1="208" x2="301" y2="371.7" stroke="#ff8078" stroke-opacity=".26"/>
        <line x1="223.9" y1="210.7" x2="223.9" y2="360" stroke="#60e5b2" stroke-opacity=".26"/>
        <line x1="344.6" y1="168.4" x2="344.6" y2="356.2" stroke="#68b6ff" stroke-opacity=".28"/>
        <line x1="396.7" y1="135.8" x2="396.7" y2="352.5" stroke="#60e5b2" stroke-opacity=".34"/>
        <line x1="274.9" y1="190.6" x2="274.9" y2="354.3" stroke="#68b6ff" stroke-opacity=".28"/>
        <line x1="405.5" y1="164.3" x2="405.5" y2="342.5" stroke="#ff8078" stroke-opacity=".24"/>
        <line x1="344.3" y1="180.7" x2="344.3" y2="339.6" stroke="#60e5b2" stroke-opacity=".26"/>
        <line x1="320" y1="156.8" x2="320" y2="325.3" stroke="#68b6ff" stroke-opacity=".26"/>
        <line x1="279.8" y1="186.6" x2="279.8" y2="321.4" stroke="#60e5b2" stroke-opacity=".26"/>
      </g>
      <path d="M177 292.8 C222 260, 246 238, 257.6 231.7 C292 212, 314 190, 327.9 178 C352 158, 376 146, 396.7 135.8" stroke="url(#ha-line)" stroke-width="2.9" stroke-linecap="round"/>
      <g>
        <circle cx="320.6" cy="237.2" r="5.2" fill="#ff8078" stroke="#151922" stroke-width="1.25"/>
        <circle cx="301" cy="208" r="6" fill="#ff8078" stroke="#151922" stroke-width="1.25"/><circle cx="301" cy="208" r="9" fill="none" stroke="#ffba65" stroke-width="1.6"/>
        <circle cx="276.4" cy="230.8" r="5.4" fill="#68b6ff" stroke="#151922" stroke-width="1.25"/>
        <circle cx="240" cy="259.4" r="5" fill="#60e5b2" stroke="#151922" stroke-width="1.25"/>
        <circle cx="223.9" cy="210.7" r="6" fill="#60e5b2" stroke="#151922" stroke-width="1.25"/><circle cx="223.9" cy="210.7" r="9" fill="none" stroke="#ffba65" stroke-width="1.6"/>
        <circle cx="344.6" cy="168.4" r="6.5" fill="#68b6ff" stroke="#151922" stroke-width="1.25"/><circle cx="344.6" cy="168.4" r="9.5" fill="none" stroke="#ffba65" stroke-width="1.6"/>
        <circle cx="288.4" cy="233.7" r="5.2" fill="#ff8078" stroke="#151922" stroke-width="1.25"/>
        <circle cx="274.9" cy="190.6" r="6.2" fill="#68b6ff" stroke="#64ddd9" stroke-width="1.25"/><circle cx="274.9" cy="190.6" r="9.2" fill="none" stroke="#64ddd9" stroke-width="1.6"/>
        <circle cx="174.1" cy="282.7" r="4.8" fill="#68b6ff" stroke="#151922" stroke-width="1.25"/>
        <circle cx="224.5" cy="287.2" r="4.6" fill="#ffba65" stroke="#151922" stroke-width="1.25"/>
        <circle cx="405.5" cy="164.3" r="5.6" fill="#ff8078" stroke="#151922" stroke-width="1.25"/>
        <circle cx="344.3" cy="180.7" r="5.8" fill="#60e5b2" stroke="#151922" stroke-width="1.25"/>
        <circle cx="194.9" cy="238.7" r="5.2" fill="#60e5b2" stroke="#151922" stroke-width="1.25"/>
        <circle cx="320" cy="156.8" r="5.6" fill="#68b6ff" stroke="#151922" stroke-width="1.25"/>
        <circle cx="249.1" cy="238.7" r="5" fill="#ffba65" stroke="#151922" stroke-width="1.25"/>
        <circle cx="279.8" cy="186.6" r="5.5" fill="#60e5b2" stroke="#151922" stroke-width="1.25"/>
        <circle cx="334.9" cy="229.1" r="4.6" fill="#ff8078" stroke="#151922" stroke-width="1.25"/>
        <circle cx="255.8" cy="260.3" r="4.4" fill="#ffba65" stroke="#151922" stroke-width="1.25"/>
        <circle cx="177" cy="292.8" r="10" fill="#68b6ff" fill-opacity=".18"/><circle cx="177" cy="292.8" r="4.8" fill="#68b6ff"/><circle cx="177" cy="292.8" r="2" fill="#f5faff"/>
        <circle cx="396.7" cy="135.8" r="20" fill="#60e5b2" fill-opacity=".16"/><circle cx="396.7" cy="135.8" r="11" fill="none" stroke="#60e5b2" stroke-opacity=".55" stroke-width="1.3"/><circle cx="396.7" cy="135.8" r="6.5" fill="#60e5b2" stroke="#061914" stroke-width="1.25"/>
      </g>
      <g fill="#aeb6c4" font-size="12" font-weight="600" text-anchor="middle">
        <text x="256.7" y="38">xP / GW</text>
        <text x="466" y="362">Price (£m)</text>
        <text x="110" y="382">Ownership (%)</text>
      </g>
      <rect x="352" y="92" width="90" height="24" rx="12" fill="#10251f" stroke="#60e5b2" stroke-opacity=".45"/>
      <text x="397" y="108" text-anchor="middle" fill="#60e5b2" font-size="12" font-weight="600">+8.4 xP ▲</text>
    </svg>
    <h1>My Season</h1>
    <p class="season-summary">Track your points, rank and mini-league rivals.</p>
    <section class="card season-entry" aria-labelledby="team-id-heading">
      <h2 id="team-id-heading">Load your FPL team</h2>
      <form class="row">
        <label for="team-id">FPL Team ID<input id="team-id" required name="entry" maxlength="10" inputmode="numeric"
          pattern="[1-9][0-9]{0,9}" autocomplete="off"></label>
        <button class="primary" type="submit">Load My Season</button>
      </form>
      <p class="notice" role="status"></p>
      <details class="team-id-guide">
        <summary>Where do I find my Team ID?</summary>
        <ol>
          <li>Sign in to <a href="https://fantasy.premierleague.com/" target="_blank" rel="noopener noreferrer">Fantasy Premier League (opens in a new tab)</a> in a web browser.</li>
          <li>Open <strong>Pick Team → Gameweek History</strong>, or open your latest Gameweek from <strong>Points</strong>.</li>
          <li>Copy the number after <code>/entry/</code> in the address bar. In <code>/entry/1234567/event/16</code>, use <strong>1234567</strong>.</li>
        </ol>
      </details>
      <a class="browse-players" href="#explorer">Explore players without a Team ID</a>
    </section></div><div class="results"></div>`;
  const form = el("form", root);
  const results = el(".results", root);

  async function loadEntry(id) {
    const button = el("button", form);
    const status = el(".notice", root);
    button.disabled = true;
    message(status);
    status.textContent = "Loading Official FPL…";
    results.innerHTML = "";
    try {
      const [profile, history, snapshot] = await Promise.all([
        get(`/api/entry/${id}`), get(`/api/entry/${id}/history`), get("/projections.json"),
      ]);
      const weeks = history.current ?? [];
      const chips = history.chips ?? [];
      const chipByGw = new Map(chips.map((c) => [c.event, c.name]));
      const globalGws = snapshot.meta.global_gameweeks ?? {};
      const leagueList = (profile.leagues?.classic ?? []).filter((l) => l.league_type === "x");
      const managerName = [profile.player_first_name, profile.player_last_name].filter(Boolean).join(" ");

      let cumDelta = 0;
      const enriched = weeks.map((gw, i) => {
        const prev = i > 0 ? weeks[i - 1] : null;
        const avg = globalGws[gw.event]?.average_entry_score;
        const hits = gw.event_transfers_cost ?? 0;
        const net = gw.points - hits;
        const delta = Number.isFinite(avg) ? net - avg : null;
        if (delta != null) cumDelta += delta;
        const rankDelta = prev && Number.isFinite(prev.overall_rank) && Number.isFinite(gw.overall_rank)
          ? prev.overall_rank - gw.overall_rank : null;
        return {
          gw: gw.event, gross: gw.points, hits, net, avg, delta, cumDelta,
          total: gw.total_points, overallRank: gw.overall_rank, gwRank: gw.rank,
          rankDelta, bench: gw.points_on_bench ?? 0,
          value: gw.value != null ? gw.value / 10 : null,
          bank: gw.bank != null ? gw.bank / 10 : null,
          chip: chipByGw.get(gw.event) ?? null,
        };
      });

      const latest = enriched.at(-1);
      const totalHits = enriched.reduce((sum, w) => sum + w.hits, 0);
      const totalBench = enriched.reduce((sum, w) => sum + w.bench, 0);
      const rankedCount = latest ? globalGws[latest.gw]?.ranked_count : null;
      const topPct = latest?.overallRank && rankedCount ? ((latest.overallRank / rankedCount) * 100) : null;
      const deltaWeeks = enriched.filter((w) => w.delta != null);
      const chipWeeks = deltaWeeks.filter((w) => w.chip);
      const regularWeeks = deltaWeeks.filter((w) => !w.chip);
      const chipDelta = chipWeeks.reduce((sum, w) => sum + w.delta, 0);
      const regularDelta = regularWeeks.reduce((sum, w) => sum + w.delta, 0);
      const chipSwing = chipWeeks.length && regularWeeks.length
        ? chipDelta - (regularDelta / regularWeeks.length) * chipWeeks.length : null;
      const bestGw = enriched.length ? enriched.reduce((a, b) => (b.net > a.net ? b : a)) : null;
      const worstGw = enriched.length ? enriched.reduce((a, b) => (b.net < a.net ? b : a)) : null;

      let metric = "rank";
      let logScale = true;
      const rivals = [];
      let leaderGapText = "Select a mini-league for gap";

      results.innerHTML = `
        <section class="card">
          <div class="title-row">
            <div><h2>${escape(profile.name || `Entry ${id}`)}</h2>${managerName ? `<small>${escape(managerName)}</small>` : ""}</div>
            ${latest?.value != null ? `<small>Value £${number(latest.value, 1)}m · Bank £${number(latest.bank, 1)}m</small>` : ""}
          </div>
          <div class="tiles">
            ${tile("Overall Rank", integer(latest?.overallRank ?? profile.summary_overall_rank),
              `${latest?.rankDelta != null ? moveArrow(latest.rankDelta) : ""}${topPct != null ? ` · Top ${topPct.toFixed(topPct < 1 ? 2 : 1)}%` : ""}`)}
            ${tile("Cumulative Points", integer(latest?.total ?? profile.summary_overall_points), `<span id="leader-gap">${escape(leaderGapText)}</span>`)}
            ${tile("Latest GW", latest ? `${latest.net} pts` : "—", latest ? `GW${latest.gw}${latest.delta != null ? ` (${signed(latest.delta)} vs avg)` : ""}` : "")}
            ${tile("Hits & Bench Drag", `-${integer(totalHits)} pts`, `${integer(totalBench)} pts on bench`)}
            ${tile("Chip Swing", chipSwing == null ? "—" : `${signed(chipSwing, 1)} pts`, chipWeeks.length ? `Chip-week Δ vs FPL avg ${signed(chipDelta)} pts` : "")}
            ${tile("Best / worst GW", bestGw && worstGw ? `GW${bestGw.gw} / GW${worstGw.gw}` : "—", bestGw && worstGw ? `${bestGw.net} / ${worstGw.net} net pts` : "")}
          </div>
        </section>
        <section class="card">
          <div class="title-row">
            <h2>Season Trajectory</h2>
            <div class="row-center">
              <div class="seg" role="group" aria-label="Trajectory metric">
                <button type="button" data-metric="rank" class="active">Overall Rank</button>
                <button type="button" data-metric="total">Cumulative Pts</button>
                <button type="button" data-metric="gw">GW Points</button>
              </div>
              <label class="check" id="log-wrap"><input type="checkbox" id="log-scale" checked>Log scale</label>
            </div>
          </div>
          <div id="traj-chart"></div>
          <div id="rival-legend" class="legend-row"></div>
        </section>
        <section class="card">
          <h2>Weekly &amp; Cumulative Δ vs FPL Average</h2>
          <p class="muted">Green/red bars show weekly net points relative to global average; blue line tracks cumulative delta.</p>
          ${deltaComboChartSvg({ weeks: deltaWeeks, chips })}
        </section>
        <section class="card">
          <h2>Chip Inventory &amp; Field Timing</h2>
          <p class="muted">Your chips and when the field plays theirs. ${helpButton("my-season-chips", "Chip Swing and Net Points")}</p>
          ${buildChipInventoryHtml(chips, snapshot.meta.planning_gw_ids?.[0] ?? (latest?.gw === 38 ? 39 : null))}
          ${chipAdoptionChartSvg({ globalWeeks: globalGws, userChips: chips })}
          <div class="legend-row">
            <span class="legend-item"><i class="legend-dot dot-purple"></i>BB</span>
            <span class="legend-item"><i class="legend-dot dot-amber"></i>TC</span>
            <span class="legend-item"><i class="legend-dot dot-blue"></i>WC</span>
            <span class="legend-item"><i class="legend-dot dot-emerald"></i>FH</span>
            <span class="legend-item">Dashed lines = your chip weeks</span>
          </div>
        </section>
        <section class="card"><h2>Gameweek Attribution</h2>${enriched.length ? table(
          ["GW", "Net", "Gross", "Hits", "FPL Avg", "Δ vs Avg", "Overall Rank", "GW Rank", "Move", "Chip", "Bench", "Value", "Bank"],
          enriched.slice().reverse().map((w) => [
            w.gw, `<b>${w.net}</b>`, w.gross, w.hits ? `<span class="neg-text">-${w.hits}</span>` : "0",
            integer(w.avg),
            w.delta != null ? `<span class="${w.delta >= 0 ? "pos-text" : "neg-text"}">${signed(w.delta)}</span>` : "—",
            integer(w.overallRank), integer(w.gwRank), moveArrow(w.rankDelta), chipBadge(w.chip),
            w.bench, w.value != null ? `£${w.value.toFixed(1)}m` : "—", w.bank != null ? `£${w.bank.toFixed(1)}m` : "—",
          ]),
        ) : empty("No completed Gameweeks.")}</section>
        ${leagueList.length ? `<section class="card">
          <div class="title-row"><h2>Classic Mini-Leagues</h2><small>Compare up to 3 rivals on the Trajectory chart</small></div>
          <label>League<select id="league"><option value="">Select a league</option>${leagueList.map((l) => option(l.id, `${l.name}${l.entry_rank ? ` (#${integer(l.entry_rank)})` : ""}`)).join("")}</select></label>
          <div id="standings" class="notice"></div>
        </section>` : ""}`;

      function drawTrajectory() {
        const key = metric === "rank" ? "overallRank" : metric === "total" ? "total" : "net";
        const series = [
          { name: profile.name || `Entry ${id}`, chips, points: enriched.map((w) => ({ gw: w.gw, value: w[key] })) },
          ...rivals.map((r) => ({
            name: r.name,
            chips: r.chips,
            points: r.history.map((hw) => ({
              gw: hw.event,
              value: metric === "rank" ? hw.overall_rank : metric === "total" ? hw.total_points : (hw.points - (hw.event_transfers_cost ?? 0)),
            })),
          })),
        ];
        const chartWeeks = [...new Set(series.flatMap((s) => s.points.map((point) => point.gw)))].sort((a, b) => a - b);
        el("#traj-chart", results).innerHTML = trajectoryChartSvg({ weeks: chartWeeks, series, metric, logScale });
        el("#log-wrap", results).hidden = metric !== "rank";
        const legendClasses = ["dot-blue", "dot-purple", "dot-emerald", "dot-amber"];
        el("#rival-legend", results).innerHTML = series.map((s, idx) =>
          `<span class="legend-item"><i class="legend-dot ${legendClasses[idx % legendClasses.length]}"></i>${escape(s.name)}</span>`).join("");
      }

      results.querySelectorAll("[data-metric]").forEach((btn) => {
        btn.addEventListener("click", () => {
          metric = btn.dataset.metric;
          results.querySelectorAll("[data-metric]").forEach((b) => b.classList.toggle("active", b === btn));
          drawTrajectory();
        });
      });
      el("#log-scale", results).addEventListener("change", (event) => {
        logScale = event.target.checked;
        drawTrajectory();
      });

      el("#league", results)?.addEventListener("change", async (event) => {
        const league = event.target.value;
        const standings = el("#standings", results);
        standings.textContent = league ? "Loading standings…" : "";
        el("#leader-gap", results).textContent = league ? "League gap unavailable" : "Select a mini-league for gap";
        if (!league) return;
        try {
          const data = await get(`/api/league/${league}`);
          if (event.target.value !== league) return;
          const rows = data.standings?.results ?? [];
          const leaderPts = rows[0]?.total;
          const myRow = rows.find((m) => Number(m.entry) === Number(id));
          if (Number.isFinite(myRow?.total) && Number.isFinite(leaderPts)) {
            const gap = leaderPts - myRow.total;
            el("#leader-gap", results).textContent = gap === 0 ? "Leading league" : `${integer(gap)} pts behind leader`;
          }
          standings.innerHTML = rows.length ? table(
            ["Rank", "Move", "Entry", "Manager", "GW Pts", "Total", "Gap", "Overlay"],
            rows.map((m) => {
              const isSelf = Number(m.entry) === Number(id);
              const move = Number.isFinite(m.last_rank) && m.last_rank > 0 ? m.last_rank - m.rank : null;
              const gap = Number.isFinite(leaderPts) ? leaderPts - m.total : null;
              const active = rivals.some((r) => r.id === m.entry);
              return {
                cls: isSelf ? "highlight-row" : "",
                cells: [
                  integer(m.rank), moveArrow(move), escape(m.entry_name), escape(m.player_name),
                  integer(m.event_total), `<b>${integer(m.total)}</b>`,
                  gap === 0 ? "Leader" : `-${integer(gap)}`,
                  isSelf ? `<small>You</small>` : `<button type="button" data-rival="${m.entry}" data-rname="${escape(m.entry_name)}" aria-pressed="${active}">${active ? "Hide" : "Compare"}</button>`,
                ],
              };
            }),
          ) : empty("No standings available.");
        } catch (error) {
          if (event.target.value === league) message(standings, error);
        }
      });

      el("#standings", results)?.addEventListener("click", async (event) => {
        const btn = event.target.closest("[data-rival]");
        if (!btn) return;
        const rivalId = Number(btn.dataset.rival);
        const existing = rivals.findIndex((r) => r.id === rivalId);
        if (existing >= 0) {
          rivals.splice(existing, 1);
          btn.setAttribute("aria-pressed", "false");
          btn.textContent = "Compare";
          drawTrajectory();
          return;
        }
        if (rivals.length >= 3) return;
        btn.disabled = true;
        try {
          const hist = await get(`/api/entry/${rivalId}/history`);
          rivals.push({ id: rivalId, name: btn.dataset.rname, history: hist.current ?? [], chips: hist.chips ?? [] });
          btn.setAttribute("aria-pressed", "true");
          btn.textContent = "Hide";
          drawTrajectory();
        } catch {
          btn.textContent = "Error";
        } finally {
          btn.disabled = false;
        }
      });

      drawTrajectory();
      message(status);
    } catch (error) {
      message(status, error);
    } finally {
      button.disabled = false;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void loadEntry(Number(new FormData(form).get("entry")));
  });
}

const components = {
  xp_minutes: "Appearance", xp_goals: "Goals", xp_assists: "Assists", xp_clean_sheet: "Clean sheets",
  xp_conceded: "Conceded", xp_defcon: "DefCon", xp_saves: "Saves", xp_bonus: "Bonus",
};
const historyMetrics = { total_points: "Points", minutes: "Minutes", ...components, other_points: "Other points" };
const fixtureHistory = (player) => player.fixture_history ?? player.recent_history ?? [];

function sumFixtureMetric(fixtures, key) {
  return fixtures.length && fixtures.every((row) => Number.isFinite(row[key]))
    ? fixtures.reduce((sum, row) => sum + row[key], 0) : null;
}

function totals(player, weeks) {
  const cells = weeks.map((week) => player.weeks[week]);
  const sum = (key) => cells.length && cells.every((cell) => Number.isFinite(cell?.[key]))
    ? cells.reduce((total, cell) => total + cell[key], 0) : null;
  const xp = sum("total_xp");
  const minutes = sum("xmins");
  const xpGoals = sum("xp_goals");
  const xpAssists = sum("xp_assists");
  const xpCs = sum("xp_clean_sheet");
  const xpDefcon = sum("xp_defcon");
  const xpSaves = sum("xp_saves");
  const xpConceded = sum("xp_conceded");
  const xpBonus = sum("xp_bonus");
  const xpGi = xpGoals != null && xpAssists != null ? xpGoals + xpAssists : null;
  const xpDefNet = [xpCs, xpDefcon, xpSaves, xpConceded].every(Number.isFinite)
    ? xpCs + xpDefcon + xpSaves + xpConceded : null;
  const perGameweek = xp === null ? null : xp / weeks.length;
  const value = perGameweek != null && player.price > 0 ? perGameweek / player.price : null;
  return {
    xp, perGameweek, value,
    minutes: minutes === null ? null : minutes / weeks.length,
    rate: xp !== null && minutes > 0 ? xp / (minutes / 90) : null,
    xpGoals, xpAssists, xpGi, xpCs, xpDefcon, xpSaves, xpConceded, xpDefNet, xpBonus, xpAppearance: sum("xp_minutes"),
  };
}

function fixturePills(player, weeks, count = 4) {
  return weeks.slice(0, count).map((gw) => {
    const cell = player.weeks[gw];
    if (!cell) return `<span class="fdr-pill fdr-mid">—</span>`;
    const tier = fdrTier(cell.difficulty);
    const label = String(cell.fixture_label || "—").split(" [")[0];
    return `<span class="fdr-pill ${tier.cls}" title="GW${gw} FDR ${tier.label} · ${number(cell.total_xp, 1)} xP">${escape(label)}</span>`;
  }).join("");
}

function snapshotHorizons(data) {
  const { meta } = data;
  const allWeeks = meta.unfinished_gameweeks ?? [];
  const singleWeeks = allWeeks.slice(0, 10).map((week) => [week, week]);
  const firstSavedWeek = singleWeeks[0]?.[0];
  const lastSavedWeek = singleWeeks.slice(1).findLast(([week]) => data.dream_teams?.[`${firstSavedWeek}-${week}`])?.[0];
  return meta.dream_team_horizons ??
    (lastSavedWeek === undefined ? singleWeeks : [[firstSavedWeek, lastSavedWeek], ...singleWeeks]);
}

function horizonWeeks(allWeeks, horizons, index) {
  const window = horizons[index] ?? horizons[0];
  return window ? allWeeks.filter((week) => week >= window[0] && week <= window[1]) : allWeeks.slice(0, 10);
}

function compareValues(rows, key, dir, getter = null) {
  return [...rows].sort((a, b) => {
    const va = getter ? getter(a) : a[key];
    const vb = getter ? getter(b) : b[key];
    if (va == null || vb == null) return Number(va == null) - Number(vb == null);
    if (typeof va === "string" || typeof vb === "string") return dir * String(va).localeCompare(String(vb));
    if (!Number.isFinite(va) || !Number.isFinite(vb)) return Number(!Number.isFinite(va)) - Number(!Number.isFinite(vb));
    return dir * (va - vb);
  });
}

function toggleComparePlayer(id) {
  const idx = uiState.selectedIds.indexOf(id);
  if (idx >= 0) {
    uiState.selectedIds.splice(idx, 1);
  } else {
    if (uiState.selectedIds.length >= MAX_COMPARE) {
      const limit = el("#compare-limit");
      if (limit) limit.textContent = "Six players selected. Remove one before adding another.";
      return;
    }
    uiState.selectedIds.push(id);
  }
  syncCompareDock();
}

function mountSnapshotAge(root, meta) {
  const ageNote = el("#snapshot-age", root);
  if (!ageNote) return;
  function showAge() {
    const { label, overdue } = snapshotAge(meta.projection_generated_at);
    ageNote.classList.toggle("error", overdue);
    ageNote.textContent = overdue ? `Refresh overdue · ${label}. Reload to check for new projections.` : label;
  }
  showAge();
  const ageTimer = window.setInterval(() => {
    if (root.isConnected) showAge();
    else window.clearInterval(ageTimer);
  }, 60_000);
}

async function dreamTeam(root) {
  const snapshot = await request("/projections.json");
  const data = await snapshot.json();
  const { players, meta } = data;
  indexPlayers(players);
  const horizons = snapshotHorizons(data);
  const budgets = availableDreamBudgets(data);
  const hasStart = hasStartPriceActual(data);
  if (!budgets.includes(uiState.dreamBudget)) uiState.dreamBudget = budgets.includes(DEFAULT_DREAM_BUDGET) ? DEFAULT_DREAM_BUDGET : budgets[0];
  const projectedPeriods = new Map(horizons.map(([start, end]) => [`${start}-${end}`, [start, end]]));
  if (uiState.dreamPeriod !== "actual" && !projectedPeriods.has(uiState.dreamPeriod)) {
    uiState.dreamPeriod = "actual";
  }
  const lookup = new Map(players.map((p) => [p.id, p]));
  currentHelpContext = { model: meta.default_model };

  root.innerHTML = `<h1>Dream Team</h1>
    <p class="muted"><span id="dream-description"></span> ${helpButton("dream-team", "Dream Team")}</p>
    <p class="notice" id="snapshot-age"></p>
    <section class="card">
      <div class="title-row">
        <label class="horizon-inline">Scoring Period
          <select id="dt-horizon">${option("actual", "Season So Far", uiState.dreamPeriod === "actual")}${
            [...projectedPeriods].map(([key, [start, end]]) => option(key, start === end
              ? `Projected · GW ${start}` : `Projected · GW ${start}–${end}`, key === uiState.dreamPeriod)).join("")
          }</select>
        </label>
        <div class="seg" role="group" aria-label="Dream Team view">
          <button type="button" data-dmode="pitch" aria-pressed="${uiState.dreamMode === "pitch"}">Pitch View</button>
          <button type="button" data-dmode="table" aria-pressed="${uiState.dreamMode === "table"}">Table View</button>
        </div>
      </div>
      <div class="dt-controls" id="dt-controls">
        <div class="dt-ctrl-group" id="dt-prices-group">
          <span class="dt-ctrl-label">Prices</span>
          <div class="seg seg-soft" role="group" aria-label="Dream Team price basis">
            <button type="button" data-dprice="start" aria-pressed="${uiState.dreamPriceBasis === "start"}">Start of Season</button>
            <button type="button" data-dprice="current" aria-pressed="${uiState.dreamPriceBasis === "current"}">Current Prices</button>
          </div>
        </div>
        <div class="dt-ctrl-group" id="dt-budget-group">
          <span class="dt-ctrl-label">Budget</span>
          <div class="seg seg-soft dt-budget-seg" role="group" aria-label="Dream Team budget tier">
            ${budgets.map((key) => `<button type="button" data-dbudget="${escape(key)}" aria-pressed="${key === uiState.dreamBudget}">${escape(budgetLabel(key))}</button>`).join("")}
          </div>
          <span class="dt-lock-note" id="dt-lock-note" hidden>Fixed at £100m · Launch Prices</span>
        </div>
      </div>
      <p id="dream-status" role="status" class="notice"></p>
      <div id="dream-result"></div>
    </section>`;

  mountSnapshotAge(root, meta);
  const statusEl = el("#dream-status", root);
  const resultEl = el("#dream-result", root);
  const descriptionEl = el("#dream-description", root);
  const controlsEl = el("#dt-controls", root);
  const pricesGroup = el("#dt-prices-group", root);
  const budgetGroup = el("#dt-budget-group", root);
  const lockNote = el("#dt-lock-note", root);

  function draw() {
    const actual = uiState.dreamPeriod === "actual";
    const [firstWeek, lastWeek] = projectedPeriods.get(uiState.dreamPeriod) ?? [];
    const selected = actual ? [] : (meta.unfinished_gameweeks ?? []).filter((gw) => gw >= firstWeek && gw <= lastWeek);
    const resolvedActual = actual ? resolveActualDreamTeam(data, uiState.dreamPriceBasis, uiState.dreamBudget) : null;
    const effectivePriceBasis = actual ? resolvedActual.effectivePriceBasis : "current";
    const effectiveBudget = actual ? resolvedActual.effectiveBudget : uiState.dreamBudget;
    const lockedStart = actual && effectivePriceBasis === "start";
    const result = actual ? resolvedActual.result : resolveProjectedDreamTeam(data, firstWeek, lastWeek, effectiveBudget);

    pricesGroup.hidden = !actual || !hasStart;
    budgetGroup.hidden = budgets.length <= 1 && !lockedStart;
    controlsEl.hidden = pricesGroup.hidden && budgetGroup.hidden;
    lockNote.hidden = !lockedStart;
    root.querySelectorAll("[data-dprice]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.dataset.dprice === effectivePriceBasis));
    });
    root.querySelectorAll("[data-dbudget]").forEach((btn) => {
      const key = btn.dataset.dbudget;
      btn.disabled = lockedStart && key !== DEFAULT_DREAM_BUDGET;
      btn.setAttribute("aria-pressed", String(key === (lockedStart ? DEFAULT_DREAM_BUDGET : uiState.dreamBudget)));
    });

    const tierLabel = budgetLabel(effectiveBudget);
    descriptionEl.textContent = actual
      ? lockedStart
        ? "Best £100m squad built at start-of-season Launch Prices, scored on actual FPL points to date."
        : `Best ${effectiveBudget === "uncapped" ? "uncapped" : tierLabel} squad at current prices, scored on actual FPL points to date.`
      : `Best ${effectiveBudget === "uncapped" ? "uncapped" : tierLabel} squad at current prices · Champion ${meta.default_model}`;
    resultEl.replaceChildren();
    if (!result) {
      statusEl.textContent = !actual ? "Projected Dream Teams will appear after the first complete refresh."
        : Object.hasOwn(data, "dream_team_actual") ? "Season points will appear after the first Gameweek begins."
        : "Season So Far will be available after the next refresh.";
      return;
    }
    const squad = result.player_ids.map((id) => lookup.get(id)).filter(Boolean);
    const xi = pickStartingXI(squad, selected, result);
    const budgetInfo = summarizeDreamBudget(result, squad, { priceBasis: effectivePriceBasis, budgetKey: effectiveBudget });
    const periodLabel = firstWeek === lastWeek ? `GW ${firstWeek}` : `GW ${firstWeek}–${lastWeek}`;
    const playerScore = (p, digits) => actual ? integer(p.total_points) : number(totals(p, selected).xp, digits);
    const scoreUnit = actual ? "pts" : "xP";
    const capMarkup = budgetInfo.cap != null ? `<span class="tile-cap">/ £${number(budgetInfo.cap, 0)}m</span>` : "";
    const barMarkup = budgetInfo.showBar ? `<div class="budget-bar">${percentBarSvg(budgetInfo.spentPct, { fill: "#60e5b2", height: 7 })}</div>` : "";
    const summary = `<div class="tiles">
      ${tile("Formation", escape(xi.formation), `${xi.starters.length} XI + ${xi.bench.length} Bench`)}
      ${actual ? tile("Starting XI Points", integer(result.xi_points), "Includes captain bonus")
        : tile(`GW${firstWeek} XI xP (w/ C)`, number(xi.gw1XiXp, 1), "Starting XI + Captain bonus")}
      ${actual ? tile("Squad Points", integer(result.squad_points), "All 15 players")
        : tile("Projected Squad xP", number(result.total_xp ?? xi.horizonSquadXp, 1), periodLabel)}
      <div class="tile"><small>${escape(budgetInfo.tileLabel)}</small><b>£${number(budgetInfo.spent, 1)}m${capMarkup}</b><span class="sub">${escape(budgetInfo.subText)}</span>${barMarkup}</div>
    </div>`;

    if (uiState.dreamMode === "pitch") {
      const card = (p, slot = null) => {
        const isC = p.id === xi.captainId;
        const isV = p.id === xi.viceId;
        const badge = isC ? `<span class="cap-badge" title="Captain">C</span>` : isV ? `<span class="cap-badge vc" title="Vice-Captain">V</span>` : "";
        const displayPrice = playerDisplayPrice(p, effectivePriceBasis);
        const nowHint = lockedStart && Number.isFinite(p.price) && p.price !== displayPrice ? ` · Now £${number(p.price, 1)}m` : "";
        return `<button type="button" class="pitch-card pos-border-${escape(p.pos)}" data-player="${p.id}" title="${escape(`${p.name} · £${number(displayPrice, 1)}m${nowHint}`)}" aria-label="${escape(`${position[p.pos] || p.pos} ${p.name}, ${p.team}, £${number(displayPrice, 1)}m${nowHint}, ${playerScore(p, 1)} ${scoreUnit}`)}">
          <span class="pc-top">
            ${slot ? `<span class="pc-slot">${escape(slot)}</span>` : ""}
            <span class="pc-pos pos-${escape(p.pos)}">${escape(position[p.pos] || p.pos)}</span>
            ${badge}
          </span>
          <span class="pc-name">${escape(p.name)}</span>
          <span class="pc-meta">${escape(p.team)} · £${number(displayPrice, 1)}m</span>
          <span class="pc-xp">${playerScore(p, 1)} ${scoreUnit}</span>
        </button>`;
      };
      const rowLabels = { G: "Goalkeeper", D: "Defenders", M: "Midfielders", F: "Forwards" };
      const rows = ["G", "D", "M", "F"].map((pos) => {
        const line = xi.starters.filter((p) => p.pos === pos);
        return `<div class="pitch-row-label">${rowLabels[pos]}</div><div class="pitch-row">${line.map((p) => card(p)).join("")}</div>`;
      }).join("");
      const benchSlots = ["GKP", "1", "2", "3"];
      resultEl.innerHTML = `${summary}<div class="pitch">${rows}</div>
        <div class="bench-tray"><small class="bench-label">Bench (Auto-sub order)</small><div class="pitch-row">${xi.bench.map((p, i) => card(p, benchSlots[i] || String(i + 1))).join("")}</div></div>`;
    } else {
      const ordered = [...xi.starters, ...xi.bench];
      const headers = lockedStart
        ? ["Role", "Player", "Pos", "Club", "Start Price", "Now", "Points"]
        : ["Role", "Player", "Pos", "Club", "Price", actual ? "Points" : "Projected xP"];
      resultEl.innerHTML = `${summary}${table(headers, ordered.map((p) => {
        const benchIdx = xi.bench.indexOf(p);
        const role = p.id === xi.captainId ? "C" : p.id === xi.viceId ? "VC" : benchIdx >= 0 ? (benchIdx === 0 ? "Bench GKP" : `Bench ${benchIdx}`) : "XI";
        const displayPrice = playerDisplayPrice(p, effectivePriceBasis);
        if (lockedStart) {
          return [role, `<button type="button" class="link" data-player="${p.id}">${escape(p.name)}</button>`, posPill(p.pos), escape(p.team), `£${number(displayPrice, 1)}m`, `£${number(p.price, 1)}m`, playerScore(p, 2)];
        }
        return [role, `<button type="button" class="link" data-player="${p.id}">${escape(p.name)}</button>`, posPill(p.pos), escape(p.team), `£${number(displayPrice, 1)}m`, playerScore(p, 2)];
      }))}`;
    }
    const modeNote = actual
      ? lockedStart ? "Season So Far · Start prices" : `Season So Far · Current prices · ${effectiveBudget === "uncapped" ? "Uncapped" : `${tierLabel} cap`}`
      : `${periodLabel} · ${effectiveBudget === "uncapped" ? "Uncapped" : `${tierLabel} cap`}`;
    statusEl.textContent = `${modeNote} · ${budgetInfo.statusSuffix}`;
  }

  el("#dt-horizon", root).addEventListener("change", (event) => {
    uiState.dreamPeriod = event.target.value;
    draw();
  });
  root.querySelectorAll("[data-dprice]").forEach((btn) => btn.addEventListener("click", () => {
    uiState.dreamPriceBasis = btn.dataset.dprice;
    draw();
  }));
  root.querySelectorAll("[data-dbudget]").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.disabled) return;
    uiState.dreamBudget = btn.dataset.dbudget;
    draw();
  }));
  root.querySelectorAll("[data-dmode]").forEach((btn) => btn.addEventListener("click", () => {
    uiState.dreamMode = btn.dataset.dmode;
    root.querySelectorAll("[data-dmode]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    draw();
  }));
  resultEl.addEventListener("click", (event) => {
    const target = event.target.closest("[data-player]");
    if (!target) return;
    inspectPlayerDetails(Number(target.dataset.player));
  });
  draw();
}

function buildLegacyClubMatchups(players, weeks) {
  const clubMap = new Map();
  for (const p of players) {
    if (!p.team) continue;
    let entry = clubMap.get(p.team);
    if (!entry) {
      entry = {
        club_id: p.team_id ?? p.team,
        club: p.team,
        club_full: p.team_full || p.team,
        baseline_xg: null,
        baseline_xga: null,
        weeks: {},
        summary: { matches_in_horizon: 0, bgw_gws: [], dgw_gws: [], total_net_xgd: null, total_exp_xg: null, avg_exp_xga: null, avg_fdr: null },
      };
      clubMap.set(p.team, entry);
    }
    for (const gw of weeks) {
      const k = String(gw);
      if (entry.weeks[k]?.fdr != null) continue;
      const cell = p.weeks?.[gw];
      if (!cell) continue;
      const opp = shortFixture(cell);
      const diff = Number.isFinite(cell?.difficulty) ? Number(cell.difficulty) : null;
      if (opp && opp !== "—") {
        entry.weeks[k] = {
          count: 1,
          matches: [{ opponent: opp, label: opp, fdr: diff, exp_xg: null, exp_xga: null, net_xgd: null }],
          fdr: diff, exp_xg: null, exp_xga: null, net_xgd: null, avg_exp_xg: null, avg_net_xgd: null,
        };
      }
    }
  }
  for (const entry of clubMap.values()) {
    const fdrs = [];
    let count = 0;
    const bgws = [];
    for (const gw of weeks) {
      const cell = entry.weeks[String(gw)];
      if (!cell || cell.count === 0) {
        entry.weeks[String(gw)] = { count: 0, matches: [], fdr: null, exp_xg: null, exp_xga: null, net_xgd: null, avg_exp_xg: null, avg_net_xgd: null };
        bgws.push(gw);
      } else {
        count += cell.count;
        if (Number.isFinite(cell.fdr)) fdrs.push(cell.fdr);
      }
    }
    entry.summary = {
      matches_in_horizon: count,
      bgw_gws: bgws,
      dgw_gws: [],
      total_net_xgd: null,
      total_exp_xg: null,
      avg_exp_xga: null,
      avg_fdr: fdrs.length ? fdrs.reduce((a, b) => a + b, 0) / fdrs.length : null,
    };
  }
  return { has_xg_history: false, league_xg: null, league_xgc: null, clubs: [...clubMap.values()] };
}

const MATCHUP_MODE_META = {
  overall: {
    label: "Overall (Net xGD)",
    sortKey: "net_xgd",
    sortDir: -1,
    gwValue: (cell, forColor) => (forColor ? (cell.avg_net_xgd ?? cell.net_xgd) : cell.net_xgd),
    headText: (cell) => signed(cell.net_xgd, 2),
    matchText: (m) => signed(m.net_xgd, 2),
    legend: [
      ["fdr-easy", "Easy ≥ +0.40"],
      ["fdr-mid", "Mid −0.40 to +0.40"],
      ["fdr-hard", "Hard < −0.40"],
    ],
  },
  attack: {
    label: "Attack (Exp xG)",
    sortKey: "exp_xg",
    sortDir: -1,
    gwValue: (cell, forColor) => (forColor ? (cell.avg_exp_xg ?? cell.exp_xg) : cell.exp_xg),
    headText: (cell) => number(cell.exp_xg, 2),
    matchText: (m) => number(m.exp_xg, 2),
    legend: [
      ["fdr-easy", "Easy ≥ 1.70"],
      ["fdr-mid", "Mid 1.20–1.70"],
      ["fdr-hard", "Hard < 1.20"],
    ],
  },
  defence: {
    label: "Defence (Exp xGA)",
    sortKey: "exp_xga",
    sortDir: 1,
    gwValue: (cell) => cell.exp_xga,
    headText: (cell) => number(cell.exp_xga, 2),
    matchText: (m) => number(m.exp_xga, 2),
    legend: [
      ["fdr-easy", "Easy ≤ 1.20"],
      ["fdr-mid", "Mid 1.20–1.70"],
      ["fdr-hard", "Hard > 1.70"],
    ],
  },
};

function renderScheduleStrip(clubs, weeks) {
  const { bgws, dgws } = summarizeScheduleAnomalies(clubs, weeks);
  if (!bgws.length && !dgws.length) {
    return `<div class="schedule-strip">No Blank or Double Gameweeks in GW ${weeks[0] ?? "—"}–${weeks.at(-1) ?? "—"}.</div>`;
  }
  const rows = [
    ...dgws.map(({ gw, clubs: list }) => `<div class="bgw-dgw-row"><span class="dgw-badge">DGW</span><strong>GW${gw}</strong><span>${list.map((c) => escape(c)).join(", ")}</span></div>`),
    ...bgws.map(({ gw, clubs: list }) => `<div class="bgw-dgw-row"><span class="bgw-badge">BGW</span><strong>GW${gw}</strong><span>${list.map((c) => escape(c)).join(", ")}</span></div>`),
  ].join("");
  return `<div class="schedule-strip has-anomalies"><strong>Schedule alerts (GW ${weeks[0] ?? "—"}–${weeks.at(-1) ?? "—"})</strong><div class="bgw-dgw-list">${rows}</div></div>`;
}

async function clubFixture(root) {
  const snapshot = await request("/projections.json");
  const data = await snapshot.json();
  const { players, meta } = data;
  indexPlayers(players);
  const weeks = meta.unfinished_gameweeks ?? [];
  const matchups = data.club_matchups?.clubs?.length
    ? data.club_matchups
    : buildLegacyClubMatchups(players, weeks);
  const hasXg = Boolean(matchups.has_xg_history);
  const clubRows = matchups.clubs ?? [];
  currentHelpContext = {
    model: meta.default_model,
    hasXg,
    leagueXg: matchups.league_xg,
    leagueXgc: matchups.league_xgc,
  };

  if (!hasXg) {
    uiState.fdrSort = { key: "avg_fdr", dir: 1 };
  } else if (!uiState.fdrSort || uiState.lastMatchupHasXg === false) {
    const modeMeta = MATCHUP_MODE_META[uiState.matchupMode] ?? MATCHUP_MODE_META.overall;
    uiState.fdrSort = { key: modeMeta.sortKey, dir: modeMeta.sortDir };
  }
  uiState.lastMatchupHasXg = hasXg;

  const matrixLabel = hasXg ? "Matchup Rating Matrix" : "Modified FDR Matrix";
  root.innerHTML = `<h1>Club &amp; Fixture</h1>
    <p class="muted">${hasXg ? "Observed club xG vs xGA alongside Matchup Rating across the snapshot Planning Horizon" : "Modified FDR matrix across the snapshot Planning Horizon"} (GW ${weeks[0] ?? "—"}–${weeks.at(-1) ?? "—"})</p>
    <p class="notice" id="snapshot-age"></p>
    ${renderScheduleStrip(clubRows, weeks)}
    <div id="club-panels" class="club-panels" data-mode="${escape(uiState.clubPanelMode)}">
      <section class="card club-scatter-card" id="club-scatter-card">
        <div class="title-row club-panel-head">
          <div>
            <div class="club-scatter-title-row">
              <h2 class="m-0">Club xG vs xGA</h2>
              <span class="club-sample-pill" id="club-scatter-sample"></span>
              <span class="club-sample-pill is-warn" id="club-scatter-warn" hidden>&lt; 6 matches</span>
              ${helpButton("club-xg-scatter", "Club xG vs xGA")}
            </div>
            <p class="muted sub-note" id="club-scatter-sub">Observed per-match xG &amp; inverted xGA across completed fixtures. Click a club to inspect below.</p>
          </div>
          <button type="button" class="panel-expand-btn" data-club-expand="chart" aria-pressed="false" aria-label="Expand Club xG vs xGA" title="Expand Club xG vs xGA (Esc to restore)">⤢ Expand</button>
        </div>
        <div class="club-scatter-controls">
          <div class="seg" role="group" aria-label="Club xG vs xGA window">
            <button type="button" data-cswindow="season" aria-pressed="${uiState.clubScatterWindow === "season"}">Full Season</button>
            <button type="button" data-cswindow="last_6" aria-pressed="${uiState.clubScatterWindow === "last_6"}">Last 6</button>
          </div>
          <div class="seg" role="group" aria-label="Club xG vs xGA venue">
            <button type="button" data-csvenue="all" aria-pressed="${uiState.clubScatterVenue === "all"}">All</button>
            <button type="button" data-csvenue="home" aria-pressed="${uiState.clubScatterVenue === "home"}">Home</button>
            <button type="button" data-csvenue="away" aria-pressed="${uiState.clubScatterVenue === "away"}">Away</button>
          </div>
        </div>
        <div class="club-scatter-stage" id="club-scatter-stage">
          <div id="club-scatter-wrap"></div>
          <div id="club-scatter-tooltip" class="club-scatter-tooltip" role="status" aria-live="polite" hidden></div>
        </div>
        <div class="club-scatter-footer" id="club-scatter-footer"></div>
      </section>
      <div id="club-split-handle" class="split-handle" role="separator" tabindex="0" aria-orientation="vertical" aria-valuemin="32" aria-valuemax="68" aria-valuenow="${Math.round(uiState.clubSplitPct)}" aria-label="Resize Club xG vs xGA and ${escape(matrixLabel)}" title="Drag to resize · Double-click to reset 48/52"></div>
      <section class="card club-matrix-card" id="club-matrix-card">
        <div class="title-row club-panel-head">
          <div>
            <h2 class="mb-2">${escape(matrixLabel)}</h2>
            <p class="muted sub-note">${hasXg
              ? `Head-to-head venue-blended xG &amp; xGA matchups (league avg ${number(matchups.league_xg, 2)} xG). Click any club to inspect past Gameweeks &amp; attacking share below.`
              : "No current-season xG history yet — showing Modified FDR only (Official difficulty −0.25 home / +0.25 away)."} ${helpButton("matchup-matrix", matrixLabel)}</p>
          </div>
          <button type="button" class="panel-expand-btn" data-club-expand="matrix" aria-pressed="false" aria-label="Expand ${escape(matrixLabel)}" title="Expand ${escape(matrixLabel)} (Esc to restore)">⤢ Expand</button>
        </div>
        <div class="matchup-controls">
          ${hasXg ? `<div class="seg" role="group" aria-label="Matchup Rating view">
            ${Object.entries(MATCHUP_MODE_META).map(([mode, info]) => `<button type="button" data-mmode="${mode}" aria-pressed="${uiState.matchupMode === mode}">${escape(info.label)}</button>`).join("")}
          </div>` : ""}
          <div class="legend-row m-0" id="matchup-legend"></div>
        </div>
        <div id="fdr-matrix-wrap"></div>
      </section>
    </div>
    <section class="card club-details-panel" id="club-details"></section>`;

  mountSnapshotAge(root, meta);
  const panels = el("#club-panels", root);
  const splitHandle = el("#club-split-handle", root);
  const expandBtns = [...root.querySelectorAll("[data-club-expand]")];
  const scatterWrap = el("#club-scatter-wrap", root);
  const scatterStage = el("#club-scatter-stage", root);
  const scatterTooltip = el("#club-scatter-tooltip", root);
  const scatterSampleEl = el("#club-scatter-sample", root);
  const scatterWarnEl = el("#club-scatter-warn", root);
  const scatterFooterEl = el("#club-scatter-footer", root);
  const wrap = el("#fdr-matrix-wrap", root);
  const legendEl = el("#matchup-legend", root);
  const detailsEl = el("#club-details", root);
  const playersById = new Map(players.map((p) => [p.id, p]));
  let lastSorted = clubRows;
  let lastScatterSummary = { clubs: [] };

  const gwMetricValue = (cell, mode, forColor = false) => {
    if (!cell || !cell.count) return null;
    if (!hasXg) return cell.fdr;
    const metaInfo = MATCHUP_MODE_META[mode] ?? MATCHUP_MODE_META.overall;
    return metaInfo.gwValue(cell, forColor);
  };

  const matchValueText = (match, mode) => {
    if (!hasXg) return `FDR ${fdrTier(match.fdr).label}`;
    const metaInfo = MATCHUP_MODE_META[mode] ?? MATCHUP_MODE_META.overall;
    return metaInfo.matchText(match);
  };

  const SHARE_META = {
    xgi: { label: "xGI", valKey: "xgi", shareKey: "xgi_share" },
    xg: { label: "xG", valKey: "xg", shareKey: "xg_share" },
    xa: { label: "xA", valKey: "xa", shareKey: "xa_share" },
  };

  function getSelectedClub() {
    if (!lastSorted.length) return null;
    const match = lastSorted.find((c) => String(c.club_id) === String(uiState.selectedClubId));
    if (match) return match;
    uiState.selectedClubId = lastSorted[0].club_id;
    return lastSorted[0];
  }

  function renderClubDetails(animate = false) {
    const club = getSelectedClub();
    if (!club) {
      detailsEl.innerHTML = empty("No club data available.");
      return;
    }
    const clubOptions = [...clubRows]
      .sort((a, b) => String(a.club_full).localeCompare(String(b.club_full)))
      .map((c) => option(String(c.club_id), c.club_full, String(c.club_id) === String(club.club_id)))
      .join("");
    const past = Array.isArray(club.past_fixtures) ? club.past_fixtures : [];
    const wins = past.filter((f) => f.result === "W").length;
    const draws = past.filter((f) => f.result === "D").length;
    const losses = past.filter((f) => f.result === "L").length;
    const gf = past.reduce((acc, f) => acc + (Number.isFinite(f.goals_for) ? f.goals_for : 0), 0);
    const ga = past.reduce((acc, f) => acc + (Number.isFinite(f.goals_against) ? f.goals_against : 0), 0);
    const totXg = past.reduce((acc, f) => acc + (Number.isFinite(f.xg) ? f.xg : 0), 0);
    const totXga = past.reduce((acc, f) => acc + (Number.isFinite(f.xga) ? f.xga : 0), 0);

    const recordPills = past.length
      ? `<div class="club-record-pills">
          <span class="record-pill"><b>${past.length}</b> P</span>
          <span class="record-pill"><b>${wins}-${draws}-${losses}</b> W-D-L</span>
          <span class="record-pill"><b>${gf}:${ga}</b> GF:GA</span>
          <span class="record-pill"><b>${number(totXg, 1)} / ${number(totXga, 1)}</b> xG/xGA</span>
        </div>`
      : "";

    const headHtml = `<div class="club-details-head">
      <div class="club-details-title">
        <h2 class="m-0">Club Details</h2>
        <select id="club-detail-select" aria-label="Select club for details">${clubOptions}</select>
      </div>
      ${recordPills}
    </div>`;

    if (!past.length) {
      detailsEl.innerHTML = `${headHtml}<p class="muted">No completed Gameweeks yet this season — past club performance and attacking shares appear after GW1.</p>`;
    } else {
      const venue = uiState.clubVenueFilter;
      const filteredPast = past.filter((f) => venue === "all" || (venue === "home" ? f.is_home : !f.is_home));
      const pastTableRows = [...filteredPast].reverse().map((f) => {
        const score = f.goals_for != null && f.goals_against != null ? `${f.goals_for}–${f.goals_against}` : "—";
        const res = f.result ? `<span class="result-pill res-${escape(f.result)}">${escape(f.result)}</span>` : "—";
        return [
          `GW${f.gw}`,
          escape(f.label),
          score,
          res,
          number(f.xg, 2),
          number(f.xga, 2),
          signed(f.net_xgd, 2),
        ];
      });

      const shareMetric = SHARE_META[uiState.clubShareMetric] ? uiState.clubShareMetric : "xgi";
      const shareWindow = uiState.clubShareWindow === "last_6" ? "last_6" : "season";
      const sm = SHARE_META[shareMetric];
      const windowData = club.attacking_share?.[shareWindow] ?? { club_xg: 0, club_xa: 0, club_xgi: 0, fixtures_count: 0, players: [] };
      const rankedPlayers = [...(windowData.players ?? [])].sort((a, b) =>
        (b[sm.valKey] - a[sm.valKey]) || (b.xgi - a.xgi) || (b.minutes - a.minutes));
      const visiblePlayers = uiState.clubShareShowAll ? rankedPlayers : rankedPlayers.slice(0, 8);
      const shareRows = visiblePlayers.map((entry) => {
        const p = playersById.get(entry.player_id);
        const name = p?.name ?? `#${entry.player_id}`;
        const picked = uiState.selectedIds.includes(entry.player_id);
        const horizon = p ? totals(p, weeks) : { xp: null, minutes: null };
        const sharePct = Math.max(0, Math.min(100, Number(entry[sm.shareKey]) || 0));
        const nameHtml = p
          ? `<button type="button" class="link" data-player="${p.id}">${escape(name)}</button>${availFlag(p)}<button type="button" class="table-select-btn${picked ? " is-selected" : ""}" data-toggle-pick="${p.id}" aria-label="${picked ? "Remove" : "Compare"} ${escape(name)}">${picked ? "✓" : "+"}</button>`
          : escape(name);
        return [
          nameHtml,
          p ? posPill(p.pos) : "—",
          p && Number.isFinite(p.price) ? `£${number(p.price, 1)}m` : "—",
          `<div class="share-bar-cell"><div class="share-bar-track">${percentBarSvg(sharePct, { fill: "#68b6ff", height: 8 })}</div><span class="share-bar-val">${number(entry[sm.shareKey], 1)}%</span></div>`,
          number(entry.xgi, 2),
          number(entry.xg, 2),
          number(entry.xa, 2),
          `${entry.goals} / ${entry.assists}`,
          number(horizon.minutes, 1),
          number(horizon.xp, 1),
        ];
      });
      const toggleBtn = rankedPlayers.length > 8
        ? `<button type="button" id="share-show-all">${uiState.clubShareShowAll ? "Show top 8" : `Show all (${rankedPlayers.length})`}</button>`
        : "";

      detailsEl.innerHTML = `${headHtml}
        <div class="club-subsection">
          <div class="club-subsection-head">
            <div>
              <h3>Past Gameweek Performance</h3>
              <div class="club-chart-legend"><span><i class="dot-emerald"></i>xG For</span><span><i class="dot-coral"></i>xGA Against</span></div>
            </div>
            <select id="history-window" aria-label="Chart match window">
              ${[5, 10, 15, 0].map(n => option(n, n ? `Last ${n} matches` : "All matches", n === uiState.clubHistoryWindow)).join("")}
            </select>
            <div class="seg" role="group" aria-label="Venue filter">
              ${[["all", "All"], ["home", "Home"], ["away", "Away"]].map(([v, lbl]) => `<button type="button" data-cvenue="${v}" aria-pressed="${venue === v}">${lbl}</button>`).join("")}
            </div>
          </div>
          <div class="history-scroll" tabindex="0" role="region" aria-label="Match history">
            ${clubXgHistoryChartSvg(filteredPast.slice(-uiState.clubHistoryWindow))}
          </div>
          <p class="muted sub-note">xG / xGA · Gameweek · Opponent (venue) · Result (selected club first) · Net xGD</p>
          <div class="past-results-wrap">${table(["GW", "Opponent", "Score", "Res", "xG", "xGA", "Net xGD"], pastTableRows)}</div>
        </div>
        <div class="club-subsection">
          <div class="club-subsection-head">
            <div>
              <h3>Club Attacking Share</h3>
              <p class="muted sub-note-sm">Club total: <b>${number(windowData.club_xgi, 2)}</b> xGI (${number(windowData.club_xg, 2)} xG · ${number(windowData.club_xa, 2)} xA) across ${windowData.fixtures_count} matches · % uses true club total ${helpButton("club-details", "Club Details and Attacking Share")}</p>
            </div>
            <div class="share-controls">
              <div class="seg" role="group" aria-label="Attacking share metric">
                ${Object.entries(SHARE_META).map(([k, info]) => `<button type="button" data-cmetric="${k}" aria-pressed="${shareMetric === k}">${escape(info.label)}</button>`).join("")}
              </div>
              <div class="seg" role="group" aria-label="Attacking share window">
                <button type="button" data-cwindow="season" aria-pressed="${shareWindow === "season"}">Season</button>
                <button type="button" data-cwindow="last_6" aria-pressed="${shareWindow === "last_6"}">Last 6</button>
              </div>
            </div>
          </div>
          ${shareRows.length ? table(["Player", "Pos", "Price", `${sm.label} Share`, "xGI", "xG", "xA", "G / A", "xMins / GW", "Horizon xP"], shareRows) : empty("No attacking contributions recorded in this window.")}
          <div class="share-footer"><small class="muted">Actual G / A shown for reality check beside expected metrics. Click a player name for Player Explorer → Details &amp; Compare.</small>${toggleBtn}</div>
        </div>`;
    }

    const history = el(".history-scroll", detailsEl);
    if (history) history.scrollLeft = history.scrollWidth;
    if (animate) {
      detailsEl.classList.remove("is-animating");
      void detailsEl.offsetWidth;
      detailsEl.classList.add("is-animating");
    }
  }

  function renderClubScatter() {
    const win = uiState.clubScatterWindow === "last_6" ? "last_6" : "season";
    const venue = ["home", "away"].includes(uiState.clubScatterVenue) ? uiState.clubScatterVenue : "all";
    const summary = summarizeClubXgScatter(clubRows, { window: win, venue });
    lastScatterSummary = summary;
    if (!summary.clubs.length) {
      scatterSampleEl.textContent = "Pre-GW1";
      scatterWarnEl.hidden = true;
      scatterFooterEl.innerHTML = "";
    } else {
      const rangeText = summary.minMatches === summary.maxMatches
        ? `${summary.maxMatches} match${summary.maxMatches === 1 ? "" : "es"}`
        : `${summary.minMatches}–${summary.maxMatches} matches`;
      scatterSampleEl.textContent = rangeText;
      scatterWarnEl.hidden = !summary.smallSample;
      scatterFooterEl.innerHTML = `<div class="club-scatter-legend">
          <span class="cs-leg-item"><i class="cs-swatch cs-tr"></i>Strong Both <b>${summary.counts.tr}</b></span>
          <span class="cs-leg-item"><i class="cs-swatch cs-tl"></i>Att / Open <b>${summary.counts.tl}</b></span>
          <span class="cs-leg-item"><i class="cs-swatch cs-br"></i>Def / Low Att <b>${summary.counts.br}</b></span>
          <span class="cs-leg-item"><i class="cs-swatch cs-bl"></i>Struggling <b>${summary.counts.bl}</b></span>
        </div>
        <label class="club-diag-toggle">
          <input type="checkbox" id="club-diag-check"${uiState.clubScatterDiagonal ? " checked" : ""}>
          <span class="club-diag-box" aria-hidden="true"></span>
          <span>xG = xGA line</span>
        </label>`;
    }
    scatterWrap.innerHTML = clubXgScatterChartSvg(clubRows, {
      window: win,
      venue,
      selectedClubId: uiState.selectedClubId,
      showDiagonal: uiState.clubScatterDiagonal,
    });
    hideScatterTooltip();
  }

  function applyClubLayout() {
    const mode = uiState.clubPanelMode === "chart" || uiState.clubPanelMode === "matrix" ? uiState.clubPanelMode : "split";
    panels.dataset.mode = mode;
    panels.style.setProperty("--club-split-chart", `${uiState.clubSplitPct}fr`);
    panels.style.setProperty("--club-split-matrix", `${100 - uiState.clubSplitPct}fr`);
    splitHandle.hidden = mode !== "split";
    splitHandle.setAttribute("aria-valuenow", String(Math.round(uiState.clubSplitPct)));
    for (const btn of expandBtns) {
      const target = btn.dataset.clubExpand;
      const isExp = mode === target;
      const noun = target === "chart" ? "Club xG vs xGA" : matrixLabel;
      btn.setAttribute("aria-pressed", String(isExp));
      btn.setAttribute("aria-label", isExp ? `Restore split from ${noun}` : `Expand ${noun}`);
      btn.title = isExp ? "Return to split view (Esc)" : `Expand ${noun} (Esc to restore)`;
      btn.textContent = isExp ? "⤡ Split" : "⤢ Expand";
    }
  }

  function hideScatterTooltip() {
    scatterTooltip.hidden = true;
    const svg = scatterWrap.querySelector(".club-scatter-svg");
    if (svg) {
      svg.classList.remove("has-hover");
      svg.querySelectorAll(".is-hovered").forEach((n) => n.classList.remove("is-hovered"));
    }
  }

  function showScatterTooltip(clubId, targetEl) {
    const club = lastScatterSummary.clubs.find((c) => String(c.club_id) === String(clubId));
    if (!club) return;
    const svg = scatterWrap.querySelector(".club-scatter-svg");
    if (svg) {
      svg.classList.add("has-hover");
      svg.querySelectorAll(".is-hovered").forEach((n) => n.classList.remove("is-hovered"));
      svg.querySelectorAll(`[data-club-id="${CSS?.escape ? CSS.escape(String(clubId)) : String(clubId)}"]`).forEach((n) => n.classList.add("is-hovered"));
    }
    const venueLabel = uiState.clubScatterVenue === "all" ? "" : ` · ${uiState.clubScatterVenue === "home" ? "Home" : "Away"}`;
    const sampleLine = `${club.matches} match${club.matches === 1 ? "" : "es"}${venueLabel}${club.matches < 6 ? " (< 6)" : ""}`;
    scatterTooltip.innerHTML = `<div class="cst-head"><strong>${escape(club.club_full)}</strong><span class="cst-code">${escape(club.club)}</span></div>
      <div class="cst-sub">${escape(sampleLine)}</div>
      <div class="cst-grid">
        <span>xG / m</span><b>${number(club.xg, 2)}</b>
        <span>xGA / m</span><b>${number(club.xga, 2)}</b>
        <span>Net xGD / m</span><b class="${club.net_xgd >= 0 ? "cst-pos" : "cst-neg"}">${signed(club.net_xgd, 2)}</b>
        <span>GF / m</span><b>${club.gf != null ? number(club.gf, 2) : "—"}</b>
        <span>GA / m</span><b>${club.ga != null ? number(club.ga, 2) : "—"}</b>
      </div>`;
    scatterTooltip.hidden = false;
    const stageRect = scatterStage.getBoundingClientRect();
    const targetRect = targetEl.getBoundingClientRect();
    const tipRect = scatterTooltip.getBoundingClientRect();
    const relX = targetRect.left - stageRect.left + targetRect.width / 2;
    const relY = targetRect.top - stageRect.top;
    const left = Math.max(8, Math.min(stageRect.width - tipRect.width - 8, relX + 14 + tipRect.width > stageRect.width - 8 ? relX - tipRect.width - 14 : relX + 14));
    const top = Math.max(8, Math.min(stageRect.height - tipRect.height - 8, relY - tipRect.height - 8 < 8 ? relY + targetRect.height + 10 : relY - tipRect.height - 8));
    scatterTooltip.style.left = `${left}px`;
    scatterTooltip.style.top = `${top}px`;
  }

  function highlightActiveRow() {
    wrap.querySelectorAll("tbody tr[data-club-id]").forEach((tr) => {
      tr.classList.toggle("club-row-active", String(tr.dataset.clubId) === String(uiState.selectedClubId));
    });
  }

  function draw() {
    const mode = hasXg ? uiState.matchupMode : "fdr";
    const legendItems = hasXg
      ? (MATCHUP_MODE_META[mode] ?? MATCHUP_MODE_META.overall).legend
      : [["fdr-easy", "Easy ≤ 2.25"], ["fdr-mid", "Mid 2.25–3.5"], ["fdr-hard", "Hard > 3.5"]];
    legendEl.innerHTML = legendItems.map(([cls, text]) => `<span class="fdr-pill ${cls}">${escape(text)}</span>`).join("");

    const { key, dir } = uiState.fdrSort;
    const sorted = compareValues(clubRows, key, dir, (r) => {
      if (key === "club") return r.club_full;
      if (key === "net_xgd") return r.summary?.total_net_xgd;
      if (key === "exp_xg") return r.summary?.total_exp_xg;
      if (key === "exp_xga") return r.summary?.avg_exp_xga;
      if (key === "avg_fdr") return r.summary?.avg_fdr;
      if (key.startsWith("gw:")) {
        const cell = r.weeks?.[key.slice(3)];
        return cell && cell.count > 0 ? gwMetricValue(cell, mode, false) : null;
      }
      return hasXg ? r.summary?.total_net_xgd : r.summary?.avg_fdr;
    });
    lastSorted = sorted;
    getSelectedClub();

    const icon = (k) => key === k ? (dir < 0 ? " ↓" : " ↑") : "";
    const thBtn = (k, label, cls = "") => `<th scope="col" class="${cls}${key === k ? " sorted-col" : ""}"><button type="button" class="sort-btn${key === k ? " is-sorted" : ""}" data-fsort="${k}">${escape(label)}${icon(k)}</button></th>`;

    const body = sorted.map((r) => {
      const s = r.summary ?? {};
      const bgwCount = s.bgw_gws?.length ?? 0;
      const dgwCount = s.dgw_gws?.length ?? 0;
      const hasScheduleDiff = weeks.length && (s.matches_in_horizon !== weeks.length || bgwCount > 0 || dgwCount > 0);
      const matchBadge = hasScheduleDiff
        ? `<span class="match-count-badge" title="${s.matches_in_horizon} matches in ${weeks.length} Gameweeks${bgwCount ? `, ${bgwCount} BGW` : ""}${dgwCount ? `, ${dgwCount} DGW` : ""}">${s.matches_in_horizon}G</span>`
        : "";
      const baseLine = hasXg && Number.isFinite(r.baseline_xg) && Number.isFinite(r.baseline_xga)
        ? `<span class="club-base">${number(r.baseline_xg, 2)} / ${number(r.baseline_xga, 2)} xG</span>`
        : "";
      const fdrTierAvg = fdrTier(s.avg_fdr);
      const activeSummaryCol = {
        overall: {
          sortKey: "net_xgd",
          label: "Net xGD",
          perMatch: (s) => (s.total_net_xgd != null && s.matches_in_horizon > 0 ? s.total_net_xgd / s.matches_in_horizon : null),
          format: (s) => signed(s.total_net_xgd, 2),
        },
        attack: {
          sortKey: "exp_xg",
          label: "Exp xG",
          perMatch: (s) => (s.total_exp_xg != null && s.matches_in_horizon > 0 ? s.total_exp_xg / s.matches_in_horizon : null),
          format: (s) => number(s.total_exp_xg, 2),
        },
        defence: {
          sortKey: "exp_xga",
          label: "Exp xGA",
          perMatch: (s) => s.avg_exp_xga,
          format: (s) => number(s.avg_exp_xga, 2),
        },
      }[mode] ?? {
        sortKey: "net_xgd",
        label: "Net xGD",
        perMatch: (s) => (s.total_net_xgd != null && s.matches_in_horizon > 0 ? s.total_net_xgd / s.matches_in_horizon : null),
        format: (s) => signed(s.total_net_xgd, 2),
      };
      const fdrCell = `<td class="ta-c"><span class="fdr-pill ${fdrTierAvg.cls}">${number(s.avg_fdr, 2)}</span></td>`;
      const summaryCells = hasXg
        ? `<td class="ta-c"><span class="fdr-pill ${matchupTier(activeSummaryCol.perMatch(s), mode).cls}">${activeSummaryCol.format(s)}</span></td>${fdrCell}`
        : fdrCell;

      const cells = weeks.map((gw) => {
        const g = r.weeks?.[String(gw)];
        if (!g || !g.count) {
          return `<td class="fdr-cell"><span class="bgw-chip">BGW</span></td>`;
        }
        const fdrInfo = fdrTier(g.fdr);
        if (!hasXg) {
          const oppText = g.count >= 2 ? g.matches.map((m) => m.label).join(" / ") : (g.matches?.[0]?.label || "—");
          return `<td class="fdr-cell"><span class="fdr-chip ${fdrInfo.cls}"><span>${escape(oppText)}</span><small>FDR ${fdrInfo.label}</small></span></td>`;
        }
        const modeMeta = MATCHUP_MODE_META[mode] ?? MATCHUP_MODE_META.overall;
        const colorVal = gwMetricValue(g, mode, true);
        const tier = matchupTier(colorVal, mode);
        const headVal = modeMeta.headText(g);
        if (g.count >= 2) {
          const splits = g.matches.map((m) => `<div class="dgw-split-row" title="${number(m.exp_xg, 2)} xG · ${number(m.exp_xga, 2)} xGA · FDR ${fdrTier(m.fdr).label}"><span>${escape(m.label)}</span><span>${escape(matchValueText(m, mode))} · ${number(m.exp_xg, 1)}/${number(m.exp_xga, 1)} · F${fdrTier(m.fdr).label}</span></div>`).join("");
          return `<td class="fdr-cell"><div class="fdr-chip ${tier.cls}">
            <div class="match-head"><span class="dgw-badge">DGW</span><strong>${escape(headVal)}</strong></div>
            <div class="dgw-splits">${splits}</div>
          </div></td>`;
        }
        const m = g.matches[0];
        return `<td class="fdr-cell"><div class="fdr-chip ${tier.cls}">
          <div class="match-head"><span>${escape(m.label)}</span><strong>${escape(headVal)}</strong></div>
          <span class="match-sub">${number(m.exp_xg, 2)} · ${number(m.exp_xga, 2)}</span>
          <small>FDR ${fdrTier(m.fdr).label}</small>
        </div></td>`;
      }).join("");

      const activeCls = String(r.club_id) === String(uiState.selectedClubId) ? " club-row-active" : "";
      return `<tr data-club-id="${escape(r.club_id)}" class="${activeCls.trim()}">
        <td class="sticky-col"><button type="button" class="club-pick-btn" data-club-pick="${escape(r.club_id)}">${escape(r.club_full)}</button>${matchBadge}<br><small class="muted">${escape(r.club)}</small>${baseLine}</td>
        ${summaryCells}
        ${cells}
      </tr>`;
    }).join("");

    const summaryColDefs = {
      overall: ["net_xgd", "Net xGD"],
      attack: ["exp_xg", "Exp xG"],
      defence: ["exp_xga", "Exp xGA"],
    };
    const [activeSortKey, activeLabel] = summaryColDefs[mode] ?? summaryColDefs.overall;
    const summaryHeaders = hasXg
      ? `${thBtn(activeSortKey, activeLabel)}${thBtn("avg_fdr", "Avg FDR")}`
      : thBtn("avg_fdr", "Avg FDR");

    wrap.innerHTML = `<div class="table-wrap matrix-wrap fdr-matrix" tabindex="0"><table>
      <thead><tr>${thBtn("club", "Club", "sticky-col")}${summaryHeaders}${weeks.map((gw) => thBtn(`gw:${gw}`, `GW${gw}`, "gw-th")).join("")}</tr></thead>
      <tbody>${body}</tbody>
    </table></div>`;
    renderClubScatter();
    renderClubDetails(false);
    applyClubLayout();
  }

  function selectClub(clubId, scroll = false) {
    uiState.selectedClubId = clubId;
    uiState.clubShareShowAll = false;
    highlightActiveRow();
    renderClubScatter();
    renderClubDetails(true);
    if (scroll) {
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      detailsEl.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
    }
  }

  for (const btn of expandBtns) {
    btn.addEventListener("click", () => {
      const target = btn.dataset.clubExpand;
      uiState.clubPanelMode = uiState.clubPanelMode === target ? "split" : target;
      applyClubLayout();
    });
  }

  let draggingClubSplit = false;
  splitHandle.addEventListener("pointerdown", (event) => {
    draggingClubSplit = true;
    splitHandle.classList.add("is-dragging");
    splitHandle.setPointerCapture(event.pointerId);
  });
  splitHandle.addEventListener("pointermove", (event) => {
    if (!draggingClubSplit) return;
    const rect = panels.getBoundingClientRect();
    const handleWidth = splitHandle.getBoundingClientRect().width || 16;
    const usable = rect.width - handleWidth;
    if (!(usable > 0)) return;
    uiState.clubSplitPct = Math.min(68, Math.max(32, ((event.clientX - rect.left - handleWidth / 2) / usable) * 100));
    applyClubLayout();
  });
  const stopClubSplitDrag = () => {
    if (!draggingClubSplit) return;
    draggingClubSplit = false;
    splitHandle.classList.remove("is-dragging");
  };
  splitHandle.addEventListener("pointerup", stopClubSplitDrag);
  splitHandle.addEventListener("pointercancel", stopClubSplitDrag);
  splitHandle.addEventListener("dblclick", () => {
    uiState.clubSplitPct = 48;
    applyClubLayout();
  });
  splitHandle.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") uiState.clubSplitPct = Math.max(32, uiState.clubSplitPct - 4);
    else if (event.key === "ArrowRight") uiState.clubSplitPct = Math.min(68, uiState.clubSplitPct + 4);
    else return;
    event.preventDefault();
    applyClubLayout();
  });

  const onClubEscape = (event) => {
    if (!panels.isConnected) {
      document.removeEventListener("keydown", onClubEscape);
      return;
    }
    if (event.key === "Escape" && uiState.clubPanelMode !== "split") {
      uiState.clubPanelMode = "split";
      applyClubLayout();
    }
  };
  document.addEventListener("keydown", onClubEscape);

  root.querySelectorAll("[data-cswindow]").forEach((btn) => {
    btn.addEventListener("click", () => {
      uiState.clubScatterWindow = btn.dataset.cswindow === "last_6" ? "last_6" : "season";
      root.querySelectorAll("[data-cswindow]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.cswindow === uiState.clubScatterWindow)));
      renderClubScatter();
    });
  });

  root.querySelectorAll("[data-csvenue]").forEach((btn) => {
    btn.addEventListener("click", () => {
      uiState.clubScatterVenue = btn.dataset.csvenue;
      root.querySelectorAll("[data-csvenue]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.csvenue === uiState.clubScatterVenue)));
      renderClubScatter();
    });
  });

  scatterFooterEl.addEventListener("change", (event) => {
    if (event.target.id === "club-diag-check") {
      uiState.clubScatterDiagonal = Boolean(event.target.checked);
      renderClubScatter();
    }
  });

  scatterWrap.addEventListener("pointerover", (event) => {
    const node = event.target.closest("[data-club-id]");
    if (!node) {
      hideScatterTooltip();
      return;
    }
    showScatterTooltip(node.dataset.clubId, node);
  });
  scatterWrap.addEventListener("pointerleave", hideScatterTooltip);
  scatterWrap.addEventListener("focusin", (event) => {
    const node = event.target.closest("[data-club-id]");
    if (!node) return;
    showScatterTooltip(node.dataset.clubId, node);
  });
  scatterWrap.addEventListener("focusout", hideScatterTooltip);
  scatterWrap.addEventListener("click", (event) => {
    const node = event.target.closest("[data-club-id]");
    if (!node) return;
    selectClub(node.dataset.clubId, false);
  });
  scatterWrap.addEventListener("keydown", (event) => {
    const node = event.target.closest(".club-node[data-club-id]");
    if (!node || (event.key !== "Enter" && event.key !== " ")) return;
    event.preventDefault();
    selectClub(node.dataset.clubId, false);
  });

  root.querySelectorAll("[data-mmode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const nextMode = btn.dataset.mmode;
      if (!MATCHUP_MODE_META[nextMode]) return;
      uiState.matchupMode = nextMode;
      uiState.fdrSort = { key: MATCHUP_MODE_META[nextMode].sortKey, dir: MATCHUP_MODE_META[nextMode].sortDir };
      root.querySelectorAll("[data-mmode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mmode === nextMode)));
      draw();
    });
  });

  wrap.addEventListener("click", (event) => {
    const sortBtnEl = event.target.closest("[data-fsort]");
    if (sortBtnEl) {
      const next = sortBtnEl.dataset.fsort;
      const modeMeta = MATCHUP_MODE_META[uiState.matchupMode] ?? MATCHUP_MODE_META.overall;
      const defaultDir = (next === "net_xgd" || next === "exp_xg" || (next.startsWith("gw:") && hasXg))
        ? (next.startsWith("gw:") ? modeMeta.sortDir : -1)
        : 1;
      uiState.fdrSort = uiState.fdrSort.key === next ? { key: next, dir: -uiState.fdrSort.dir } : { key: next, dir: defaultDir };
      draw();
      return;
    }
    const pickBtn = event.target.closest("[data-club-pick]");
    if (pickBtn) {
      selectClub(pickBtn.dataset.clubPick, true);
      return;
    }
    const clubRow = event.target.closest("tbody tr[data-club-id]");
    if (clubRow) {
      selectClub(clubRow.dataset.clubId, true);
    }
  });

  detailsEl.addEventListener("change", (event) => {
    if (event.target.id === "history-window") {
      uiState.clubHistoryWindow = Number(event.target.value);
      renderClubDetails(false);
      el("#history-window", detailsEl).focus({ preventScroll: true });
    }
    if (event.target.id === "club-detail-select") {
      selectClub(event.target.value, false);
    }
  });

  detailsEl.addEventListener("click", (event) => {
    const venueBtn = event.target.closest("[data-cvenue]");
    if (venueBtn) {
      uiState.clubVenueFilter = venueBtn.dataset.cvenue;
      renderClubDetails(false);
      return;
    }
    const metricBtn = event.target.closest("[data-cmetric]");
    if (metricBtn) {
      uiState.clubShareMetric = metricBtn.dataset.cmetric;
      renderClubDetails(false);
      return;
    }
    const windowBtn = event.target.closest("[data-cwindow]");
    if (windowBtn) {
      uiState.clubShareWindow = windowBtn.dataset.cwindow;
      uiState.clubShareShowAll = false;
      renderClubDetails(false);
      return;
    }
    if (event.target.closest("#share-show-all")) {
      uiState.clubShareShowAll = !uiState.clubShareShowAll;
      renderClubDetails(false);
      return;
    }
    const pickBtn = event.target.closest("[data-toggle-pick]");
    if (pickBtn) {
      toggleComparePlayer(Number(pickBtn.dataset.togglePick));
      renderClubDetails(false);
      return;
    }
    const playerBtn = event.target.closest("[data-player]");
    if (playerBtn) {
      inspectPlayerDetails(Number(playerBtn.dataset.player));
    }
  });

  activeViewSync = () => renderClubDetails(false);
  draw();
}

async function explorer(root) {
  const snapshot = await request("/projections.json");
  const data = await snapshot.json();
  const { players, meta } = data;
  indexPlayers(players);
  let sort = "scatterPerGameweek";
  let direction = -1;
  let preset = "summary";
  let matrixSort = { key: "horizon", dir: -1 };
  let matrixPage = 0;
  let scatterY = "perGameweek";
  let scatterMode = "total";
  let scatterCustom = [...SCATTER_GROUPS.total];
  let page = 0;
  let pickerQuery = "";
  let pickerOpen = false;
  let historyRange = "recent";
  let historyMetric = "total_points";
  const size = 30;
  const matrixPageSize = 25;
  const allWeeks = meta.unfinished_gameweeks ?? [];
  const horizons = snapshotHorizons(data);
  const explorerBudgets = availableDreamBudgets(data);
  if (!explorerBudgets.includes(uiState.explorerDreamBudget)) {
    uiState.explorerDreamBudget = explorerBudgets.includes(DEFAULT_DREAM_BUDGET) ? DEFAULT_DREAM_BUDGET : explorerBudgets[0];
  }
  if (uiState.horizonIndex >= horizons.length) uiState.horizonIndex = 0;
  const clubs = [...new Set(players.map((p) => p.team).filter(Boolean))].sort();
  const positionKeys = Object.keys(position);
  let selectedPositions = new Set();
  let selectedClubs = new Set();
  let activeFilterTray = null;
  const clubNames = new Map(players.map((player) => [player.team_id, player.team]));
  const lookup = new Map(players.map((p) => [p.id, p]));
  currentHelpContext = { model: meta.default_model };

  root.innerHTML = `<h1>Player Explorer</h1>
    <p class="muted explorer-meta">Champion ${escape(meta.default_model)} · Projections ${escape(stamp(meta.projection_generated_at))}${meta.transfer_plan_deadline ? ` · Deadline ${escape(stamp(meta.transfer_plan_deadline))}` : ""} · <span id="snapshot-age" class="snapshot-age-inline"></span> ${helpButton("explorer-projections", "Player Explorer projections")}</p>
    <div id="rail-anchor"></div>
    <div id="mobile-sticky-bar" class="mobile-sticky-bar" hidden>
      <button type="button" id="mobile-sticky-trigger" class="mobile-sticky-trigger" aria-label="Edit Player Explorer filters">
        <span class="msb-main" id="msb-main">GW${horizons[uiState.horizonIndex]?.[0] ?? ""}–${horizons[uiState.horizonIndex]?.[1] ?? ""} · xP / GW</span>
        <span class="msb-filters" id="msb-filters">All pos · All clubs</span>
        <span class="msb-edit">Filters</span>
      </button>
    </div>
    <div id="filter-sheet-backdrop" class="filter-sheet-backdrop" hidden></div>
    <section class="card control-card" aria-label="Player Explorer controls" data-drawer-open="true">
      <div class="rail-cmd-row">
        <div class="rail-horizon">
          <div class="rail-horizon-face" aria-hidden="true">
            <span id="horizon-short-label">GW ${horizons[uiState.horizonIndex]?.[0] ?? ""}–${horizons[uiState.horizonIndex]?.[1] ?? ""}</span>
            <svg viewBox="0 0 12 7" width="11" height="7" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M1 1l5 5 5-5"/></svg>
          </div>
          <select id="horizon" aria-label="Planning Horizon" ${horizons.length ? "" : "disabled"}>${
            horizons.map(([start, end], index) => option(index, start === end
              ? `Gameweek ${start}` : `Next ${end - start + 1} Gameweeks (GW ${start}–${end})`, index === uiState.horizonIndex)).join("")
            || option("", "Waiting for refresh")
          }</select>
        </div>
        <div class="rail-center-slot">
          <div class="rail-expanded-controls">
            <div class="seg rail-seg-metric" role="group" aria-label="Shared metric preset">
              <button type="button" data-smetric="total" aria-pressed="true">Total xP</button>
              <button type="button" data-smetric="attack" aria-pressed="false">Attacking</button>
              <button type="button" data-smetric="defence" aria-pressed="false">Defensive</button>
              <button type="button" data-smetric="custom" aria-pressed="false">Custom</button>
            </div>
            <div class="seg rail-seg-scale" role="group" aria-label="Metric scale">
              <button type="button" data-sy="perGameweek" aria-pressed="true">/ GW</button>
              <button type="button" data-sy="rate" aria-pressed="false">/ 90</button>
            </div>
          </div>
          <div class="rail-compact-strip">
            <button type="button" id="compact-metric-pill" class="compact-metric-pill" aria-expanded="false" aria-controls="filter-panel" title="Hover or click to expand filters">Total xP · / GW</button>
            <div id="filter-chips" class="chip-list" aria-label="Current filters"></div>
          </div>
        </div>
        <div class="picker-search-wrap">
          <svg class="picker-search-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
          <input type="search" id="picker-search" aria-label="Find player or club" placeholder="Player or club" autocomplete="off">
          <span class="picker-count-badge" id="picker-count-badge" aria-hidden="true">0/${MAX_COMPARE}</span>
          <div class="picker-dropdown" id="picker-dropdown" hidden></div>
        </div>
      </div>
      <div class="rail-drawer-clip">
        <div id="filter-panel" class="rail-drawer" role="region" aria-label="Player pool filters">
          <div class="sheet-head">
            <strong>Filters</strong>
            <div class="sheet-head-actions">
              <button type="button" id="sheet-reset" class="sheet-reset-btn">Reset</button>
              <button type="button" id="sheet-done" class="primary sheet-done-btn">Done</button>
            </div>
          </div>
          <div class="filter-fields-row">
            <button type="button" class="rail-token rail-token-btn" id="tok-pos" data-filter-tray="position" aria-expanded="false" aria-controls="filter-tray-pos">
              <span class="tk-key">Position:</span>
              <span class="tk-val" id="val-pos">All</span>
              <span class="tk-caret" aria-hidden="true">▾</span>
            </button>
            <button type="button" class="rail-token rail-token-btn" id="tok-club" data-filter-tray="club" aria-expanded="false" aria-controls="filter-tray-club">
              <span class="tk-key">Club:</span>
              <span class="tk-val" id="val-club">All</span>
              <span class="tk-caret" aria-hidden="true">▾</span>
            </button>
            <label class="rail-token rail-token-num" id="tok-price">
              <span class="tk-key">Max £m:</span>
              <input id="max-price" aria-label="Max price in £m" type="number" min="3.5" max="20" step="0.5" placeholder="Any">
            </label>
            <label class="rail-token rail-token-num" id="tok-mins">
              <span class="tk-key">Min xMins:</span>
              <input id="min-mins" aria-label="Min expected minutes" type="number" min="0" max="90" step="10" placeholder="Any">
            </label>
            <label class="rail-token rail-token-toggle" id="tok-unavail">
              <input id="hide-unavail" type="checkbox">
              <span class="tk-dot" aria-hidden="true"></span>
              <span>Hide unavailable</span>
            </label>
            <span class="rail-match-count" id="rail-match-count"></span>
            <button type="button" id="reset-filters" title="Reset filters">Reset</button>
          </div>
          <div id="filter-tray-pos" class="drawer-multi-row" role="group" aria-label="Filter by position" hidden>
            <div class="multi-tray-head">
              <span class="multi-tray-label">Position</span>
              <div class="multi-tray-actions">
                <button type="button" data-tray-all="position">Select all</button>
                <button type="button" data-tray-clear="position">Clear</button>
              </div>
            </div>
            <div class="multi-tray-chips">
              ${positionKeys.map((key) => `<button type="button" data-pos-opt="${escape(key)}" aria-pressed="false">${escape(position[key])}</button>`).join("")}
            </div>
          </div>
          <div id="filter-tray-club" class="drawer-multi-row" role="group" aria-label="Filter by club" hidden>
            <div class="multi-tray-head">
              <span class="multi-tray-label">Club</span>
              <div class="multi-tray-actions">
                <button type="button" data-tray-all="club">Select all</button>
                <button type="button" data-tray-clear="club">Clear</button>
              </div>
            </div>
            <div class="multi-tray-chips">
              ${clubs.map((c) => `<button type="button" data-club-opt="${escape(c)}" aria-pressed="false">${escape(c)}</button>`).join("")}
            </div>
          </div>
          <div id="scatter-custom-panel" class="comp-chips custom-comp-panel drawer-custom-row" role="group" aria-label="Custom scoring components" hidden>
            ${SCATTER_COMPONENTS.map(({ key, label }) => `<button type="button" data-scomp="${key}" aria-pressed="true">${escape(label)}</button>`).join("")}
          </div>
        </div>
      </div>
      <div id="mobile-filter-bar" class="mobile-filter-bar" aria-label="Filter summary">
        <div id="mobile-filter-chips" class="chip-list"></div>
        <button type="button" id="mobile-filter-open" class="mobile-filter-btn">Filters</button>
      </div>
    </section>
    <section class="card" id="workspace-card">
      <div class="title-row mb-14" id="workspace-nav">
        <div class="workspace-tabs" role="group" aria-label="Explorer workspace view">
          <button type="button" data-wtab="overview" aria-pressed="true">Overview</button>
          <button type="button" data-wtab="by-gw" aria-pressed="false">By Gameweek</button>
          <button type="button" data-wtab="details" aria-pressed="false">Details &amp; Compare (0)</button>
        </div>
        <div class="explorer-dream-ctrl" id="explorer-dream-ctrl">
          <span class="dt-ctrl-label"><i class="legend-ring legend-ring-xi" aria-hidden="true"></i>Dream Team</span>
          <div class="seg seg-soft explorer-dt-seg" role="group" aria-label="Explorer Dream Team budget">
            ${explorerBudgets.map((key) => `<button type="button" data-ebudget="${escape(key)}" aria-pressed="${key === uiState.explorerDreamBudget}">${escape(budgetLabel(key))}</button>`).join("")}
          </div>
        </div>
      </div>
      <div id="explorer-panels">
      <section id="scatter-card">
        <div class="panel-head scatter-head">
          <div class="panel-head-text">
            <h2>Value &amp; Differential Landscape</h2>
            <p class="muted sub-note">Y-axis synced to shared metric: <strong id="scatter-metric-note">Total xP / GW</strong> ${helpButton("explorer-chart", "Value and Differential Landscape")}</p>
          </div>
          <button type="button" class="panel-expand-btn" data-panel-expand="chart" aria-pressed="false" aria-label="Expand chart" title="Expand chart (Esc to restore)">⤢ Expand</button>
        </div>
        <div class="panel-bar scatter-viewbar">
          <div class="seg scatter-presets" role="group" aria-label="Camera presets">
            <button type="button" data-view="3d" aria-pressed="true">3D</button>
            <button type="button" data-view="value-price" aria-pressed="false">Value vs Price</button>
            <button type="button" data-view="value-ownership" aria-pressed="false">Value vs Own</button>
            <button type="button" data-view="ownership-price" aria-pressed="false">Own vs Price</button>
          </div>
        </div>
        <div class="panel-stage scatter-stage">
          <div class="scatter-canvas" data-scatter-canvas tabindex="0" aria-live="off"></div>
          <div class="scatter-overlay scatter-overlay-tr" role="group" aria-label="View actions">
            <button type="button" data-camera="reset" aria-label="Reset camera view" title="Reset view">↺</button>
          </div>
          <div class="scatter-overlay scatter-overlay-br" role="group" aria-label="Chart camera">
            <div class="scatter-zoom-group">
              <button type="button" data-camera="in" aria-label="Zoom in" title="Zoom in">+</button>
              <button type="button" data-camera="out" aria-label="Zoom out" title="Zoom out">−</button>
            </div>
            <div class="scatter-orbit-group">
              <button type="button" data-camera="left" aria-label="Rotate left" title="Rotate left">←</button>
              <button type="button" data-camera="up" aria-label="Tilt up" title="Tilt up">↑</button>
              <button type="button" data-camera="down" aria-label="Tilt down" title="Tilt down">↓</button>
              <button type="button" data-camera="right" aria-label="Rotate right" title="Rotate right">→</button>
            </div>
          </div>
          <div class="scatter-matches" data-scatter-matches hidden></div>
        </div>
        <div class="panel-foot scatter-footer-wrap">
          <div class="scatter-dock align-center">
            <p class="scatter-preview" data-scatter-preview></p>
          </div>
          <div class="scatter-footer">
            <div class="row-center">
              <label class="check"><input id="include-no-appearances" type="checkbox">Include players with no season minutes</label>
              <label class="check"><input id="dream-focus" type="checkbox" disabled><span id="dream-focus-label">Focus Dream Team</span></label>
            </div>
            <p class="notice" data-scatter-status role="status"></p>
          </div>
          <div class="legend-row">
            <span class="legend-item"><i class="legend-dot dot-amber"></i>GKP</span>
            <span class="legend-item"><i class="legend-dot dot-emerald"></i>DEF</span>
            <span class="legend-item"><i class="legend-dot dot-blue"></i>MID</span>
            <span class="legend-item"><i class="legend-dot dot-coral"></i>FWD</span>
            <span class="legend-item"><i class="legend-ring legend-ring-xi"></i>Dream Team XI</span>
            <span class="legend-item"><i class="legend-ring legend-ring-bench"></i>Dream Team bench</span>
            <span class="legend-item"><i class="legend-ring legend-ring-selected"></i>Selected / Compare</span>
            <span class="legend-item">Dot area = projected mins / GW (up to 90)</span>
          </div>
          <p class="scatter-hint muted">Drag to orbit · Scroll or pinch to zoom · Shift-drag to pan · Double-click to reset</p>
        </div>
      </section>
      <div id="split-handle" class="split-handle" role="separator" tabindex="0" aria-orientation="vertical" aria-valuemin="30" aria-valuemax="70" aria-valuenow="55" aria-label="Resize chart and table panels" title="Drag to resize · Double-click to reset 55/45"></div>
      <div id="results-panel">
        <div class="panel-head results-title-row">
          <div class="panel-head-text">
            <h2>Player Pool</h2>
            <p class="muted sub-note" id="results-subtitle">Forward projections across selected Planning Horizon</p>
          </div>
          <button type="button" class="panel-expand-btn" data-panel-expand="table" aria-pressed="false" aria-label="Expand table" title="Expand table (Esc to restore)">⤢ Expand</button>
        </div>
        <div class="panel-bar results-bar">
          <div class="seg seg-soft preset-tabs" role="group" aria-label="Table columns" id="preset-seg">
            <button type="button" data-preset="summary" class="active" title="Summary overview">Summary</button>
            <button type="button" data-preset="reality" title="Actuals vs Opta underlying vs forward xP">Reality Check</button>
            <button type="button" data-preset="components" title="All 8 projected xP components">Components</button>
            <button type="button" data-preset="underlyingAttack" title="Underlying attacking volume and rates">Attack</button>
            <button type="button" data-preset="underlyingDefence" title="Underlying defensive volume, saves, and DefCon">Defence</button>
          </div>
        </div>
        <div class="panel-stage" id="workspace-body"></div>
        <div class="panel-foot paging-bar" id="paging"></div>
      </div></div>
    </section>`;

  mountSnapshotAge(root, meta);
  const horizon = el("#horizon", root);
  const workspaceBody = el("#workspace-body", root);
  const paging = el("#paging", root);
  const pickerInput = el("#picker-search", root);
  const pickerDropdown = el("#picker-dropdown", root);
  const panels = el("#explorer-panels", root);
  const splitHandle = el("#split-handle", root);
  const resultsTitleRow = el(".results-title-row", root);
  const resultsBar = el(".results-bar", root);
  const resultsSubtitle = el("#results-subtitle", root);
  const expandBtns = [...root.querySelectorAll("[data-panel-expand]")];
  let expandedPanel = null;
  let splitPct = 55;
  let stickyObserver = null;

  function updateStickyOverviewCols() {
    const wrap = el(".overview-table-wrap", workspaceBody);
    const tbl = wrap?.querySelector("table");
    if (!tbl) return;
    const ths = tbl.querySelectorAll("thead th");
    if (ths.length < 4) return;
    let left = 0;
    for (let i = 0; i < 3; i++) {
      left += Math.round(ths[i].getBoundingClientRect().width);
      wrap.style.setProperty(`--sticky-left-${i + 1}`, `${left}px`);
    }
  }

  function observeOverviewTable(wrap) {
    stickyObserver?.disconnect();
    stickyObserver = null;
    if (!wrap || typeof ResizeObserver === "undefined") return;
    const tbl = wrap.querySelector("table");
    if (!tbl) return;
    stickyObserver = new ResizeObserver(() => updateStickyOverviewCols());
    stickyObserver.observe(tbl);
  }

  function applyLayout() {
    const overview = uiState.explorerTab === "overview";
    panels.dataset.mode = overview && expandedPanel ? expandedPanel : "split";
    panels.style.setProperty("--split-chart", `${splitPct}fr`);
    panels.style.setProperty("--split-table", `${100 - splitPct}fr`);
    splitHandle.hidden = !overview || expandedPanel !== null;
    splitHandle.setAttribute("aria-valuenow", String(Math.round(splitPct)));
    for (const btn of expandBtns) {
      const target = btn.dataset.panelExpand;
      const isExp = expandedPanel === target;
      const noun = target === "chart" ? "chart" : "table";
      btn.setAttribute("aria-pressed", String(isExp));
      btn.setAttribute("aria-label", isExp ? `Restore split from ${noun}` : `Expand ${noun}`);
      btn.title = isExp ? "Return to split view (Esc)" : `Expand ${noun} (Esc to restore)`;
      btn.textContent = isExp ? "⤡ Split" : "⤢ Expand";
    }
    requestAnimationFrame(updateStickyOverviewCols);
  }

  for (const btn of expandBtns) {
    btn.addEventListener("click", () => {
      expandedPanel = expandedPanel === btn.dataset.panelExpand ? null : btn.dataset.panelExpand;
      applyLayout();
    });
  }

  let draggingSplit = false;
  splitHandle.addEventListener("pointerdown", (event) => {
    draggingSplit = true;
    splitHandle.classList.add("is-dragging");
    splitHandle.setPointerCapture(event.pointerId);
  });
  splitHandle.addEventListener("pointermove", (event) => {
    if (!draggingSplit) return;
    const rect = panels.getBoundingClientRect();
    const handleWidth = splitHandle.getBoundingClientRect().width || 14;
    const usable = rect.width - handleWidth;
    if (!(usable > 0)) return;
    splitPct = Math.min(70, Math.max(30, ((event.clientX - rect.left - handleWidth / 2) / usable) * 100));
    applyLayout();
  });
  const stopSplitDrag = () => {
    if (!draggingSplit) return;
    draggingSplit = false;
    splitHandle.classList.remove("is-dragging");
  };
  splitHandle.addEventListener("pointerup", stopSplitDrag);
  splitHandle.addEventListener("pointercancel", stopSplitDrag);
  splitHandle.addEventListener("dblclick", () => {
    splitPct = 55;
    applyLayout();
  });
  splitHandle.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") splitPct = Math.max(30, splitPct - 5);
    else if (event.key === "ArrowRight") splitPct = Math.min(70, splitPct + 5);
    else return;
    event.preventDefault();
    applyLayout();
  });

  const onEscapeKey = (event) => {
    if (!root.isConnected) {
      document.removeEventListener("keydown", onEscapeKey);
      return;
    }
    if (event.key !== "Escape") return;
    if (activeFilterTray) {
      activeFilterTray = null;
      syncFilterTrays();
      return;
    }
    if (sheetOpen) {
      setSheetOpen(false);
      return;
    }
    if (railClickOpen || railHoverOpen) {
      railClickOpen = false;
      railHoverOpen = false;
      syncRailCompact();
      return;
    }
    if (expandedPanel) {
      expandedPanel = null;
      applyLayout();
    }
  };
  document.addEventListener("keydown", onEscapeKey);

  const onResizeSticky = () => {
    if (!root.isConnected) {
      window.removeEventListener("resize", onResizeSticky);
      stickyObserver?.disconnect();
      return;
    }
    if (window.innerWidth >= 720 && sheetOpen) setSheetOpen(false);
    syncRailCompact();
    updateStickyOverviewCols();
  };
  window.addEventListener("resize", onResizeSticky);

  const scatterMetricNote = el("#scatter-metric-note", root);
  const customPanel = el("#scatter-custom-panel", root);

  const rail = el(".control-card", root);
  const filterPanel = el("#filter-panel", rail);
  const sheetBackdrop = el("#filter-sheet-backdrop", root);
  const mobileStickyBar = el("#mobile-sticky-bar", root);
  const mobileStickyTrigger = el("#mobile-sticky-trigger", root);
  const msbMain = el("#msb-main", root);
  const msbFilters = el("#msb-filters", root);
  const mobileFilterOpenBtn = el("#mobile-filter-open", root);
  const sheetDoneBtn = el("#sheet-done", rail);
  const sheetResetBtn = el("#sheet-reset", rail);
  const compactMetricPill = el("#compact-metric-pill", rail);
  const horizonShortLabel = el("#horizon-short-label", rail);
  const railMatchCount = el("#rail-match-count", rail);
  const pickerCountBadge = el("#picker-count-badge", rail);

  let pageScrolled = false;
  let tableScrolled = false;
  let railHoverOpen = false;
  let railClickOpen = false;
  let hoverOpenTimer = null;
  let hoverCloseTimer = null;
  let pointerInsideRail = false;
  let sheetOpen = false;

  const isMobileWidth = () => window.innerWidth < 720;

  function setSheetOpen(open) {
    sheetOpen = Boolean(open && isMobileWidth());
    if (!sheetOpen) {
      activeFilterTray = null;
      syncFilterTrays();
    }
    filterPanel.classList.toggle("sheet-open", sheetOpen);
    sheetBackdrop.hidden = !sheetOpen;
    document.body.classList.toggle("has-filter-sheet", sheetOpen);
  }

  function syncFilterTrays() {
    const posTray = el("#filter-tray-pos", rail);
    const clubTray = el("#filter-tray-club", rail);
    const posBtn = el("#tok-pos", rail);
    const clubBtn = el("#tok-club", rail);
    const posOpen = activeFilterTray === "position";
    const clubOpen = activeFilterTray === "club";
    if (posTray) posTray.hidden = !posOpen;
    if (clubTray) clubTray.hidden = !clubOpen;
    if (posBtn) {
      posBtn.classList.toggle("is-open", posOpen);
      posBtn.setAttribute("aria-expanded", String(posOpen));
      const caret = el(".tk-caret", posBtn);
      if (caret) caret.textContent = posOpen ? "▴" : "▾";
    }
    if (clubBtn) {
      clubBtn.classList.toggle("is-open", clubOpen);
      clubBtn.setAttribute("aria-expanded", String(clubOpen));
      const caret = el(".tk-caret", clubBtn);
      if (caret) caret.textContent = clubOpen ? "▴" : "▾";
    }
  }

  function compactMetricText() {
    const scale = scatterY === "rate" ? "/ 90" : "/ GW";
    const name = {
      total: "Total xP",
      attack: "Attacking",
      defence: "Defensive",
      custom: `Custom (${scatterCustom.length})`,
    }[scatterMode];
    return `${name} · ${scale}`;
  }

  function compactHorizonText() {
    const pair = horizons[Number(horizon.value)] ?? horizons[0];
    if (!pair) return "Waiting";
    return pair[0] === pair[1] ? `GW ${pair[0]}` : `GW ${pair[0]}–${pair[1]}`;
  }

  function syncRailCompact() {
    const mobile = isMobileWidth();
    const scrolled = !mobile && (pageScrolled || tableScrolled);
    const drawerOpen = !mobile && (!scrolled || railHoverOpen || railClickOpen);
    const compact = !mobile && scrolled && !railHoverOpen && !railClickOpen;
    rail.classList.toggle("compact", compact);
    rail.classList.toggle("is-scrolled", scrolled);
    rail.classList.toggle("is-expanded-overlay", scrolled && (railHoverOpen || railClickOpen));
    rail.classList.toggle("has-custom", scatterMode === "custom");
    rail.dataset.drawerOpen = String(drawerOpen);
    compactMetricPill.textContent = compactMetricText();
    compactMetricPill.setAttribute("aria-expanded", String(drawerOpen));
    horizonShortLabel.textContent = compactHorizonText();
    mobileStickyBar.hidden = !(mobile && pageScrolled);
    msbMain.textContent = `${compactHorizonText().replace(" ", "")} · ${compactMetricText()}`;
  }

  function scheduleHoverClose(delay = 240) {
    clearTimeout(hoverOpenTimer);
    clearTimeout(hoverCloseTimer);
    hoverCloseTimer = setTimeout(() => {
      if (!rail.isConnected) return;
      if (pointerInsideRail || pickerOpen) return;
      if (rail.contains(document.activeElement) && /^(INPUT|SELECT)$/.test(document.activeElement.tagName)) return;
      railHoverOpen = false;
      if (!railClickOpen) {
        activeFilterTray = null;
        syncFilterTrays();
      }
      syncRailCompact();
    }, delay);
  }

  mobileFilterOpenBtn.addEventListener("click", () => setSheetOpen(true));
  mobileStickyTrigger.addEventListener("click", () => setSheetOpen(true));
  sheetDoneBtn.addEventListener("click", () => setSheetOpen(false));
  sheetBackdrop.addEventListener("click", () => setSheetOpen(false));

  function scheduleHoverOpen() {
    clearTimeout(hoverCloseTimer);
    clearTimeout(hoverOpenTimer);
    hoverOpenTimer = setTimeout(() => {
      if (!pointerInsideRail || !rail.isConnected) return;
      railHoverOpen = true;
      syncRailCompact();
    }, 120);
  }
  rail.addEventListener("pointerenter", (event) => {
    if (event.pointerType !== "mouse" || isMobileWidth()) return;
    pointerInsideRail = true;
    clearTimeout(hoverCloseTimer);
    if (!rail.classList.contains("compact")) return;
    if (document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-reset]")) return;
    scheduleHoverOpen();
  });
  rail.addEventListener("pointerover", (event) => {
    if (event.pointerType !== "mouse" || !pointerInsideRail || railHoverOpen || isMobileWidth()) return;
    if (!rail.classList.contains("compact") || event.target.closest("[data-reset]")) return;
    scheduleHoverOpen();
  });
  rail.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "mouse") return;
    pointerInsideRail = false;
    scheduleHoverClose(240);
  });
  rail.addEventListener("focusin", (event) => {
    if (isMobileWidth() || event.target.closest?.("[data-reset], [data-focus-filter], #compact-metric-pill")) return;
    if (pageScrolled || tableScrolled) {
      clearTimeout(hoverCloseTimer);
      railHoverOpen = true;
      syncRailCompact();
    }
  });
  rail.addEventListener("focusout", () => {
    if (!isMobileWidth()) scheduleHoverClose(140);
  });

  compactMetricPill.addEventListener("click", (event) => {
    event.stopPropagation();
    if (railClickOpen && (pageScrolled || tableScrolled)) {
      railClickOpen = false;
      railHoverOpen = false;
    } else {
      railClickOpen = true;
    }
    syncRailCompact();
  });

  rail.addEventListener("click", (event) => {
    if (!rail.classList.contains("compact")) return;
    if (event.target.closest("[data-reset], [data-focus-filter], #horizon, .picker-search-wrap, #compact-metric-pill")) return;
    railClickOpen = true;
    syncRailCompact();
  });

  const onOutsideRail = (event) => {
    if (!rail.isConnected) {
      document.removeEventListener("click", onOutsideRail);
      clearTimeout(hoverOpenTimer);
      clearTimeout(hoverCloseTimer);
      document.body.classList.remove("has-filter-sheet");
      return;
    }
    if ((railClickOpen || railHoverOpen || activeFilterTray) && !rail.contains(event.target)) {
      railClickOpen = false;
      railHoverOpen = false;
      activeFilterTray = null;
      syncFilterTrays();
      syncRailCompact();
    }
  };
  document.addEventListener("click", onOutsideRail);

  if (root.isConnected) {
    const compactOffsetMq = window.matchMedia("(max-width: 820px)");
    const bindRailObserver = () => {
      railObserver?.disconnect();
      const topOffset = compactOffsetMq.matches ? 46 : 65;
      railObserver = new IntersectionObserver(([entry]) => {
        pageScrolled = !entry.isIntersecting && entry.boundingClientRect.top < topOffset;
        if (!pageScrolled && !tableScrolled) {
          railClickOpen = false;
          railHoverOpen = false;
        }
        syncRailCompact();
      }, { rootMargin: `-${topOffset}px 0px 0px` });
      railObserver.observe(el("#rail-anchor", root));
    };
    bindRailObserver();
    compactOffsetMq.addEventListener("change", () => {
      if (!rail.isConnected) return;
      bindRailObserver();
    });
  }
  workspaceBody.addEventListener("scroll", ({ target }) => {
    if (!target.matches(".table-wrap, .matrix-wrap")) return;
    if (target.classList.contains("overview-table-wrap")) {
      target.classList.toggle("is-scrolled-x", target.scrollLeft > 4);
    }
    const scrolled = target.scrollTop > (tableScrolled ? 4 : 48);
    if (scrolled === tableScrolled) return;
    tableScrolled = scrolled;
    syncRailCompact();
  }, true);

  const weeks = () => horizonWeeks(allWeeks, horizons, Number(horizon.value));
  const activeScatterKeys = () => scatterMode === "custom" ? scatterCustom : SCATTER_GROUPS[scatterMode];
  const metricLabel = () => scatterMetricLabel(activeScatterKeys(), scatterY);

  function dreamSets(selected) {
    const first = selected[0];
    const last = selected.at(-1);
    const result = resolveProjectedDreamTeam(data, first, last, uiState.explorerDreamBudget);
    const playersSet = new Set(result?.player_ids ?? []);
    const roles = new Map();
    if (result) {
      const squad = result.player_ids.map((id) => lookup.get(id)).filter(Boolean);
      const xi = pickStartingXI(squad, selected, result);
      for (const p of xi.starters) roles.set(p.id, "XI");
      for (const p of xi.bench) roles.set(p.id, "Bench");
    }
    return { playersSet, roles };
  }

  function cellMetricValue(cell, keys) {
    if (!cell || !keys.length) return null;
    let sum = 0;
    for (const k of keys) {
      const v = cell[COMPONENT_TO_RAW[k]];
      if (!Number.isFinite(v)) return null;
      sum += v;
    }
    if (scatterY === "rate") {
      return Number.isFinite(cell.xmins) && cell.xmins > 0 ? sum / (cell.xmins / 90) : null;
    }
    return sum;
  }

  function windowMetricValue(player, selected, keys) {
    const cells = selected.map((w) => player.weeks?.[w]);
    if (!cells.length || !keys.length) return null;
    if (scatterY === "rate") {
      if (!cells.every((c) => c && Number.isFinite(c.xmins))) return null;
      const totalMins = cells.reduce((acc, c) => acc + c.xmins, 0);
      if (totalMins <= 0) return null;
      let total = 0;
      for (const c of cells) {
        for (const k of keys) {
          const v = c[COMPONENT_TO_RAW[k]];
          if (!Number.isFinite(v)) return null;
          total += v;
        }
      }
      return total / (totalMins / 90);
    }
    const vals = cells.map((c) => cellMetricValue(c, keys));
    return vals.every(Number.isFinite) ? vals.reduce((acc, v) => acc + v, 0) : null;
  }

  function playerComponentEntries(p, selected) {
    return Object.entries(components).map(([key, label]) => {
      const values = selected.map((week) => p.weeks[week]?.[key]);
      return { key, label, value: values.length && values.every(Number.isFinite) ? values.reduce((a, b) => a + b, 0) : null };
    });
  }

  let hoveredRow;
  const scatter = mountExplorerScatter(el("#scatter-card", root), {
    onHover(id) {
      const row = id && el(`[data-player="${id}"]`, workspaceBody)?.closest("tr");
      if (hoveredRow === row) return;
      hoveredRow?.classList.remove("linked-hover");
      hoveredRow = row;
      row?.classList.add("linked-hover");
    },
    onSelect(id) {
      if (id == null) return;
      toggleComparePlayer(id);
      draw();
    },
  });

  let hoveredPoint;
  function highlightPoint(row) {
    hoveredPoint?.classList.remove("linked-hover");
    const id = row?.querySelector("[data-player]")?.dataset.player;
    hoveredPoint = id && el(`[data-point="${id}"]`, panels);
    hoveredPoint?.classList.add("linked-hover");
  }
  workspaceBody.addEventListener("pointerover", event => highlightPoint(event.target.closest("tr")));
  workspaceBody.addEventListener("pointerleave", () => highlightPoint(null));

  function filteredRows(selected) {
    const maxPriceRaw = el("#max-price", root).value;
    const maxPrice = maxPriceRaw === "" ? Infinity : Number(maxPriceRaw);
    const minMins = Number(el("#min-mins", root).value) || 0;
    const hideUnavail = el("#hide-unavail", root).checked;
    const keys = activeScatterKeys();
    return players
      .map((p) => {
        const base = { ...p, minutes_played: p.minutes, ...totals(p, selected) };
        const sv = computeScatterValue(base, scatterMode, keys, selected.length);
        const matrixTotal = windowMetricValue(p, selected, keys);
        const matrixGw = {};
        for (const gw of selected) matrixGw[gw] = cellMetricValue(p.weeks?.[gw], keys);
        return {
          ...base, matrixTotal, matrixGw,
          metricValue: sv.perGameweek != null && p.price > 0 ? sv.perGameweek / p.price : null,
          scatterTotal: sv.total, scatterPerGameweek: sv.perGameweek, scatterRate: sv.rate,
        };
      })
      .filter((p) => matchesMultiSelect(p.pos, selectedPositions, positionKeys)
        && matchesMultiSelect(p.team, selectedClubs, clubs)
        && (maxPrice === Infinity || (Number.isFinite(p.price) && p.price <= maxPrice))
        && ((p.minutes ?? 0) >= minMins || uiState.selectedIds.includes(p.id))
        && (!hideUnavail || !p.status || p.status === "a" || p.status === "d"));
  }

  function renderPickerState() {
    const count = uiState.selectedIds.length;
    pickerInput.placeholder = "Player or club";
    pickerCountBadge.textContent = `${count}/${MAX_COMPARE}`;
    pickerCountBadge.classList.toggle("has-picks", count > 0);
    pickerCountBadge.classList.toggle("is-full", count >= MAX_COMPARE);
    el('[data-wtab="details"]', root).textContent = `Details & Compare (${count})`;
  }

  function renderPickerDropdown() {
    if (!pickerOpen) {
      pickerDropdown.hidden = true;
      return;
    }
    const matches = searchPlayers(players, pickerQuery).slice(0, 12);
    pickerDropdown.innerHTML = matches.map((p) => {
      const picked = uiState.selectedIds.includes(p.id);
      return `<button type="button" class="picker-option${picked ? " is-picked" : ""}" data-pick="${p.id}">
        <span>${posPill(p.pos)} <strong>${escape(p.name)}</strong> <small class="muted">${escape(p.team)} · £${number(p.price, 1)}m</small></span>
        <small>${picked ? "✓ Selected" : "Add"}</small>
      </button>`;
    }).join("") || `<div class="muted picker-empty">No players found</div>`;
    pickerDropdown.hidden = false;
  }

  function sortBtn(key, label, activeKey, activeDir, attr) {
    const icon = activeKey === key ? (activeDir < 0 ? " ↓" : " ↑") : "";
    return `<button type="button" class="sort-btn${activeKey === key ? " is-sorted" : ""}" ${attr}="${key}" aria-label="Sort by ${escape(label)}">${escape(label)}${icon}</button>`;
  }

  function renderOverview(rows, selected, dreamPlayers) {
    const metric = { total: "xP", attack: "Att xP", defence: "Def xP", custom: "Custom xP" }[scatterMode];
    const sorted = compareValues(rows, sort, direction);
    const pagesCount = Math.max(1, Math.ceil(sorted.length / size));
    page = Math.min(page, pagesCount - 1);
    const shown = sorted.slice(page * size, (page + 1) * size);
    const identity = [["name", "Player"], ["pos", "Pos"], ["team", "Club"], ["price", "Price"],
      ["scatterTotal", metric], ["scatterPerGameweek", metric + " / GW"], ["scatterRate", metric + " / 90"]];
    const ownership = ["ownership_pct", "Own %"];
    const projectedMinutes = ["minutes", "xMins / GW"];
    const projected = [
      ["xpAppearance", "xP Appearance"], ["xpGoals", "xP Goals"], ["xpAssists", "xP Assists"],
      ["xpCs", "xP CS"], ["xpConceded", "xP Conceded"], ["xpDefcon", "xP DefCon"],
      ["xpSaves", "xP Saves"], ["xpBonus", "xP Bonus"],
    ];
    const appearances = [["apps", "Apps"], ["actual_starts", "Starts"], ["actual_minutes", "Actual mins"]];
    const attackRates = [
      ["goals", "Goals"], ["xg", "xG"], ["assists", "Assists"], ["xa", "xA"], ["gi", "GI"], ["xgi", "xGI"],
    ].flatMap(([key, label]) => [[`actual_${key}`, label], [`${key}_per_90`, `${label} / 90`], [`${key}_per_app`, `${label} / App`]]);
    const defenceRates = [
      ["actual_clean_sheets", "CS"], ["cs_rate", "CS %"], ["actual_goals_conceded", "GC"], ["gc_per_90", "GC / 90"],
      ["actual_xgc", "xGC"], ["xgc_per_90", "xGC / 90"], ["actual_saves", "Saves"],
      ["saves_per_90", "Saves / 90"], ["saves_per_app", "Saves / App"],
    ];
    const defconAverage = ["defcon_per_app", "Avg defensive contributions / app"];
    const presets = {
      summary: [["metricValue", metric + "/GW per £m"], ["xpGi", "xP GI"], ["xpCs", "xP CS"],
        projectedMinutes, ["fixtures", "Next fixtures"], ownership],
      reality: [...appearances, projectedMinutes, ["pts_per_90", "Pts / 90"],
        ["actual_goals", "Goals"], ["actual_xg", "xG"], ["xpGoals", "xP Goals"],
        ["actual_assists", "Assists"], ["actual_xa", "xA"], ["xpAssists", "xP Assists"],
        ["actual_gi", "GI"], ["actual_xgi", "xGI"], ["xpGi", "xP GI"],
        ["actual_clean_sheets", "CS"], ["actual_xgc", "xGC"], ["xpCs", "xP CS"]],
      components: [
        ["xpGi", "xP GI"], ...projected, projectedMinutes, ownership,
      ],
      underlyingAttack: [...appearances, ...attackRates],
      underlyingDefence: [...appearances, ...defenceRates, defconAverage],
    };
    const columns = [...identity, ...presets[preset]];
    const nameCell = (p) => {
      const picked = uiState.selectedIds.includes(p.id);
      const dreamTitle = `Dream Team (${budgetLabel(uiState.explorerDreamBudget)})`;
      return `<button type="button" class="link" data-player="${p.id}" aria-label="${escape(`${p.full_name || p.name} · ${p.team} · ${position[p.pos] || p.pos}`)}">${escape(p.name)}</button>${availFlag(p)}${dreamPlayers.has(p.id) ? `<span class="pill dream-pill" title="${escape(dreamTitle)}">Dream</span>` : ""}<button type="button" class="table-select-btn${picked ? " is-selected" : ""}" data-toggle-pick="${p.id}" aria-label="${picked ? "Remove" : "Compare"} ${escape(p.name)}">${picked ? "✓" : "+"}</button>`;
    };
    const formats = {
      name: nameCell,
      pos: (p) => posPill(p.pos),
      team: (p) => escape(p.team),
      price: (p) => Number.isFinite(p.price) ? `£${number(p.price, 1)}m` : "—",
      scatterPerGameweek: (p) => `<span class="fdr-pill ${xpHeatClass(p.scatterPerGameweek)}">${number(p.scatterPerGameweek, 2)}</span>`,
      minutes: (p) => number(p.minutes, 1),
      fixtures: (p) => fixturePills(p, selected, 4),
      ownership_pct: (p) => percent(p.ownership_pct),
      cs_rate: (p) => percent(p.cs_rate),
      pts_per_90: (p) => number((p.minutes_played ?? p.actual_minutes) > 0 ? p.pts_per_90 : null, 2),
    };
    const counts = new Set(["apps", "actual_starts", "actual_minutes", "actual_goals", "actual_assists",
      "actual_gi", "actual_clean_sheets", "actual_goals_conceded", "actual_saves"]);
    const headers = columns.map(([key, label]) => key === "fixtures" ? label : sortBtn(key, label, sort, direction, "data-sort"));
    const bodyRows = shown.map((p) => {
      const cells = columns.map(([key]) => formats[key] ? formats[key](p) : number(p[key], counts.has(key) ? 0 : 2));
      return uiState.selectedIds.includes(p.id) ? { cls: "highlight-row", cells } : cells;
    });
    const isScopePreset = ["reality", "underlyingAttack", "underlyingDefence"].includes(preset);
    resultsSubtitle.textContent = isScopePreset
      ? "Completed club fixtures · FPL Pts / 90 uses season totals"
      : `${sorted.length} matching players · Click column to sort`;
    resultsSubtitle.title = isScopePreset
      ? "Match stats use completed fixtures for the current club where available. FPL Points / 90 uses season totals."
      : "";
    workspaceBody.innerHTML = shown.length ? table(headers, bodyRows) : empty("No matching players.");
    const overviewWrap = workspaceBody.querySelector(".table-wrap");
    observeOverviewTable(overviewWrap);
    if (overviewWrap) {
      overviewWrap.classList.add("overview-table-wrap");
      overviewWrap.classList.toggle("is-scrolled-x", overviewWrap.scrollLeft > 4);
      requestAnimationFrame(updateStickyOverviewCols);
    }
    if (scatterMode === "custom") {
      const description = SCATTER_COMPONENTS.filter(c => scatterCustom.includes(c.key)).map(c => c.label).join(" + ");
      workspaceBody.querySelectorAll("[data-sort^=scatter], [data-sort=metricValue]").forEach(b => { b.title = description; });
    }
    paging.innerHTML = pagesCount > 1
      ? `<small class="muted">Page ${page + 1} of ${pagesCount} · ${sorted.length} players</small><div class="row-center"><button type="button" data-page="-1" ${page === 0 ? "disabled" : ""}>Previous</button><button type="button" data-page="1" ${page + 1 === pagesCount ? "disabled" : ""}>Next</button></div>`
      : `<small class="muted">${sorted.length} players</small>`;
  }

  function renderByGameweek(rows, selected) {
    const { key, dir } = matrixSort;
    const sorted = compareValues(rows, key, dir, (p) => {
      if (key === "horizon") return p.matrixTotal;
      if (key.startsWith("gw:")) return p.matrixGw[Number(key.slice(3))];
      return p[key];
    });
    const pagesCount = Math.max(1, Math.ceil(sorted.length / matrixPageSize));
    matrixPage = Math.min(matrixPage, pagesCount - 1);
    const shown = sorted.slice(matrixPage * matrixPageSize, (matrixPage + 1) * matrixPageSize);
    const thBtn = (k, label, cls = "") => `<th scope="col" class="${cls}${key === k ? " sorted-col" : ""}">${sortBtn(k, label, key, dir, "data-msort")}</th>`;
    const body = shown.map((p, idx) => {
      const rank = matrixPage * matrixPageSize + idx + 1;
      const picked = uiState.selectedIds.includes(p.id);
      const cells = selected.map((gw) => {
        const val = p.matrixGw[gw];
        const cell = p.weeks?.[gw];
        const tier = fdrTier(cell?.difficulty);
        const opp = shortFixture(cell);
        const heat = scatterMode === "total" && scatterY === "perGameweek" ? xpHeatClass(val) : "";
        return `<td class="matrix-cell ${heat}"><span class="mc-val">${number(val, 2)}</span><span class="mc-opp ${tier.cls}">${escape(opp)}</span></td>`;
      }).join("");
      return `<tr class="${picked ? "highlight-row" : ""}">
        <td class="sticky-col">
          <span class="rank-badge">#${rank}</span>
          <button type="button" class="link" data-player="${p.id}">${escape(p.name)}</button>
          <div class="matrix-player-meta">
            ${posPill(p.pos)}<small class="muted">${escape(p.team)} · £${number(p.price, 1)}m</small>${availFlag(p)}
            <button type="button" class="table-select-btn${picked ? " is-selected" : ""}" data-toggle-pick="${p.id}" aria-label="${picked ? "Remove" : "Compare"} ${escape(p.name)}">${picked ? "✓" : "+"}</button>
          </div>
        </td>
        <td class="ta-c-bold">${number(p.matrixTotal, 2)}</td>
        ${cells}
      </tr>`;
    }).join("");
    workspaceBody.innerHTML = `<p class="muted sub-note mb-8">Ranked by <strong>${escape(metricLabel())}</strong> · Click any Gameweek header to rank players for that week</p>
      <div class="table-wrap matrix-wrap" tabindex="0"><table>
        <thead><tr>${thBtn("name", "Player", "sticky-col")}${thBtn("horizon", scatterY === "rate" ? "Horizon / 90" : "Horizon Total", "gw-th")}${selected.map((gw) => thBtn(`gw:${gw}`, `GW${gw}`, "gw-th")).join("")}</tr></thead>
        <tbody>${body || `<tr><td colspan="${selected.length + 2}" class="muted">No matching players.</td></tr>`}</tbody>
      </table></div>`;
    paging.innerHTML = pagesCount > 1
      ? `<small class="muted">Page ${matrixPage + 1} of ${pagesCount} · ${sorted.length} players</small><div class="row-center"><button type="button" data-mpage="-1" ${matrixPage === 0 ? "disabled" : ""}>Previous</button><button type="button" data-mpage="1" ${matrixPage + 1 === pagesCount ? "disabled" : ""}>Next</button></div>`
      : `<small class="muted">${sorted.length} players</small>`;
  }

  function historyControls(compare, fullAvailable) {
    return `<div class="row-center mb-8">
      <label>History <select id="history-range">
        ${option("recent", compare ? "Last 6 completed Gameweeks" : "Last 6 completed fixtures", historyRange === "recent" || !fullAvailable)}
        ${fullAvailable ? option("full", "Full season", historyRange === "full") : ""}
      </select></label>
      ${compare ? `<label>Metric <select id="history-metric">
        ${Object.entries(historyMetrics).map(([key, label]) => option(key, label, historyMetric === key)).join("")}
      </select></label>` : ""}
    </div>`;
  }

  function renderDetailsCompare(selected) {
    paging.innerHTML = "";
    const picked = uiState.selectedIds.map((id) => lookup.get(id)).filter(Boolean);
    if (!picked.length) {
      workspaceBody.innerHTML = `<div class="details-empty">
        <h3>Details &amp; Compare</h3>
        <p class="muted">Select 1 player for the full projection &amp; Reality Check breakdown, or 2–${MAX_COMPARE} players for side-by-side comparison. Use the searchable picker above or click <strong>+</strong> / any player name.</p>
        <button type="button" id="sample-compare">Compare top 2 players</button>
      </div>`;
      return;
    }

    if (picked.length === 1) {
      const p = picked[0];
      const t = totals(p, selected);
      const peers = players.filter((pl) => pl.pos === p.pos).map((pl) => ({ id: pl.id, ...totals(pl, selected) }));
      peers.sort((a, b) => (b.xp ?? -Infinity) - (a.xp ?? -Infinity));
      const rank = t.xp === null ? 0 : peers.findIndex((pl) => pl.id === p.id) + 1;
      const avgVal = peers.filter((pl) => pl.value != null).reduce((acc, pl, _, arr) => acc + pl.value / arr.length, 0);
      const compEntries = Object.entries(components).map(([key, label]) => {
        const values = selected.map((week) => p.weeks[week]?.[key]);
        return { key, label, value: values.length && values.every(Number.isFinite) ? values.reduce((a, b) => a + b, 0) : null };
      });
      const gwRows = selected.map((gw) => {
        const cell = p.weeks[gw];
        return { gw, fixture: formatScheduledFixture(cell).text, difficulty: cell?.difficulty, xp: cell?.total_xp, xmins: cell?.xmins };
      });
      const banner = p.status && p.status !== "a"
        ? `<div class="${p.status === "d" ? "warn-banner" : "danger-banner"}"><b>${escape(statusLabel[p.status] || p.status)}</b>${p.chance != null ? ` (${p.chance}% chance)` : ""}${p.news ? ` · ${escape(p.news)}` : ""}</div>`
        : p.news ? `<p class="muted">${escape(p.news)}</p>` : "";
      const badges = [
        rank > 0 && rank <= 3 ? `<span class="verdict-badge verdict-good">#${rank} ${position[p.pos]}</span>` : "",
        t.value != null && avgVal > 0 && t.value >= avgVal * 1.1 ? `<span class="verdict-badge verdict-good">High Value</span>` : "",
        t.minutes >= 80 ? `<span class="verdict-badge verdict-good">High projected minutes</span>`
          : t.minutes != null && t.minutes < 60 ? `<span class="verdict-badge verdict-warn">Minutes Risk</span>` : "",
      ].filter(Boolean).join(" ");
      const actMins = p.actual_minutes;
      const seasonMins = p.minutes ?? actMins;
      const proj90 = (v) => (t.minutes > 0 && selected.length && Number.isFinite(v) ? 90 * v / (t.minutes * selected.length) : null);
      const act90 = (v) => (actMins > 0 && Number.isFinite(v) ? 90 * v / actMins : null);
      const projectedEvents = (points, event) => {
        const factor = p.event_point_factors?.[event];
        return Number.isFinite(points) && factor > 0 ? proj90(points / factor) : null;
      };
      const scope = p.actuals_scope === "season_bootstrap" ? "FPL season totals" : "Completed fixtures for the current club";
      const positionThreshold = { D: 10, M: 12, F: 12 }[p.pos];
      const defcon = positionThreshold ? `<div class="detail-section"><h3>Defensive Contribution</h3>
        <p class="muted">${scope}. Threshold is ${positionThreshold} ${p.pos === "D" ? "CBIT" : "CBIRT"} actions per fixture.</p>
        ${table(["Avg contributions / app", "Threshold hits", "Appearances", "DefCon Hit Rate"], [[
          number(p.defcon_per_app, 2), integer(p.defcon_hits), integer(p.apps), percent(p.defcon_hit_rate),
        ]])}</div>` : "";
      const fullAvailable = Array.isArray(p.fixture_history);
      const liveGws = selectLiveGameweeks(meta.live_gameweeks, meta.finished_gameweeks, selected);
      const liveGwSet = new Set(liveGws);
      const history = selectChronologicalHistory(
        fixtureHistory(p),
        historyRange === "full" && fullAvailable ? null : 6,
        { pinnedWeeks: liveGws },
      );
      const componentKeys = Object.keys(components);
      const formatHistoryFixture = (row) => {
        const opponent = clubNames.get(row.opponent_club_id);
        return opponent ? `${opponent}${typeof row.was_home === "boolean" ? ` (${row.was_home ? "H" : "A"})` : ""}` : "—";
      };
      const buildHistoryTableRow = (row, isLive) => {
        const cells = [row.gameweek_id, isLive ? "Actual (Live)" : "Actual", escape(formatHistoryFixture(row)), "—", integer(row.total_points), integer(row.minutes),
          ...componentKeys.map((key) => integer(row[key])), integer(row.other_points)];
        return isLive ? { cls: "gw-live-row", cells } : cells;
      };
      const priorHistoryRows = history
        .filter((row) => !liveGwSet.has(row.gameweek_id))
        .map((row) => buildHistoryTableRow(row, false));
      const liveSectionRows = [];
      for (const gw of liveGws) {
        for (const row of history) {
          if (row.gameweek_id === gw) liveSectionRows.push(buildHistoryTableRow(row, true));
        }
        const cell = p.live_weeks?.[gw];
        if (!cell) continue;
        const fixture = formatScheduledFixture(cell).text;
        const tier = fdrTier(cell.difficulty);
        liveSectionRows.push({
          cls: "gw-live-row",
          cells: [gw, "Live (Projected)", escape(fixture), `<span class="fdr-pill ${tier.cls}">${tier.label}</span>`,
            number(cell.total_xp, 2), number(cell.xmins, 1), ...componentKeys.map((key) => number(cell[key], 2)), "—"],
        });
      }
      const hasPriorRows = priorHistoryRows.length + liveSectionRows.length > 0;
      const projectedRows = gwRows.map((r, index) => {
        const tier = fdrTier(r.difficulty);
        const cells = [r.gw, "Projected", escape(r.fixture), `<span class="fdr-pill ${tier.cls}">${tier.label}</span>`,
          number(r.xp, 2), number(r.xmins, 1), ...componentKeys.map((key) => number(p.weeks[r.gw]?.[key], 2)), "—"];
        return hasPriorRows && index === 0 ? { cls: "gw-projected-start", cells } : cells;
      });

      workspaceBody.innerHTML = `<div class="detail-head">
          <div>
            <h2 class="mb-4">${escape(p.full_name || p.name)} ${posPill(p.pos)}</h2>
            <small>${escape(p.team_full || p.team)} · ${Number.isFinite(p.price) ? `£${number(p.price, 1)}m` : "Price unavailable"} · Own ${percent(p.ownership_pct)}</small>
          </div>
          <button type="button" data-unpick="${p.id}">Remove selection</button>
        </div>
        ${banner}
        ${badges ? `<div class="row-center mb-8">${badges}</div>` : ""}
        <div class="tiles">
          ${tile("Horizon xP", number(t.xp, 2), `${number(t.perGameweek, 2)} / GW`)}
          ${tile("xMins / GW", number(t.minutes, 1))}
          ${tile("xP/GW per £m", number(t.value, 2), t.value != null && avgVal > 0 ? `${signed(t.value - avgVal, 2)} vs ${position[p.pos]} avg` : "")}
          ${tile("Position Rank", rank > 0 ? `#${rank}` : "—", `of ${peers.length} ${position[p.pos]}s`)}
        </div>
        <div class="detail-section">
          <h3>Fixtures &amp; projections</h3>
          ${historyControls(false, fullAvailable)}
          <p class="muted">Scoring components are shown in FPL points.</p>
          ${history.length ? "" : empty("No completed fixture history in this snapshot.")}
          ${table(["GW", "Type", "Fixture", "Modified FDR", "Points", "Minutes", ...Object.values(components), "Other points"], [...priorHistoryRows, ...liveSectionRows, ...projectedRows])}
          ${history.length ? `<details><summary>Actual attacking stats by fixture</summary>
            ${table(["GW", "Fixture", "Pts / 90", "Goals", "Assists", "xG", "xA"], history.map((row) => [
              row.gameweek_id, escape(formatHistoryFixture(row)), number(row.minutes > 0 && Number.isFinite(row.total_points) ? row.total_points * 90 / row.minutes : null, 2),
              integer(row.goals_scored), integer(row.assists), number(row.expected_goals, 2), number(row.expected_assists, 2),
            ]))}</details>` : ""}
          ${gwProjectionBarsSvg(gwRows)}
          <p class="muted">Modified FDR averages fixture difficulty across a Double Gameweek, after a −0.25 home or +0.25 away adjustment.</p>
        </div>
        <div class="detail-section">
          <h3>Projected scoring breakdown</h3>
          <p class="muted">Chart percentages show each component’s share of positive xP.</p>
          ${componentStackHtml(compEntries)}
          <details><summary>All scoring components by Gameweek</summary>
            ${table(["GW", ...compEntries.map((component) => component.label), "Net xP"], [
              ...selected.map((gw) => [gw, ...compEntries.map(({ key }) => number(p.weeks[gw]?.[key], 2)), number(p.weeks[gw]?.total_xp, 2)]),
              ["Horizon", ...compEntries.map(({ value }) => number(value, 2)), number(t.xp, 2)],
              ["Per GW", ...compEntries.map(({ value }) => number(value != null ? value / selected.length : null, 2)), number(t.perGameweek, 2)],
            ])}</details>
        </div>
        <div class="detail-section">
          <h3>Reality Check</h3>
          <p class="muted">${scope}. Forward projection rates use the selected Planning Horizon. ${helpButton("explorer-reality-check", "Reality Check and DefCon")}</p>
          ${realityCheckTriadHtml({
            pos: p.pos,
            actMins,
            seasonMins,
            actualGoals: p.actual_goals,
            actualXg: p.actual_xg,
            actualAssists: p.actual_assists,
            actualXa: p.actual_xa,
            actualCs: p.actual_clean_sheets,
            actualSaves: p.actual_saves,
            g90: p.goals_per_90 ?? act90(p.actual_goals),
            xg90: p.xg_per_90 ?? act90(p.actual_xg),
            projG90: projectedEvents(t.xpGoals, "goals"),
            a90: p.assists_per_90 ?? act90(p.actual_assists),
            xa90: p.xa_per_90 ?? act90(p.actual_xa),
            projA90: projectedEvents(t.xpAssists, "assists"),
            cs90: act90(p.actual_clean_sheets),
            projCs90: projectedEvents(t.xpCs, "clean_sheets"),
            defconPts90: Number.isFinite(p.defcon_hits) ? act90(p.defcon_hits * 2) : null,
            projDefconPts90: proj90(t.xpDefcon),
            saves90: p.saves_per_90 ?? act90(p.actual_saves),
            projSaves90: Number.isFinite(t.xpSaves) ? projectedSavesFromPts(proj90(t.xpSaves)) : null,
            bonus90: seasonMins > 0 && Number.isFinite(p.bonus) ? (90 * p.bonus) / seasonMins : null,
            projBonus90: proj90(t.xpBonus),
            pts90: seasonMins > 0 ? p.pts_per_90 : null,
            projXp90: t.rate,
          })}
          ${table(["Per 90", "Actual events", "Opta expected events", "Projected events", "Projected FPL points"], [
            ["Goals", number(p.goals_per_90 ?? act90(p.actual_goals), 2), number(p.xg_per_90 ?? act90(p.actual_xg), 2),
              number(projectedEvents(t.xpGoals, "goals"), 2), number(proj90(t.xpGoals), 2)],
            ["Assists", number(p.assists_per_90 ?? act90(p.actual_assists), 2), number(p.xa_per_90 ?? act90(p.actual_xa), 2),
              number(projectedEvents(t.xpAssists, "assists"), 2), number(proj90(t.xpAssists), 2)],
            ["Clean sheets", number(act90(p.actual_clean_sheets), 2), "—", number(projectedEvents(t.xpCs, "clean_sheets"), 2), number(proj90(t.xpCs), 2)],
          ])}
          <p class="muted">${number(p.actuals_scope === "current_club" && p.club_fixtures > 0 ? actMins / p.club_fixtures : null, 1)} actual minutes per completed club fixture · ${number(t.minutes, 1)} projected minutes per Gameweek</p>
          ${table(["FPL pts / 90 (season)", "Projected xP / 90", "Bonus / 90 (season)", "Projected bonus / 90", "Horizon xP per £m"], [[
            number(seasonMins > 0 ? p.pts_per_90 : null, 2), number(t.rate, 2),
            number(seasonMins > 0 && Number.isFinite(p.bonus) ? 90 * p.bonus / seasonMins : null, 2), number(proj90(t.xpBonus), 2),
            number(p.price > 0 && t.xp != null ? t.xp / p.price : null, 2),
          ]])}
        </div>
        ${defcon}
        <div class="detail-section">
          <details><summary>FPL season</summary>
            ${table(["Points", "Minutes", "Starts", "Pts / start", "ICT / 90", "Influence / 90", "Creativity / 90", "Threat / 90"], [[
              integer(p.total_points), integer(seasonMins), integer(p.starts), number(p.starts > 0 ? p.pts_per_start : null, 2),
              ...[p.ict_per_90, p.inf_per_90, p.cre_per_90, p.thr_per_90].map((value) => number(seasonMins > 0 ? value : null, 2)),
            ]])}
          </details>
        </div>`;
      return;
    }

    const enriched = picked.map((p) => ({ ...p, ...totals(p, selected) }));
    const metricDefs = [
      ["Price (£m)", (p) => p.price, (v) => `£${number(v, 1)}m`, -1],
      ["Ownership", (p) => p.ownership_pct, (v) => percent(v, 1), 0],
      ["Season Pts", (p) => p.total_points, (v) => integer(v), 1],
      ["xMins / GW", (p) => p.minutes, (v) => number(v, 1), 1],
      ["Horizon xP", (p) => p.xp, (v) => number(v, 2), 1],
      ["xP / GW", (p) => p.perGameweek, (v) => number(v, 2), 1],
      ["xP / 90", (p) => p.rate, (v) => number(v, 2), 1],
      ["Value (xP/£m)", (p) => p.value, (v) => number(v, 2), 1],
      ["xP Appearance", (p) => p.xpAppearance, (v) => number(v, 2), 1],
      ["xP Goals", (p) => p.xpGoals, (v) => number(v, 2), 1],
      ["xP Assists", (p) => p.xpAssists, (v) => number(v, 2), 1],
      ["xP Clean Sheet", (p) => p.xpCs, (v) => number(v, 2), 1],
      ["xP Conceded", (p) => p.xpConceded, (v) => number(v, 2), 1],
      ["xP DefCon", (p) => p.xpDefcon, (v) => number(v, 2), 1],
      ["xP Saves", (p) => p.xpSaves, (v) => number(v, 2), 1],
      ["xP Bonus", (p) => p.xpBonus, (v) => number(v, 2), 1],
    ];
    const cards = enriched.map((p) => `<div class="compare-card">
        <div class="compare-card-head">
          <div>${posPill(p.pos)} <strong>${escape(p.name)}</strong><br><small class="muted">${escape(p.team)} · £${number(p.price, 1)}m · Own ${percent(p.ownership_pct, 1)}</small></div>
          <button type="button" class="compare-remove" data-unpick="${p.id}" aria-label="Remove ${escape(p.name)}">×</button>
        </div>
        <div class="compare-stats">
          <div class="compare-stat"><small>Horizon xP</small><b>${number(p.xp, 2)}</b></div>
          <div class="compare-stat"><small>xP / GW</small><b>${number(p.perGameweek, 2)}</b></div>
          <div class="compare-stat"><small>xP / 90</small><b>${number(p.rate, 2)}</b></div>
          <div class="compare-stat"><small>xMins / GW</small><b>${number(p.minutes, 1)}</b></div>
        </div>
        ${componentStackHtml(playerComponentEntries(p, selected))}
      </div>`).join("");
    const compRows = metricDefs.map(([label, getter, fmt, goal]) => {
      const vals = enriched.map(getter);
      const valid = vals.filter(Number.isFinite);
      const best = goal === 0 || !valid.length ? null : goal > 0 ? Math.max(...valid) : Math.min(...valid);
      return `<tr><td>${label}</td>${vals.map((v) => `<td class="${best !== null && v === best ? "best-val" : ""}">${fmt(v)}</td>`).join("")}</tr>`;
    }).join("");
    const fullAvailable = picked.every((p) => Array.isArray(p.fixture_history));
    const histories = picked.map(fixtureHistory);
    const historyWeeks = histories.flat().map((row) => row.gameweek_id);
    const liveGws = selectLiveGameweeks(meta.live_gameweeks, meta.finished_gameweeks, selected);
    const actualWeeks = selectComparisonGameweeks(
      meta.finished_gameweeks,
      historyWeeks,
      selected,
      { fullAvailable, limit: historyRange === "full" && fullAvailable ? null : 6, excludeWeeks: liveGws },
    );
    const projectionKey = { total_points: "total_xp", minutes: "xmins" }[historyMetric] ?? historyMetric;
    const renderCompareRow = (gw, typeLabel, vals, { isActual = false, cls = "", source = "weeks", isLiveActual = false } = {}) => {
      const valid = vals.filter(Number.isFinite);
      const best = valid.length ? Math.max(...valid) : null;
      return `<tr${cls ? ` class="${cls}"` : ""}><td>GW${gw}</td><td>${typeLabel}</td>${enriched.map((p, idx) => {
        const c = source === "live_weeks" ? p.live_weeks?.[gw] : p.weeks?.[gw];
        const val = vals[idx];
        const tier = fdrTier(c?.difficulty);
        const opp = formatScheduledFixture(c).text;
        const finishedCount = isLiveActual ? histories[idx].filter((row) => row.gameweek_id === gw).length : 0;
        const progress = isLiveActual ? formatLiveActualProgress(finishedCount, p.live_weeks?.[gw]?.fixture_count) : "";
        const progressHtml = progress ? ` <small class="muted">${progress}</small>` : "";
        return `<td class="${best !== null && val === best ? "best-val" : ""}">${isActual ? `${integer(val)}${progressHtml}` : `${number(val, 2)} <span class="fdr-pill ${tier.cls}">${escape(opp)}</span>`}</td>`;
      }).join("")}</tr>`;
    };
    const actualCompareRows = actualWeeks.map((gw) =>
      renderCompareRow(gw, "Actual", histories.map((rows) => sumFixtureMetric(rows.filter((row) => row.gameweek_id === gw), historyMetric)), { isActual: true })
    );
    const liveCompareRows = [];
    for (const gw of liveGws) {
      const actualVals = histories.map((rows) => sumFixtureMetric(rows.filter((row) => row.gameweek_id === gw), historyMetric));
      if (actualVals.some(Number.isFinite)) {
        liveCompareRows.push(renderCompareRow(gw, "Actual (Live)", actualVals, { isActual: true, cls: "gw-live-row", isLiveActual: true }));
      }
      const projVals = enriched.map((p) => p.live_weeks?.[gw]?.[projectionKey]);
      if (projVals.some(Number.isFinite)) {
        liveCompareRows.push(renderCompareRow(gw, "Live (Projected)", projVals, { isActual: false, cls: "gw-live-row", source: "live_weeks" }));
      }
    }
    const hasPriorCompare = actualCompareRows.length + liveCompareRows.length > 0;
    const projectedCompareRows = selected.map((gw, index) =>
      renderCompareRow(gw, "Projected", enriched.map((p) => p.weeks?.[gw]?.[projectionKey]), {
        isActual: false, cls: hasPriorCompare && index === 0 ? "gw-projected-start" : "",
      })
    );
    const gwCompareRows = [...actualCompareRows, ...liveCompareRows, ...projectedCompareRows].join("");
    workspaceBody.innerHTML = `<div class="detail-head">
        <div><h2 class="mb-2">Comparing ${enriched.length} Players</h2><p class="muted sub-note">Green highlights best value per row · GW ${selected[0]}–${selected.at(-1)}</p></div>
        <button type="button" data-clear-picks>Clear comparison</button>
      </div>
      <div class="compare-grid">${cards}</div>
      <div class="detail-section">
        <h3>GW-by-GW Comparison (${historyMetric === "total_points" ? "FPL points / xP per GW" : historyMetrics[historyMetric]})</h3>
        ${historyControls(true, fullAvailable)}
        ${actualWeeks.length ? "" : empty("No completed Gameweeks in this snapshot.")}
        <div class="table-wrap compare-table" tabindex="0"><table><thead><tr><th>GW</th><th>Type</th>${enriched.map((p) => `<th>${escape(p.name)}</th>`).join("")}</tr></thead><tbody>${gwCompareRows}</tbody></table></div>
      </div>
      <div class="detail-section">
        <h3>Key Metrics &amp; Components</h3>
        <div class="table-wrap compare-table"><table><thead><tr><th>Metric</th>${enriched.map((p) => `<th>${escape(p.name)}</th>`).join("")}</tr></thead><tbody>${compRows}</tbody></table></div>
      </div>`;
  }

  function draw(updateChart = true) {
    const selected = weeks();
    const { playersSet, roles } = dreamSets(selected);
    const rows = filteredRows(selected);
    const label = metricLabel();
    scatterMetricNote.textContent = label;
    if (railMatchCount) railMatchCount.textContent = `${rows.length} players`;
    el("#dream-focus", root).disabled = !roles.size;
    const focusLabel = el("#dream-focus-label", root);
    if (focusLabel) {
      focusLabel.textContent = explorerBudgets.length > 1
        ? `Focus Dream Team (${budgetLabel(uiState.explorerDreamBudget)})`
        : "Focus Dream Team";
    }
    const dreamCtrl = el("#explorer-dream-ctrl", root);
    if (dreamCtrl) dreamCtrl.hidden = !(uiState.explorerTab === "overview" && explorerBudgets.length > 1);
    renderFilters();
    renderPickerState();
    renderPickerDropdown();
    root.querySelectorAll("[data-wtab]").forEach((btn) => btn.setAttribute("aria-pressed", String(btn.dataset.wtab === uiState.explorerTab)));
    const overview = uiState.explorerTab === "overview";
    panels.classList.toggle("overview", overview);
    resultsTitleRow.hidden = !overview;
    resultsBar.hidden = !overview;
    el("#scatter-card", root).hidden = !overview;
    applyLayout();
    syncRailCompact();
    root.querySelectorAll("[data-preset]").forEach((btn) => btn.classList.toggle("active", btn.dataset.preset === preset));
    if (updateChart) {
      scatter.update({
        rows,
        yKey: scatterY === "rate" ? "scatterRate" : "scatterPerGameweek",
        yLabel: label,
        includeNoAppearances: el("#include-no-appearances", root).checked,
        dreamRoles: roles,
        selectedIds: uiState.selectedIds,
        playerId: uiState.selectedIds[0] ?? null,
        focus: roles.size > 0 && el("#dream-focus", root).checked,
      });
    }
    const oldTable = el(".table-wrap", workspaceBody);
    const offset = oldTable && [oldTable.scrollLeft, oldTable.scrollTop];
    if (uiState.explorerTab === "overview") renderOverview(rows, selected, playersSet);
    else if (uiState.explorerTab === "by-gw") renderByGameweek(rows, selected);
    else renderDetailsCompare(selected);
    const sameTable = overview ? oldTable?.querySelector("[data-sort]")
      : uiState.explorerTab === "by-gw" && oldTable?.classList.contains("matrix-wrap");
    if (sameTable) {
      const nextWrap = el(".table-wrap", workspaceBody);
      nextWrap?.scrollTo(...offset);
      if (nextWrap?.classList.contains("overview-table-wrap")) {
        nextWrap.classList.toggle("is-scrolled-x", nextWrap.scrollLeft > 4);
      }
    }
    syncCompareDock();
    if (uiState.scrollToDetails && uiState.explorerTab === "details") {
      scrollToWorkspaceDetails(el("#workspace-card", root));
    }
  }

  function syncCustomChips() {
    root.querySelectorAll("[data-scomp]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(scatterCustom.includes(btn.dataset.scomp)));
    });
  }

  function syncTableFromMetric() {
    sort = scatterY === "rate" ? "scatterRate" : "scatterPerGameweek";
    direction = -1;
    matrixSort = { key: "horizon", dir: -1 };
    page = 0;
    matrixPage = 0;
  }

  const filters = [...rail.querySelectorAll("#filter-panel input, #filter-panel select")];
  const chips = el("#filter-chips", rail);
  const mobileChips = el("#mobile-filter-chips", rail);
  const resetBtn = el("#reset-filters", rail);
  const posSummaryInfo = () => formatMultiSelectSummary(selectedPositions, positionKeys, {
    labelMap: position, allPillText: "All pos", pluralUnit: "pos", prefix: "Pos",
  });
  const clubSummaryInfo = () => formatMultiSelectSummary(selectedClubs, clubs, {
    allPillText: "All clubs", pluralUnit: "clubs", prefix: "Club",
  });
  function buildFilterPillsHtml() {
    const posSummary = posSummaryInfo();
    const clubSummary = clubSummaryInfo();
    const priceEl = el("#max-price", rail);
    const minsEl = el("#min-mins", rail);
    const unavailEl = el("#hide-unavail", rail);
    const pill = (id, text, defaultText, isActive, extraCls = "", dot = false, title = "") => isActive
      ? `<span class="filter-pill is-active${extraCls}"${title ? ` title="${escape(title)}"` : ""}>${dot ? `<span class="filter-pill-dot" aria-hidden="true"></span>` : ""}<button type="button" class="filter-pill-body" data-focus-filter="${id}">${escape(text)}</button><button type="button" class="filter-pill-x" data-reset="${id}" aria-label="Clear ${escape(text)}">×</button></span>`
      : `<button type="button" class="filter-pill is-default" data-focus-filter="${id}">${escape(defaultText)}</button>`;
    const parts = [
      pill("position", posSummary.pillText, "All pos", posSummary.active, "", false, posSummary.title),
      pill("club", clubSummary.pillText, "All clubs", clubSummary.active, "", false, clubSummary.title),
      pill("max-price", `≤£${priceEl.value}m`, "Any £m", Boolean(priceEl.value)),
      pill("min-mins", `≥${minsEl.value}m`, "Any xMins", Boolean(minsEl.value)),
    ];
    if (unavailEl.checked) {
      parts.push(pill("hide-unavail", "Hide unavail", "", true, " is-unavail", true));
    }
    return parts.join("");
  }
  function renderFilters() {
    const posSummary = posSummaryInfo();
    const clubSummary = clubSummaryInfo();
    const priceVal = el("#max-price", rail).value;
    const minsVal = el("#min-mins", rail).value;
    const unavailVal = el("#hide-unavail", rail).checked;
    const activeCount = Number(posSummary.active) + Number(clubSummary.active)
      + Number(Boolean(priceVal)) + Number(Boolean(minsVal)) + Number(unavailVal);
    const resetLabel = activeCount ? `Reset (${activeCount})` : "Reset";
    resetBtn.textContent = resetLabel;
    sheetResetBtn.textContent = resetLabel;
    mobileFilterOpenBtn.textContent = activeCount ? `Filters (${activeCount})` : "Filters";
    const tokPos = el("#tok-pos", rail);
    const tokClub = el("#tok-club", rail);
    el("#val-pos", rail).textContent = posSummary.tokenText;
    el("#val-club", rail).textContent = clubSummary.tokenText;
    tokPos.classList.toggle("is-active", posSummary.active);
    tokClub.classList.toggle("is-active", clubSummary.active);
    tokPos.title = posSummary.title;
    tokClub.title = clubSummary.title;
    el("#tok-price", rail).classList.toggle("is-active", Boolean(priceVal));
    el("#tok-mins", rail).classList.toggle("is-active", Boolean(minsVal));
    el("#tok-unavail", rail).classList.toggle("is-active", unavailVal);
    rail.querySelectorAll("[data-pos-opt]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(selectedPositions.has(btn.dataset.posOpt)));
    });
    rail.querySelectorAll("[data-club-opt]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(selectedClubs.has(btn.dataset.clubOpt)));
    });
    const posAllBtn = el('[data-tray-all="position"]', rail);
    const posClearBtn = el('[data-tray-clear="position"]', rail);
    const clubAllBtn = el('[data-tray-all="club"]', rail);
    const clubClearBtn = el('[data-tray-clear="club"]', rail);
    if (posAllBtn) posAllBtn.disabled = selectedPositions.size === positionKeys.length;
    if (posClearBtn) posClearBtn.disabled = selectedPositions.size === 0;
    if (clubAllBtn) clubAllBtn.disabled = selectedClubs.size === clubs.length;
    if (clubClearBtn) clubClearBtn.disabled = selectedClubs.size === 0;
    syncFilterTrays();
    resetBtn.disabled = activeCount === 0;
    const pillsHtml = buildFilterPillsHtml();
    chips.innerHTML = pillsHtml;
    mobileChips.innerHTML = pillsHtml;
    const summaryParts = [];
    if (posSummary.active) summaryParts.push(posSummary.tokenText);
    if (clubSummary.active) summaryParts.push(clubSummary.tokenText);
    if (priceVal) summaryParts.push(`≤£${priceVal}m`);
    if (minsVal) summaryParts.push(`≥${minsVal}m`);
    if (unavailVal) summaryParts.push("Available");
    msbFilters.textContent = summaryParts.length ? summaryParts.join(" · ") : "All pos · All clubs";
  }
  function resetFilters(id) {
    if (!id || id === "position") selectedPositions = new Set();
    if (!id || id === "club") selectedClubs = new Set();
    for (const field of filters) {
      if (id && field.id !== id) continue;
      if (field.type === "checkbox") field.checked = false;
      else field.value = "";
    }
    page = matrixPage = 0;
    draw();
  }
  resetBtn.onclick = () => resetFilters();
  sheetResetBtn.onclick = () => resetFilters();
  function handleFilterPillClick(event) {
    const resetId = event.target.closest("[data-reset]")?.dataset.reset;
    if (resetId) {
      event.stopPropagation();
      clearTimeout(hoverOpenTimer);
      resetFilters(resetId);
      return;
    }
    const focusId = event.target.closest("[data-focus-filter]")?.dataset.focusFilter;
    if (!focusId) return;
    event.stopPropagation();
    clearTimeout(hoverOpenTimer);
    clearTimeout(hoverCloseTimer);
    if (isMobileWidth()) {
      setSheetOpen(true);
    } else {
      railClickOpen = true;
      syncRailCompact();
    }
    if (focusId === "position" || focusId === "club") {
      activeFilterTray = focusId;
      syncFilterTrays();
      void filterPanel.offsetHeight;
      el(focusId === "position" ? "#tok-pos" : "#tok-club", rail)?.focus();
      return;
    }
    void filterPanel.offsetHeight;
    el(`#${focusId}`, rail)?.focus();
  }
  chips.addEventListener("click", handleFilterPillClick);
  mobileChips.addEventListener("click", handleFilterPillClick);
  rail.querySelectorAll("[data-filter-tray]").forEach((btn) => btn.addEventListener("click", (event) => {
    event.stopPropagation();
    const tray = btn.dataset.filterTray;
    activeFilterTray = activeFilterTray === tray ? null : tray;
    syncFilterTrays();
  }));
  rail.querySelectorAll("[data-pos-opt]").forEach((btn) => btn.addEventListener("click", () => {
    selectedPositions = toggleMultiSelectValue(selectedPositions, btn.dataset.posOpt);
    page = matrixPage = 0;
    draw();
  }));
  rail.querySelectorAll("[data-club-opt]").forEach((btn) => btn.addEventListener("click", () => {
    selectedClubs = toggleMultiSelectValue(selectedClubs, btn.dataset.clubOpt);
    page = matrixPage = 0;
    draw();
  }));
  rail.querySelectorAll("[data-tray-all]").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.dataset.trayAll === "position") selectedPositions = new Set(positionKeys);
    else selectedClubs = new Set(clubs);
    page = matrixPage = 0;
    draw();
  }));
  rail.querySelectorAll("[data-tray-clear]").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.dataset.trayClear === "position") selectedPositions = new Set();
    else selectedClubs = new Set();
    page = matrixPage = 0;
    draw();
  }));
  for (const field of filters) {
    field.addEventListener(field.type === "number" ? "input" : "change", () => {
      page = 0;
      matrixPage = 0;
      draw();
    });
  }
  horizon.addEventListener("change", () => {
    uiState.horizonIndex = Number(horizon.value);
    page = 0;
    matrixPage = 0;
    draw();
  });
  el("#include-no-appearances", root).addEventListener("change", () => draw());
  el("#dream-focus", root).addEventListener("change", () => draw());
  root.querySelectorAll("[data-ebudget]").forEach((btn) => btn.addEventListener("click", () => {
    uiState.explorerDreamBudget = btn.dataset.ebudget;
    root.querySelectorAll("[data-ebudget]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    draw(true);
  }));

  root.querySelectorAll("[data-smetric]").forEach((btn) => btn.addEventListener("click", () => {
    const next = btn.dataset.smetric;
    if (next === "custom" && scatterMode !== "custom") {
      scatterCustom = [...SCATTER_GROUPS[scatterMode]];
      syncCustomChips();
    }
    scatterMode = next;
    customPanel.hidden = scatterMode !== "custom";
    root.querySelectorAll("[data-smetric]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    syncTableFromMetric();
    draw();
  }));
  root.querySelectorAll("[data-scomp]").forEach((btn) => btn.addEventListener("click", () => {
    const key = btn.dataset.scomp;
    if (scatterCustom.includes(key)) {
      if (scatterCustom.length === 1) return;
      scatterCustom = scatterCustom.filter((item) => item !== key);
    } else {
      scatterCustom = [...scatterCustom, key];
    }
    syncCustomChips();
    syncTableFromMetric();
    draw();
  }));
  root.querySelectorAll("[data-sy]").forEach((btn) => btn.addEventListener("click", () => {
    scatterY = btn.dataset.sy;
    root.querySelectorAll("[data-sy]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    if (sort === "scatterPerGameweek" || sort === "scatterRate") sort = scatterY === "rate" ? "scatterRate" : "scatterPerGameweek";
    draw();
  }));
  root.querySelectorAll("[data-wtab]").forEach((btn) => btn.addEventListener("click", () => {
    uiState.explorerTab = btn.dataset.wtab;
    tableScrolled = false;
    if (uiState.explorerTab !== "overview") observeOverviewTable(null);
    draw(false);
  }));
  root.querySelectorAll("[data-preset]").forEach((btn) => btn.addEventListener("click", () => {
    preset = btn.dataset.preset;
    page = 0;
    draw(false);
  }));

  pickerInput.addEventListener("focus", () => { pickerOpen = true; renderPickerDropdown(); });
  pickerInput.addEventListener("input", () => { pickerQuery = pickerInput.value; pickerOpen = true; renderPickerDropdown(); });
  pickerInput.parentElement.addEventListener("focusout", event => {
    if (!pickerInput.parentElement.contains(event.relatedTarget)) {
      pickerOpen = false;
      pickerDropdown.hidden = true;
    }
  });
  pickerDropdown.addEventListener("mousedown", (event) => event.preventDefault());
  pickerDropdown.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-pick]");
    if (!btn) return;
    event.preventDefault();
    toggleComparePlayer(Number(btn.dataset.pick));
    pickerOpen = false;
    pickerInput.value = pickerQuery = "";
    draw();
  });
  paging.addEventListener("click", (event) => {
    if (event.target.dataset.page) { page += Number(event.target.dataset.page); draw(false); }
    if (event.target.dataset.mpage) { matrixPage += Number(event.target.dataset.mpage); draw(false); }
    if (event.target.closest("button")) el(".table-wrap", workspaceBody)?.scrollTo(0, 0);
  });
  workspaceBody.addEventListener("change", (event) => {
    const { id, value } = event.target;
    if (id === "history-range") historyRange = value;
    else if (id === "history-metric") historyMetric = value;
    else return;
    draw(false);
    el(`#${id}`, workspaceBody)?.focus();
  });
  workspaceBody.addEventListener("click", (event) => {
    const sortBtnEl = event.target.closest("[data-sort]");
    if (sortBtnEl) {
      const key = sortBtnEl.dataset.sort;
      direction = sort === key ? -direction : ["name", "team", "pos"].includes(key) ? 1 : -1;
      sort = key;
      page = 0;
      draw(false);
      el(`[data-sort="${key}"]`, workspaceBody)?.focus();
      return;
    }
    const msortEl = event.target.closest("[data-msort]");
    if (msortEl) {
      const key = msortEl.dataset.msort;
      matrixSort = matrixSort.key === key ? { key, dir: -matrixSort.dir } : { key, dir: key === "name" ? 1 : -1 };
      matrixPage = 0;
      draw(false);
      el(`[data-msort="${key}"]`, workspaceBody)?.focus();
      return;
    }
    const pick = event.target.closest("[data-toggle-pick], [data-player]");
    if (pick) {
      toggleComparePlayer(Number(pick.dataset.togglePick ?? pick.dataset.player));
      draw();
      return;
    }
    const unpickBtn = event.target.closest("[data-unpick]");
    if (unpickBtn) {
      uiState.selectedIds = uiState.selectedIds.filter((id) => id !== Number(unpickBtn.dataset.unpick));
      draw();
      return;
    }
    if (event.target.closest("[data-clear-picks]")) {
      uiState.selectedIds = [];
      draw();
      return;
    }
    if (event.target.closest("#sample-compare")) {
      const top = [...players].sort((a, b) => (b.total_points || 0) - (a.total_points || 0)).slice(0, 2);
      uiState.selectedIds = top.map((p) => p.id);
      draw();
    }
  });

  activeViewSync = () => draw();
  draw();
}

const views = { "my-season": mySeason, "dream-team": dreamTeam, explorer, "club-fixture": clubFixture };
const pageTitles = { "my-season": "My Season", "dream-team": "Dream Team", explorer: "Player Explorer", "club-fixture": "Club & Fixture" };
async function renderPage(moveFocus = false) {
  const startingFocus = document.activeElement;
  const hash = location.hash.slice(1);
  const page = Object.hasOwn(views, hash) ? hash : "my-season";
  currentPage = page;
  railObserver?.disconnect();
  activeViewSync = null;
  currentHelpContext = {};
  document.title = `${pageTitles[page]} · FPL Jubilee Ascent`;
  for (const link of document.querySelectorAll(".site-chrome nav a")) {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const root = document.createElement("div");
  root.textContent = "Loading dashboard…";
  main.replaceChildren(root);
  const willScrollToDetails = page === "explorer" && uiState.scrollToDetails;
  try {
    await views[page](root);
  } catch (error) {
    message(root, error);
  }
  syncCompareDock();
  if (!willScrollToDetails && moveFocus && root.isConnected && (document.activeElement === startingFocus || document.activeElement === document.body)) {
    const target = el("h1", root) || root;
    target.tabIndex = -1;
    target.focus();
  }
}

initHelpDialog();
main.addEventListener("click", (event) => {
  const btn = event.target.closest("button[data-help]");
  if (!btn) return;
  event.preventDefault();
  event.stopPropagation();
  openHelpDialog(btn.dataset.help, currentHelpContext);
});
window.addEventListener("hashchange", () => {
  window.scrollTo(0, 0);
  void renderPage(true);
});
void renderPage();
