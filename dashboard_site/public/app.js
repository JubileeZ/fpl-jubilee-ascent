import {
  bulletBarHtml,
  chipAdoptionChartSvg,
  componentStackHtml,
  deltaComboChartSvg,
  explorerScatterSvg,
  fdrTier,
  gwProjectionBarsSvg,
  normalizeChip,
  pickStartingXI,
  trajectoryChartSvg,
  xpHeatClass,
} from "./charts.js";

const main = document.querySelector("#main");
const pages = ["performance", "explorer", "research", "methodology"];
const position = { G: "GKP", D: "DEF", M: "MID", F: "FWD" };
const formatted = new Intl.NumberFormat("en-GB");
const el = (selector, root = document) => root.querySelector(selector);
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const number = (value, digits = 0) => Number.isFinite(value) ? value.toFixed(digits) : "—";
const integer = (value) => Number.isFinite(value) ? formatted.format(value) : "—";
const signed = (value, digits = 0) => Number.isFinite(value) ? `${value >= 0 ? "+" : ""}${value.toFixed(digits)}` : "—";
const stamp = (value) => value ? new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(value)) + " UTC" : "Unavailable";
const option = (value, label = value, selected = false) => `<option value="${escape(value)}"${selected ? " selected" : ""}>${escape(label)}</option>`;
const tile = (label, value, sub = "") => `<div class="tile"><small>${escape(label)}</small><b>${value}</b>${sub ? `<span class="sub">${sub}</span>` : ""}</div>`;
const empty = (message) => `<p class="muted">${escape(message)}</p>`;
const table = (headers, rows) => `<div class="table-wrap" tabindex="0"><table><thead><tr>${headers.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => typeof row === "object" && row.cls ? `<tr class="${row.cls}">${row.cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>` : `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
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

async function get(url, options) {
  const result = await fetch(url, options);
  if (!result.ok) {
    const body = await result.json().catch(() => ({}));
    throw new Error(body.error || `Could not load the dashboard (HTTP ${result.status}).`);
  }
  return result.headers.get("Content-Type")?.includes("application/json") ? result.json() : result.text();
}

const getPrefs = () => get("/api/preferences");
const savePrefs = (change) => get("/api/preferences", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change) });

function message(target, error) {
  target.classList.toggle("error", Boolean(error));
  target.textContent = error?.message ?? "";
}

function buildChipInventoryHtml(chips) {
  const defs = [["wildcard", "WC"], ["bboost", "BB"], ["freehit", "FH"], ["3xc", "TC"]];
  const renderSet = (label, minGw, maxGw) => `<div class="chip-set"><h3>${label}</h3><div class="chip-pills">${
    defs.map(([name, code]) => {
      const hit = chips.find((c) => c.name === name && c.event >= minGw && c.event <= maxGw);
      return hit
        ? `<span class="inv-pill inv-used">${code} · GW${hit.event}</span>`
        : `<span class="inv-pill inv-avail">${code} · Ready</span>`;
    }).join("")
  }</div></div>`;
  return `<div class="chip-inv">${renderSet("First half (GW1–19)", 1, 19)}${renderSet("Second half (GW20–38)", 20, 38)}</div>`;
}

async function performance(root) {
  const prefs = await getPrefs();
  root.innerHTML = `<h1>Performance</h1><div class="card"><form class="row">
    <label>FPL Entry ID<input required name="entry" maxlength="10" inputmode="numeric" pattern="[1-9][0-9]{0,9}" value="${escape(prefs.entryId)}"></label>
    <button class="primary">Load entry</button></form><p class="notice" role="status"></p></div><div class="results"></div>`;
  const form = el("form", root);
  const results = el(".results", root);

  async function loadEntry(id, save = false) {
    const button = el("button", form);
    const status = el(".notice", root);
    button.disabled = true;
    status.textContent = "Loading Official FPL…";
    results.innerHTML = "";
    try {
      const [profile, history, snapshot] = await Promise.all([
        get(`/api/entry/${id}`), get(`/api/entry/${id}/history`), get("/projections.json"),
      ]);
      if (save) await savePrefs({ entryId: id });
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
      const chipSwing = deltaWeeks.filter((w) => w.chip).reduce((sum, w) => sum + w.delta, 0);
      const bestGw = enriched.length ? enriched.reduce((a, b) => (b.net > a.net ? b : a)) : null;
      const worstGw = enriched.length ? enriched.reduce((a, b) => (b.net < a.net ? b : a)) : null;

      let metric = "rank";
      let logScale = true;
      let rivals = []; // [{ id, name, history }]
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
            ${tile("Chip Swing", chips.length ? `${signed(chipSwing)} pts` : "—", bestGw && worstGw ? `Best GW${bestGw.gw} (${bestGw.net}) · Worst GW${worstGw.gw} (${worstGw.net})` : "")}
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
          ${buildChipInventoryHtml(chips)}
          ${chipAdoptionChartSvg({ globalWeeks: globalGws, userChips: chips })}
          <div class="legend-row">
            <span class="legend-item"><i class="legend-dot" style="background:#5856d6"></i>BB</span>
            <span class="legend-item"><i class="legend-dot" style="background:#d97706"></i>TC</span>
            <span class="legend-item"><i class="legend-dot" style="background:#0066cc"></i>WC</span>
            <span class="legend-item"><i class="legend-dot" style="background:#15803d"></i>FH</span>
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
          { name: profile.name || `Entry ${id}`, points: enriched.map((w) => ({ gw: w.gw, value: w[key] })) },
          ...rivals.map((r) => ({
            name: r.name,
            points: r.history.map((hw) => ({
              gw: hw.event,
              value: metric === "rank" ? hw.overall_rank : metric === "total" ? hw.total_points : (hw.points - (hw.event_transfers_cost ?? 0)),
            })),
          })),
        ];
        el("#traj-chart", results).innerHTML = trajectoryChartSvg({
          weeks: enriched.map((w) => w.gw), series, metric, logScale, chips,
        });
        el("#log-wrap", results).style.display = metric === "rank" ? "inline-flex" : "none";
        const legendColors = ["#0066cc", "#5856d6", "#15803d", "#d97706"];
        el("#rival-legend", results).innerHTML = series.map((s, idx) =>
          `<span class="legend-item"><i class="legend-dot" style="background:${legendColors[idx % legendColors.length]}"></i>${escape(s.name)}</span>`).join("");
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
        if (!league) return;
        try {
          const data = await get(`/api/league/${league}`);
          if (event.target.value !== league) return;
          const rows = data.standings?.results ?? [];
          const leaderPts = rows[0]?.total;
          const myRow = rows.find((m) => Number(m.entry) === Number(id));
          if (myRow && Number.isFinite(leaderPts)) {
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
          rivals.push({ id: rivalId, name: btn.dataset.rname, history: hist.current ?? [] });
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
    void loadEntry(Number(new FormData(form).get("entry")), true);
  });
  if (prefs.entryId) await loadEntry(prefs.entryId);
}

const components = {
  xp_minutes: "Appearance", xp_goals: "Goals", xp_assists: "Assists", xp_clean_sheet: "Clean sheets",
  xp_conceded: "Conceded", xp_defcon: "DefCon", xp_saves: "Saves", xp_bonus: "Bonus",
};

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
  const perGameweek = xp === null ? null : xp / weeks.length;
  const value = perGameweek != null && player.price > 0 ? perGameweek / player.price : null;
  return {
    xp, perGameweek, value,
    minutes: minutes === null ? null : minutes / weeks.length,
    rate: xp !== null && minutes > 0 ? xp / (minutes / 90) : null,
    xpGoals, xpAssists, xpGi, xpCs, xpDefcon, xpSaves, xpConceded, xpBonus,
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

async function explorer(root) {
  const [data, prefs] = await Promise.all([get("/projections.json"), getPrefs()]);
  const { players, meta } = data;
  let watchlist = prefs.watchlist;
  let sort = "xp";
  let direction = -1;
  let tab = "pool";
  let preset = "overview";
  let watchMode = "schedule";
  let scatterX = "price";
  let scatterY = "perGameweek";
  let dreamMode = "pitch";
  let page = 0;
  const size = 30;
  const allWeeks = meta.unfinished_gameweeks;
  const singleWeeks = allWeeks.slice(0, 10).map((week) => [week, week]);
  const firstSavedWeek = singleWeeks[0]?.[0];
  const lastSavedWeek = singleWeeks.slice(1).findLast(([week]) => data.dream_teams?.[`${firstSavedWeek}-${week}`])?.[0];
  const horizons = meta.dream_team_horizons ??
    (lastSavedWeek === undefined ? singleWeeks : [[firstSavedWeek, lastSavedWeek], ...singleWeeks]);
  const clubs = [...new Set(players.map((p) => p.team).filter(Boolean))].sort();
  const lookup = new Map(players.map((p) => [p.id, p]));

  root.innerHTML = `<h1>Explorer</h1>
    <p class="muted">Champion ${escape(meta.default_model)} · Generated ${escape(stamp(meta.projection_generated_at))}${meta.transfer_plan_deadline ? ` · Next deadline ${escape(stamp(meta.transfer_plan_deadline))}` : ""}</p>
    <section class="card">
      <div class="row">
        <label>Search<input id="search" type="search" placeholder="Player or club"></label>
        <label>Position<select id="position"><option value="">All positions</option>${Object.entries(position).map(([key, label]) => option(key, label)).join("")}</select></label>
        <label>Club<select id="club"><option value="">All clubs</option>${clubs.map((c) => option(c, c)).join("")}</select></label>
        <label>Max £m<input id="max-price" type="number" min="3.5" max="20" step="0.5" placeholder="Any"></label>
        <label>Min xMins<input id="min-mins" type="number" min="0" max="90" step="10" placeholder="0"></label>
        <label class="check"><input id="hide-unavail" type="checkbox">Hide unavailable</label>
        <label>Planning Horizon<select id="horizon" ${horizons.length ? "" : "disabled"}>${
          horizons.map(([start, end], index) => option(index, start === end
            ? `Gameweek ${start}` : `Next ${end - start + 1} Gameweeks (GW ${start}–${end})`)).join("")
          || option("", "Waiting for refresh")
        }</select></label>
      </div>
    </section>
    <section class="card">
      <div class="title-row">
        <h2>Value &amp; Differential Landscape</h2>
        <div class="row-center">
          <div class="seg" role="group" aria-label="X axis">
            <button type="button" data-sx="price" class="active">Price (£m)</button>
            <button type="button" data-sx="ownership_pct">Ownership %</button>
          </div>
          <div class="seg" role="group" aria-label="Y axis">
            <button type="button" data-sy="perGameweek" class="active">xP / GW</button>
            <button type="button" data-sy="rate">xP / 90</button>
          </div>
        </div>
      </div>
      <div id="scatter-box"></div>
      <div class="legend-row">
        <span class="legend-item"><i class="legend-dot" style="background:#d97706"></i>GKP</span>
        <span class="legend-item"><i class="legend-dot" style="background:#15803d"></i>DEF</span>
        <span class="legend-item"><i class="legend-dot" style="background:#0066cc"></i>MID</span>
        <span class="legend-item"><i class="legend-dot" style="background:#dc2626"></i>FWD</span>
        <span class="legend-item">Bubble size = xMins · Dark ring = Dream Team · Click point for details</span>
      </div>
    </section>
    <section class="card">
      <div class="title-row">
        <h2 id="list-title">Player projections</h2>
        <div class="row-center">
          <div class="seg" role="group" aria-label="Table view" id="preset-seg">
            <button type="button" data-preset="overview" class="active">Overview</button>
            <button type="button" data-preset="reality">Reality Check</button>
            <button type="button" data-preset="attack">Attacking</button>
            <button type="button" data-preset="defence">Defensive</button>
          </div>
          <div class="seg" role="group" aria-label="Watchlist display" id="watch-seg" hidden>
            <button type="button" data-wmode="schedule" class="active">Schedule Heatmap</button>
            <button type="button" data-wmode="summary">Summary</button>
          </div>
          <button id="pool" aria-pressed="true">Player pool</button>
          <button id="watchlist" aria-pressed="false">Watchlist</button>
        </div>
      </div>
      <p id="watch-status" role="status" class="notice"></p>
      <div id="player-list"></div>
      <div id="paging" class="row"></div>
    </section>
    <section class="card">
      <div class="title-row">
        <div><h2>Dream Team</h2><p class="muted" style="margin:0">One legal 15 for the selected Planning Horizon · £100m budget</p></div>
        <div class="seg" role="group" aria-label="Dream Team view">
          <button type="button" data-dmode="pitch" class="active">Pitch View</button>
          <button type="button" data-dmode="table">Table View</button>
        </div>
      </div>
      <p id="dream-status" role="status" class="notice"></p>
      <div id="dream-result"></div>
    </section>
    <details class="card"><summary>Projection snapshot</summary>
      <p>FPL inputs updated ${escape(stamp(meta.inputs_updated_at))}.</p>
    </details>
    <dialog id="player-dialog"></dialog>`;

  const horizon = el("#horizon", root);
  const watchStatus = el("#watch-status", root);
  const list = el("#player-list", root);
  const paging = el("#paging", root);
  const dialog = el("#player-dialog", root);
  const dreamStatus = el("#dream-status", root);
  const dreamResult = el("#dream-result", root);
  let dreamPlayers = new Set();

  const weeks = () => {
    const window = horizons[Number(horizon.value)];
    return window ? allWeeks.filter((week) => week >= window[0] && week <= window[1]) : allWeeks.slice(0, 10);
  };

  function filteredRows(selected) {
    const query = el("#search", root).value.trim().toLowerCase();
    const pos = el("#position", root).value;
    const club = el("#club", root).value;
    const maxPriceRaw = el("#max-price", root).value;
    const maxPrice = maxPriceRaw === "" ? Infinity : Number(maxPriceRaw);
    const minMins = Number(el("#min-mins", root).value) || 0;
    const hideUnavail = el("#hide-unavail", root).checked;
    const pool = tab === "watchlist" ? watchlist.map((id) => lookup.get(id)).filter(Boolean) : players;
    return pool
      .map((p) => ({ ...p, ...totals(p, selected) }))
      .filter((p) => (!pos || p.pos === pos)
        && (!club || p.team === club)
        && (p.price <= maxPrice)
        && ((p.minutes ?? 0) >= minMins)
        && (!hideUnavail || !p.status || p.status === "a" || p.status === "d")
        && `${p.name} ${p.full_name} ${p.team} ${p.team_full}`.toLowerCase().includes(query))
      .sort((a, b) => {
        if (a[sort] == null || b[sort] == null) return Number(a[sort] == null) - Number(b[sort] == null);
        return direction * (typeof a[sort] === "string" ? a[sort].localeCompare(b[sort]) : a[sort] - b[sort]);
      });
  }

  function sortBtn(key, label) {
    return `<button data-sort="${key}" aria-label="Sort by ${label}">${label}${key === sort ? (direction < 0 ? " ↓" : " ↑") : ""}</button>`;
  }

  function nameCell(p) {
    return `<button class="link" data-player="${p.id}">${escape(p.name)}</button>${availFlag(p)}${dreamPlayers.has(p.id) ? `<span class="pill dream-pill">Dream</span>` : ""}`;
  }

  function draw() {
    const selected = weeks();
    const rows = filteredRows(selected);
    const pagesCount = Math.ceil(rows.length / size);
    page = Math.min(page, Math.max(0, pagesCount - 1));
    el("#list-title", root).textContent = tab === "watchlist" ? "Player Watchlist" : "Player projections";
    el("#watchlist", root).textContent = `Watchlist (${watchlist.length}/15)`;
    for (const name of ["pool", "watchlist"]) el(`#${name}`, root).setAttribute("aria-pressed", tab === name);
    el("#watch-seg", root).hidden = tab !== "watchlist";
    el("#preset-seg", root).hidden = tab === "watchlist" && watchMode === "schedule";

    el("#scatter-box", root).innerHTML = explorerScatterSvg({
      players: rows, xKey: scatterX, yKey: scatterY, dreamPlayers, watchlist,
    });

    const missing = tab === "watchlist" ? watchlist.filter((id) => !lookup.has(id)) : [];
    const shown = rows.slice(page * size, (page + 1) * size);

    if (tab === "watchlist" && watchMode === "schedule") {
      const headers = [sortBtn("name", "Player"), "Pos", sortBtn("price", "Price"), sortBtn("xp", "Total xP"),
        ...selected.map((gw) => `GW${gw}`), "Watchlist"];
      list.innerHTML = (shown.length ? table(headers, shown.map((p) => [
        nameCell(p), posPill(p.pos), `£${number(p.price, 1)}m`, `<b>${number(p.xp, 2)}</b>`,
        ...selected.map((gw) => {
          const cell = p.weeks[gw];
          if (!cell) return `<span class="muted">—</span>`;
          const tier = fdrTier(cell.difficulty);
          const opp = String(cell.fixture_label || "—").split(" [")[0];
          const heat = xpHeatClass(cell.total_xp);
          return `<div class="heat-cell ${heat}"><b>${number(cell.total_xp, 1)}</b><small><span class="fdr-pill ${tier.cls}">${escape(opp)}</span></small></div>`;
        }),
        `<button data-watch="${p.id}">Remove</button>`,
      ])) : empty("Watch players from the player pool to see their fixture heatmap."))
        + missing.map((id) => `<p>Player ${id} is unavailable in this snapshot. <button data-watch="${id}">Remove</button></p>`).join("");
      paging.innerHTML = "";
      return;
    }

    let columns;
    let body;
    if (preset === "reality") {
      columns = [[sortBtn("name", "Player")], ["Pos"], [sortBtn("price", "Price")], [sortBtn("perGameweek", "xP / GW")],
        [sortBtn("pts_per_90", "Pts / 90")], ["Goals / xG"], ["Assists / xA"], ["Apps / Starts"], [sortBtn("actual_minutes", "Actual Mins")]];
      body = shown.map((p) => [
        nameCell(p), posPill(p.pos), `£${number(p.price, 1)}m`, number(p.perGameweek, 2),
        number(p.pts_per_90, 2), `${number(p.actual_goals)} / ${number(p.actual_xg, 2)}`,
        `${number(p.actual_assists)} / ${number(p.actual_xa, 2)}`,
        `${number(p.apps)} / ${number(p.actual_starts)}`, integer(p.actual_minutes),
      ]);
    } else if (preset === "attack") {
      columns = [[sortBtn("name", "Player")], ["Pos"], [sortBtn("price", "Price")], [sortBtn("xpGi", "xP GI")],
        [sortBtn("xpGoals", "xP G")], [sortBtn("xpAssists", "xP A")], [sortBtn("xpBonus", "xP Bonus")],
        [sortBtn("actual_xg", "xG")], [sortBtn("actual_xa", "xA")]];
      body = shown.map((p) => [
        nameCell(p), posPill(p.pos), `£${number(p.price, 1)}m`, `<b>${number(p.xpGi, 2)}</b>`,
        number(p.xpGoals, 2), number(p.xpAssists, 2), number(p.xpBonus, 2),
        number(p.actual_xg, 2), number(p.actual_xa, 2),
      ]);
    } else if (preset === "defence") {
      columns = [[sortBtn("name", "Player")], ["Pos"], [sortBtn("price", "Price")], [sortBtn("xpCs", "xP CS")],
        [sortBtn("xpDefcon", "xP DefCon")], [sortBtn("xpSaves", "xP Saves")], [sortBtn("xpConceded", "xP GC")],
        [sortBtn("actual_clean_sheets", "CS")], [sortBtn("defcon_hit_rate", "DefCon %")]];
      body = shown.map((p) => [
        nameCell(p), posPill(p.pos), `£${number(p.price, 1)}m`, number(p.xpCs, 2),
        number(p.xpDefcon, 2), number(p.xpSaves, 2), number(p.xpConceded, 2),
        number(p.actual_clean_sheets), p.defcon_hit_rate != null ? `${(p.defcon_hit_rate * 100).toFixed(0)}%` : "—",
      ]);
    } else {
      columns = [[sortBtn("name", "Player")], [sortBtn("pos", "Pos")], [sortBtn("team", "Club")],
        [sortBtn("price", "Price")], [sortBtn("xp", "xP")], [sortBtn("perGameweek", "xP / GW")],
        [sortBtn("value", "xP / £m")], [sortBtn("minutes", "xMins / GW")], ["Next Fixtures"],
        [sortBtn("ownership_pct", "Own %")]];
      body = shown.map((p) => {
        const minPct = Math.min(100, Math.max(0, ((p.minutes ?? 0) / 90) * 100));
        return [
          nameCell(p), posPill(p.pos), escape(p.team), `£${number(p.price, 1)}m`,
          number(p.xp, 2),
          `<span class="fdr-pill ${xpHeatClass(p.perGameweek)}">${number(p.perGameweek, 2)}</span>`,
          number(p.value, 2),
          `${number(p.minutes, 0)}<div class="mins-bar"><span style="width:${minPct.toFixed(0)}%"></span></div>`,
          fixturePills(p, selected, Math.min(4, selected.length)),
          `${number(p.ownership_pct, 1)}%`,
        ];
      });
    }

    const headers = [...columns.map((c) => c[0]), "Watch"];
    const rowsWithWatch = body.map((cells, i) => {
      const p = shown[i];
      return [...cells, `<button data-watch="${p.id}" aria-label="${watchlist.includes(p.id) ? "Remove" : "Watch"} ${escape(p.name)}">${watchlist.includes(p.id) ? "Remove" : "Watch"}</button>`];
    });

    list.innerHTML = (shown.length ? table(headers, rowsWithWatch)
      : empty(tab === "watchlist" && !watchlist.length ? "Watch players from the player pool to see them here." : "No matching players."))
      + missing.map((id) => `<p>Player ${id} is unavailable in this snapshot. <button data-watch="${id}">Remove</button></p>`).join("");
    paging.innerHTML = pagesCount > 1 ? `<button data-page="-1" ${page === 0 ? "disabled" : ""}>Previous</button><small>Page ${page + 1} of ${pagesCount}</small><button data-page="1" ${page + 1 === pagesCount ? "disabled" : ""}>Next</button>` : "";
  }

  function showPlayer(id) {
    const p = lookup.get(id);
    if (!p) return;
    const selected = weeks();
    const t = totals(p, selected);
    const peers = players.filter((pl) => pl.pos === p.pos).map((pl) => ({ id: pl.id, ...totals(pl, selected) }));
    peers.sort((a, b) => (b.xp ?? -Infinity) - (a.xp ?? -Infinity));
    const rank = peers.findIndex((pl) => pl.id === p.id) + 1;
    const avgVal = peers.filter((pl) => pl.value != null).reduce((acc, pl, _, arr) => acc + pl.value / arr.length, 0);
    const isWatched = watchlist.includes(p.id);
    const compEntries = Object.entries(components).map(([key, label]) => {
      const values = selected.map((week) => p.weeks[week]?.[key]);
      return { key, label, value: values.length && values.every(Number.isFinite) ? values.reduce((a, b) => a + b, 0) : null };
    });
    const gwRows = selected.map((gw) => {
      const cell = p.weeks[gw];
      return { gw, fixture: String(cell?.fixture_label || "—").split(" [")[0], difficulty: cell?.difficulty, xp: cell?.total_xp, xmins: cell?.xmins };
    });

    const banner = p.status && p.status !== "a"
      ? `<div class="${p.status === "d" ? "warn-banner" : "danger-banner"}"><b>${escape(statusLabel[p.status] || p.status)}</b>${p.chance != null ? ` (${p.chance}% chance)` : ""}${p.news ? ` · ${escape(p.news)}` : ""}</div>`
      : p.news ? `<p class="muted">${escape(p.news)}</p>` : "";

    const badges = [
      rank > 0 && rank <= 3 ? `<span class="verdict-badge verdict-good">#${rank} ${position[p.pos]}</span>` : "",
      t.value != null && avgVal > 0 && t.value >= avgVal * 1.1 ? `<span class="verdict-badge verdict-good">High Value</span>` : "",
      (t.minutes ?? 0) >= 80 ? `<span class="verdict-badge verdict-good">Nailed</span>` : (t.minutes ?? 0) < 60 ? `<span class="verdict-badge verdict-warn">Minutes Risk</span>` : "",
    ].filter(Boolean).join(" ");

    const actMins = Number(p.actual_minutes) || 0;
    const proj90 = (v) => (t.minutes && selected.length && v != null ? (v / ((t.minutes * selected.length) / 90)) : null);
    const act90 = (v) => (actMins > 0 && v != null ? v / (actMins / 90) : null);

    dialog.innerHTML = `
      <div class="title-row">
        <div><h2>${escape(p.full_name || p.name)}</h2><small>${escape(p.team_full || p.team)} · ${escape(position[p.pos])} · £${number(p.price, 1)}m · Own ${number(p.ownership_pct, 1)}%</small></div>
        <div class="row-center">
          <button type="button" id="dlg-watch" data-watch="${p.id}">${isWatched ? "Remove from Watchlist" : "Add to Watchlist"}</button>
          <form method="dialog"><button>Close</button></form>
        </div>
      </div>
      ${banner}
      ${badges ? `<div class="row-center" style="margin-bottom:8px">${badges}</div>` : ""}
      <div class="tiles">
        ${tile("Horizon xP", number(t.xp, 2), `${number(t.perGameweek, 2)} / GW`)}
        ${tile("xMins / GW", number(t.minutes, 1), `${t.minutes != null ? ((t.minutes / 90) * 100).toFixed(0) : "—"}% participation`)}
        ${tile("Value (xP / £m)", number(t.value, 2), avgVal > 0 ? `${signed(t.value - avgVal, 2)} vs ${position[p.pos]} avg` : "")}
        ${tile("Position Rank", rank > 0 ? `#${rank}` : "—", `of ${peers.length} ${position[p.pos]}s`)}
      </div>
      <h3>Projected scoring breakdown</h3>
      ${componentStackHtml(compEntries)}
      <h3>Fixtures &amp; projections</h3>
      ${gwProjectionBarsSvg(gwRows)}
      ${table(["GW", "Fixture", "FDR", "xP", "xMins"], gwRows.map((r) => {
        const tier = fdrTier(r.difficulty);
        return [r.gw, escape(r.fixture), `<span class="fdr-pill ${tier.cls}">${tier.label}</span>`, number(r.xp, 2), number(r.xmins, 1)];
      }))}
      <h3>Season actuals vs expected</h3>
      <div class="bullet-grid">
        ${bulletBarHtml(p.actual_goals, p.actual_xg, "Goals vs xG")}
        ${bulletBarHtml(p.actual_assists, p.actual_xa, "Assists vs xA")}
      </div>
      ${table(["Rate / 90", "Season Actual", "Projected"], [
        ["xP / Pts", number(p.pts_per_90, 2), number(t.rate, 2)],
        ["Goals / xG", number(act90(p.actual_xg), 2), number(proj90(t.xpGoals), 2)],
        ["Assists / xA", number(act90(p.actual_xa), 2), number(proj90(t.xpAssists), 2)],
        ["Minutes", `${integer(actMins)} total (${number(p.apps)} apps)`, `${number(t.minutes, 1)} / GW`],
      ])}`;
    el("#dlg-watch", dialog).addEventListener("click", async (event) => {
      const btn = event.target;
      btn.disabled = true;
      try {
        ({ watchlist } = await savePrefs({ playerId: p.id, watched: !watchlist.includes(p.id) }));
        btn.textContent = watchlist.includes(p.id) ? "Remove from Watchlist" : "Add to Watchlist";
        draw();
      } catch (error) {
        message(watchStatus, error);
      } finally {
        btn.disabled = false;
      }
    });
    dialog.showModal();
  }

  function showDreamTeam() {
    const selected = weeks();
    const firstWeek = selected[0];
    const lastWeek = selected.at(-1);
    const result = data.dream_teams?.[`${firstWeek}-${lastWeek}`];
    dreamPlayers = new Set(result?.player_ids ?? []);
    dreamResult.replaceChildren();
    if (result) {
      const squad = result.player_ids.map((id) => lookup.get(id)).filter(Boolean);
      const xi = pickStartingXI(squad, selected, result);
      const spentPct = Math.min(100, (xi.totalCost / 100) * 100);
      const summary = `<div class="tiles">
        ${tile("Formation", escape(xi.formation), `${xi.starters.length} XI + ${xi.bench.length} Bench`)}
        ${tile(`GW${firstWeek} XI xP (w/ C)`, number(xi.gw1XiXp, 1), "Starting XI + Captain bonus")}
        ${tile("Horizon Squad xP", number(result.total_xp ?? xi.horizonSquadXp, 1), `GW ${firstWeek}–${lastWeek}`)}
        <div class="tile"><small>Budget Spent</small><b>£${number(xi.totalCost, 1)}m</b><span class="sub">£${number(result.leftover ?? Math.max(0, 100 - xi.totalCost), 1)}m ITB</span><div class="budget-bar"><span style="width:${spentPct.toFixed(0)}%"></span></div></div>
      </div>`;

      if (dreamMode === "pitch") {
        const card = (p) => {
          const isC = p.id === xi.captainId;
          const isV = p.id === xi.viceId;
          const badge = isC ? `<span class="cap-badge" title="Captain">C</span>` : isV ? `<span class="cap-badge vc" title="Vice-Captain">V</span>` : "";
          return `<button type="button" class="pitch-card" data-player="${p.id}" aria-label="${escape(`${p.name}, ${p.team}, £${number(p.price, 1)}m, ${number(totals(p, selected).xp, 1)} xP`)}">
            ${badge}
            <span class="pc-name">${escape(p.name)}</span>
            <span class="pc-meta">${escape(p.team)} · £${number(p.price, 1)}m</span>
            <span class="pc-xp">${number(totals(p, selected).xp, 1)} xP</span>
          </button>`;
        };
        const rows = ["G", "D", "M", "F"].map((pos) => `<div class="pitch-row">${xi.starters.filter((p) => p.pos === pos).map(card).join("")}</div>`).join("");
        dreamResult.innerHTML = `${summary}<div class="pitch">${rows}</div>
          <div class="bench-tray"><small class="bench-label">Bench</small><div class="pitch-row">${xi.bench.map(card).join("")}</div></div>`;
      } else {
        const ordered = [...xi.starters, ...xi.bench];
        dreamResult.innerHTML = `${summary}${table(["Role", "Player", "Pos", "Club", "Price", "Horizon xP"], ordered.map((p) => {
          const isBench = xi.bench.includes(p);
          const role = p.id === xi.captainId ? "C" : p.id === xi.viceId ? "VC" : isBench ? "Bench" : "XI";
          return [role, `<button class="link" data-player="${p.id}">${escape(p.name)}</button>`, posPill(p.pos), escape(p.team), `£${number(p.price, 1)}m`, number(totals(p, selected).xp, 2)];
        }))}`;
      }
      dreamStatus.textContent = `GW ${firstWeek}–${lastWeek}${result.leftover != null ? ` · £${number(result.leftover, 1)}m remaining` : ""}`;
    } else {
      dreamStatus.textContent = selected.length
        ? "Dream Teams will appear after the first complete refresh."
        : "No unfinished Gameweeks in this snapshot.";
    }
    draw();
  }

  for (const selector of ["#search", "#position", "#club", "#max-price", "#min-mins", "#hide-unavail"]) {
    el(selector, root).addEventListener(selector === "#search" || selector === "#max-price" || selector === "#min-mins" ? "input" : "change", () => { page = 0; draw(); });
  }
  horizon.addEventListener("change", () => { page = 0; showDreamTeam(); });
  for (const name of ["pool", "watchlist"]) el(`#${name}`, root).addEventListener("click", () => { tab = name; page = 0; draw(); });
  root.querySelectorAll("[data-preset]").forEach((btn) => btn.addEventListener("click", () => {
    preset = btn.dataset.preset;
    root.querySelectorAll("[data-preset]").forEach((b) => b.classList.toggle("active", b === btn));
    page = 0;
    draw();
  }));
  root.querySelectorAll("[data-wmode]").forEach((btn) => btn.addEventListener("click", () => {
    watchMode = btn.dataset.wmode;
    root.querySelectorAll("[data-wmode]").forEach((b) => b.classList.toggle("active", b === btn));
    draw();
  }));
  root.querySelectorAll("[data-sx]").forEach((btn) => btn.addEventListener("click", () => {
    scatterX = btn.dataset.sx;
    root.querySelectorAll("[data-sx]").forEach((b) => b.classList.toggle("active", b === btn));
    draw();
  }));
  root.querySelectorAll("[data-sy]").forEach((btn) => btn.addEventListener("click", () => {
    scatterY = btn.dataset.sy;
    root.querySelectorAll("[data-sy]").forEach((b) => b.classList.toggle("active", b === btn));
    draw();
  }));
  root.querySelectorAll("[data-dmode]").forEach((btn) => btn.addEventListener("click", () => {
    dreamMode = btn.dataset.dmode;
    root.querySelectorAll("[data-dmode]").forEach((b) => b.classList.toggle("active", b === btn));
    showDreamTeam();
  }));

  el("#scatter-box", root).addEventListener("click", (event) => {
    const dot = event.target.closest("[data-player]");
    if (dot) showPlayer(Number(dot.dataset.player));
  });
  el("#scatter-box", root).addEventListener("keydown", (event) => {
    if ((event.key === "Enter" || event.key === " ") && event.target.dataset?.player) {
      event.preventDefault();
      showPlayer(Number(event.target.dataset.player));
    }
  });
  dreamResult.addEventListener("click", (event) => {
    const target = event.target.closest("[data-player]");
    if (target) showPlayer(Number(target.dataset.player));
  });

  function syncVisibleWatchlist() {
    if (!root.isConnected) {
      document.removeEventListener("visibilitychange", syncVisibleWatchlist);
    } else if (document.visibilityState === "visible" && !saving) {
      void getPrefs().then((state) => {
        if (!saving && root.isConnected) { watchlist = state.watchlist; draw(); }
      }).catch((error) => message(watchStatus, error));
    }
  }
  paging.addEventListener("click", (event) => {
    if (event.target.dataset.page) { page += Number(event.target.dataset.page); draw(); }
  });
  let saving = false;
  document.addEventListener("visibilitychange", syncVisibleWatchlist);
  list.addEventListener("click", async (event) => {
    const { sort: key, watch, player } = event.target.dataset;
    if (key) { direction = sort === key ? -direction : key === "name" || key === "team" || key === "pos" ? 1 : -1; sort = key; page = 0; draw(); }
    if (player) showPlayer(Number(player));
    if (watch && !saving) {
      const id = Number(watch);
      saving = true;
      event.target.disabled = true;
      try {
        ({ watchlist } = await savePrefs({ playerId: id, watched: !watchlist.includes(id) }));
        watchStatus.classList.remove("error");
        watchStatus.textContent = "Watchlist saved.";
        draw();
      } catch (error) {
        message(watchStatus, error);
      } finally {
        saving = false;
        event.target.disabled = false;
      }
    }
  });
  showDreamTeam();
}

function renderGfmTable(block) {
  const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
  if (lines.length < 2 || !lines[1].includes("---")) return `<pre>${escape(block)}</pre>`;
  const splitRow = (line) => line.replace(/^\||\|$/g, "").split("|").map((cell) => escape(cell.trim()));
  const headers = splitRow(lines[0]);
  const rows = lines.slice(2).map(splitRow);
  return table(headers, rows);
}

function noteHtml(markdown) {
  const parts = markdown.split(/\n\s*\n/);
  return parts.map((part) => {
    const trimmed = part.trim();
    if (!trimmed) return "";
    if (trimmed.startsWith("```")) return `<pre>${escape(trimmed.split("\n").slice(1, -1).join("\n"))}</pre>`;
    if (trimmed.startsWith("|")) return renderGfmTable(trimmed);
    const safe = escape(trimmed);
    return safe.split("\n").map((line) => {
      const heading = line.match(/^(#{1,6})\s+(.+)$/);
      if (heading) { const level = Math.min(6, heading[1].length + 1); return `<h${level}>${heading[2]}</h${level}>`; }
      return `<p>${line.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")}</p>`;
    }).join("");
  }).join("");
}

async function research(root) {
  const topics = await get("/research.json");
  root.innerHTML = `<h1>Research</h1><section class="card"><div class="row">
    <label>Find research topic<input type="search"></label><label>Topic<select></select></label></div></section>
    <article class="card" id="note"></article>`;
  const search = el("input", root);
  const select = el("select", root);
  const note = el("#note", root);
  let request = 0;
  async function show() {
    const current = ++request;
    const topic = topics.find((t) => t.slug === select.value);
    if (!topic) { note.innerHTML = empty("No matching topics."); return; }
    note.textContent = "Loading research note…";
    const path = `/research/${encodeURIComponent(topic.slug)}/${encodeURIComponent(topic.file)}`;
    try {
      const markdown = await get(path);
      if (current !== request) return;
      const repo = `https://github.com/JubileeZ/FPL-Jubilee-Ascent/blob/main/docs/research/${encodeURIComponent(topic.slug)}/`;
      const st = String(topic.status || "").toLowerCase();
      const stCls = st.includes("active") ? "status-active" : st.includes("shipped") ? "status-shipped" : "";
      note.innerHTML = `<div class="title-row"><span class="status-pill ${stCls}">${escape(topic.status)}</span><a href="${path}" download>Download note</a></div>
        <div class="note">${noteHtml(markdown)}</div>${topic.csv_files.length ? `<h3>Companion data</h3><ul>${topic.csv_files.map((name) => `<li><a href="${repo}${encodeURIComponent(name)}">${escape(name)}</a></li>`).join("")}</ul>` : ""}`;
    } catch (error) {
      if (current === request) message(note, error);
    }
  }
  function filter() {
    const query = search.value.trim().toLowerCase();
    select.innerHTML = topics.filter((t) => `${t.title} ${t.slug}`.toLowerCase().includes(query)).map((t) => option(t.slug, t.title)).join("");
    void show();
  }
  search.addEventListener("input", filter);
  select.addEventListener("change", show);
  filter();
}

async function methodology(root) {
  const data = await get("/methodology.json");
  const ledger = data.candidate_ledger_summary;
  const total = Math.max(1, (ledger.shipped_count || 0) + (ledger.dead_count || 0));
  const shippedPct = ((ledger.shipped_count || 0) / total) * 100;
  root.innerHTML = `<h1>Model Methodology</h1><p class="muted">Champion at build time · ${escape(data.champion)}</p>
    <section class="card"><h2>Projection Pipeline</h2>
      <div class="pipeline-flow">${data.pipeline_layers.map((layer, i) => `<div class="pipe-step"><small>Layer ${i + 1}</small><div><b>${escape(layer.name)}</b></div></div>`).join("")}</div>
    </section>
    ${data.pipeline_layers.map((layer) => `<details class="card" open><summary>${escape(layer.name)}</summary>
      <p>${escape(layer.summary)}</p><pre>${escape(layer.formula)}</pre><p>${escape(layer.details)}</p></details>`).join("")}
    <section class="card"><h2>Candidate policy</h2><p>${escape(ledger.policy)}</p>
      <div class="ratio-bar" role="img" aria-label="${ledger.shipped_count} shipped levers vs ${ledger.dead_count} dead levers">
        <span class="ratio-shipped" style="width:${shippedPct.toFixed(1)}%"></span>
        <span class="ratio-dead" style="width:${(100 - shippedPct).toFixed(1)}%"></span>
      </div>
      <div class="tiles">${tile("Shipped levers", ledger.shipped_count)}${tile("Dead levers", ledger.dead_count)}</div>
      <details><summary>Comparison Slate</summary><p>${escape(ledger.slate.join(", "))}</p></details></section>`;
}

const views = { performance, explorer, research, methodology };
async function renderPage() {
  const hash = location.hash.slice(1);
  const page = pages.includes(hash) ? hash : "performance";
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const root = document.createElement("div");
  root.textContent = "Loading dashboard…";
  main.replaceChildren(root);
  try {
    await views[page](root);
  } catch (error) {
    message(root, error);
  }
}

window.addEventListener("hashchange", renderPage);
void renderPage();
