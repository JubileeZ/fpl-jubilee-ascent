const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fmt = (value, digits = 1) => Number.isFinite(value) ? value.toFixed(digits) : "—";
const fmtInt = (value) => Number.isFinite(value) ? Math.round(value).toLocaleString("en-GB") : "—";

const CHIP_META = {
  wildcard: { code: "WC", label: "Wildcard", color: "#68b6ff" },
  bboost: { code: "BB", label: "Bench Boost", color: "#b29aff" },
  freehit: { code: "FH", label: "Free Hit", color: "#60e5b2" },
  "3xc": { code: "TC", label: "Triple Captain", color: "#ffba65" },
};

const RIVAL_COLORS = ["#b29aff", "#60e5b2", "#ffba65"];

const COMP_COLORS = {
  xp_minutes: "#ababb3",
  xp_goals: "#68b6ff",
  xp_assists: "#b29aff",
  xp_clean_sheet: "#60e5b2",
  xp_bonus: "#ffba65",
  xp_defcon: "#64ddd9",
  xp_saves: "#b29aff",
};

export function fdrTier(difficulty) {
  if (difficulty == null || difficulty === "") return { label: "—", cls: "fdr-mid" };
  const value = Number(difficulty);
  if (!Number.isFinite(value)) return { label: "—", cls: "fdr-mid" };
  if (value <= 2.25) return { label: value % 1 === 0 ? String(value) : value.toFixed(1), cls: "fdr-easy" };
  if (value <= 3.5) return { label: value % 1 === 0 ? String(value) : value.toFixed(1), cls: "fdr-mid" };
  return { label: value % 1 === 0 ? String(value) : value.toFixed(1), cls: "fdr-hard" };
}

export function matchupTier(value, mode = "overall") {
  if (value == null || value === "") return { label: "—", cls: "fdr-mid" };
  const num = Number(value);
  if (!Number.isFinite(num)) return { label: "—", cls: "fdr-mid" };
  if (mode === "attack") {
    const label = num.toFixed(2);
    if (num >= 1.70) return { label, cls: "fdr-easy" };
    if (num < 1.20) return { label, cls: "fdr-hard" };
    return { label, cls: "fdr-mid" };
  }
  if (mode === "defence") {
    const label = num.toFixed(2);
    if (num <= 1.20) return { label, cls: "fdr-easy" };
    if (num > 1.70) return { label, cls: "fdr-hard" };
    return { label, cls: "fdr-mid" };
  }
  const label = `${num >= 0 ? "+" : ""}${num.toFixed(2)}`;
  if (num >= 0.40) return { label, cls: "fdr-easy" };
  if (num < -0.40) return { label, cls: "fdr-hard" };
  return { label, cls: "fdr-mid" };
}

export function summarizeScheduleAnomalies(clubs, weeks) {
  const bgwMap = new Map();
  const dgwMap = new Map();
  for (const club of clubs ?? []) {
    const code = club.club || club.club_full || "UNK";
    for (const gw of weeks ?? []) {
      const cell = club.weeks?.[String(gw)] ?? club.weeks?.[gw];
      const count = cell ? Number(cell.count ?? (cell.matches ? cell.matches.length : 1)) : 0;
      if (count === 0) {
        if (!bgwMap.has(gw)) bgwMap.set(gw, []);
        bgwMap.get(gw).push(code);
      } else if (count >= 2) {
        if (!dgwMap.has(gw)) dgwMap.set(gw, []);
        dgwMap.get(gw).push(code);
      }
    }
  }
  const toList = (map) => [...map.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([gw, codes]) => ({ gw, clubs: [...codes].sort() }));
  return { bgws: toList(bgwMap), dgws: toList(dgwMap) };
}

export function xpHeatClass(xpPerGw) {
  if (xpPerGw == null || xpPerGw === "") return "";
  const value = Number(xpPerGw);
  if (!Number.isFinite(value)) return "";
  if (value >= 7.0) return "xp-tier-4";
  if (value >= 5.0) return "xp-tier-3";
  if (value >= 3.0) return "xp-tier-2";
  return "xp-tier-1";
}

export function normalizeChip(name) {
  const key = String(name ?? "").toLowerCase();
  if (CHIP_META[key]) return CHIP_META[key].code;
  const upper = key.toUpperCase();
  if (["WC", "BB", "FH", "TC"].includes(upper)) return upper;
  return upper || "—";
}

function playerWindowXp(player, weeks) {
  if (!weeks?.length) return 0;
  let total = 0;
  for (const gw of weeks) {
    const xp = player?.weeks?.[gw]?.total_xp;
    if (Number.isFinite(xp)) total += xp;
  }
  return total;
}

function playerGwXp(player, gw) {
  const xp = player?.weeks?.[gw]?.total_xp;
  return Number.isFinite(xp) ? xp : 0;
}

export function pickStartingXI(squadPlayers, weeks, savedDream = null) {
  const byId = new Map(squadPlayers.map((p) => [p.id, p]));
  const totalCost = squadPlayers.reduce((sum, p) => sum + (Number(p.price) || 0), 0);
  const horizonSquadXp = squadPlayers.reduce((sum, p) => sum + playerWindowXp(p, weeks), 0);
  const firstGw = weeks?.[0];

  const validSaved = savedDream
    && Array.isArray(savedDream.lineup_ids) && savedDream.lineup_ids.length === 11
    && Array.isArray(savedDream.bench_ids) && savedDream.bench_ids.length === 4
    && savedDream.lineup_ids.every((id) => byId.has(id))
    && savedDream.bench_ids.every((id) => byId.has(id));

  let starters = [];
  let bench = [];
  let captainId = null;
  let viceId = null;

  if (validSaved) {
    starters = savedDream.lineup_ids.map((id) => byId.get(id));
    bench = savedDream.bench_ids.map((id) => byId.get(id));
    captainId = byId.has(savedDream.captain_id) && savedDream.lineup_ids.includes(savedDream.captain_id)
      ? savedDream.captain_id : null;
    viceId = byId.has(savedDream.vice_captain_id) && savedDream.lineup_ids.includes(savedDream.vice_captain_id)
      ? savedDream.vice_captain_id : null;
  } else {
    const scored = squadPlayers.map((p) => ({
      player: p,
      score: firstGw != null ? playerGwXp(p, firstGw) : playerWindowXp(p, weeks),
      horizon: playerWindowXp(p, weeks),
    })).sort((a, b) => b.score - a.score || b.horizon - a.horizon);

    const byPos = { G: [], D: [], M: [], F: [] };
    for (const item of scored) {
      if (byPos[item.player.pos]) byPos[item.player.pos].push(item);
    }

    const formations = [[3, 4, 3], [3, 5, 2], [4, 4, 2], [4, 3, 3], [4, 5, 1], [5, 3, 2], [5, 4, 1]];
    let bestScore = -Infinity;
    let bestSet = null;
    const gkStarter = byPos.G.slice(0, 1);
    for (const [d, m, f] of formations) {
      if (byPos.D.length < d || byPos.M.length < m || byPos.F.length < f) continue;
      const pick = [...gkStarter, ...byPos.D.slice(0, d), ...byPos.M.slice(0, m), ...byPos.F.slice(0, f)];
      const sum = pick.reduce((acc, item) => acc + item.score, 0);
      if (sum > bestScore) {
        bestScore = sum;
        bestSet = new Set(pick.map((item) => item.player.id));
      }
    }

    if (bestSet) {
      starters = scored.filter((item) => bestSet.has(item.player.id)).map((item) => item.player);
      const rest = scored.filter((item) => !bestSet.has(item.player.id)).map((item) => item.player);
      const benchGk = rest.filter((p) => p.pos === "G");
      const benchOut = rest.filter((p) => p.pos !== "G");
      bench = [...benchGk, ...benchOut];
    } else {
      starters = scored.slice(0, 11).map((item) => item.player);
      bench = scored.slice(11).map((item) => item.player);
    }
  }

  const rankedStarters = [...starters].sort((a, b) =>
    (firstGw != null ? playerGwXp(b, firstGw) - playerGwXp(a, firstGw) : 0)
    || (playerWindowXp(b, weeks) - playerWindowXp(a, weeks)));
  if (captainId == null && rankedStarters[0]) captainId = rankedStarters[0].id;
  if (viceId == null && rankedStarters[1]) viceId = rankedStarters[1].id;

  const counts = { D: 0, M: 0, F: 0 };
  for (const p of starters) if (p.pos in counts) counts[p.pos] += 1;
  const formation = `${counts.D}-${counts.M}-${counts.F}`;
  const gw1XiXp = firstGw == null ? null : starters.reduce((sum, p) => {
    const xp = playerGwXp(p, firstGw);
    return sum + xp + (p.id === captainId ? xp : 0);
  }, 0);

  return { starters, bench, captainId, viceId, formation, gw1XiXp, horizonSquadXp, totalCost };
}

function niceTicks(min, max, count = 4) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (min === max) return [min];
  const span = max - min;
  const rough = span / Math.max(1, count);
  const pow = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= rough) ?? rough;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const out = [];
  for (let v = start; v <= end + step * 1e-6; v += step) out.push(Number(v.toFixed(6)));
  return out;
}

function chipGlyph(code, x, y, color) {
  if (code === "WC") return `<polygon points="${x},${y - 7} ${x + 7},${y} ${x},${y + 7} ${x - 7},${y}" fill="${color}" stroke="#29292d" stroke-width="1.5"/>`;
  if (code === "FH") return `<polygon points="${x},${y - 7} ${x + 7},${y + 6} ${x - 7},${y + 6}" fill="${color}" stroke="#29292d" stroke-width="1.5"/>`;
  if (code === "BB") return `<rect x="${x - 5.5}" y="${y - 5.5}" width="11" height="11" rx="2" fill="${color}" stroke="#29292d" stroke-width="1.5"/>`;
  if (code === "TC") return `<polygon points="${x},${y - 8} ${x + 2.5},${y - 2.5} ${x + 8},${y - 2} ${x + 4},${y + 2} ${x + 5},${y + 7.5} ${x},${y + 4.5} ${x - 5},${y + 7.5} ${x - 4},${y + 2} ${x - 8},${y - 2} ${x - 2.5},${y - 2.5}" fill="${color}" stroke="#29292d" stroke-width="1.2"/>`;
  return `<circle cx="${x}" cy="${y}" r="5.5" fill="${color}" stroke="#29292d" stroke-width="1.5"/>`;
}

function formatAxisVal(value, metric) {
  if (metric === "rank") {
    if (value >= 1e6) return `${(value / 1e6).toFixed(value >= 1e7 ? 0 : 1)}M`;
    if (value >= 1e3) return `${Math.round(value / 1e3)}k`;
  }
  return fmtInt(value);
}

export function trajectoryChartSvg({ weeks, series, metric = "rank", logScale = false }) {
  if (!weeks?.length || !series?.length) return `<p class="muted">No Gameweek history to plot.</p>`;
  const W = 720;
  const H = 260;
  const pad = { top: 24, right: 20, bottom: 32, left: 60 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const isRank = metric === "rank";
  const transform = (v) => (isRank && logScale && v > 0 ? Math.log10(v) : v);

  const rawValues = [];
  for (const s of series) {
    for (const p of s.points) {
      if (Number.isFinite(p.value) && (!isRank || p.value > 0)) rawValues.push(p.value);
    }
  }
  if (!rawValues.length) return `<p class="muted">No numeric points for this metric.</p>`;

  const tVals = rawValues.map(transform);
  let yMin = Math.min(...tVals);
  let yMax = Math.max(...tVals);
  if (yMin === yMax) { yMin -= 1; yMax += 1; }
  const margin = (yMax - yMin) * 0.08;
  yMin -= margin;
  yMax += margin;

  const xScale = (gw) => {
    const idx = weeks.indexOf(gw);
    if (weeks.length === 1) return pad.left + innerW / 2;
    return pad.left + (Math.max(0, idx) / (weeks.length - 1)) * innerW;
  };
  const yScale = (val) => {
    const t = transform(val);
    const ratio = (t - yMin) / (yMax - yMin);
    return isRank ? pad.top + ratio * innerH : pad.top + (1 - ratio) * innerH;
  };

  let gridTicks = [];
  if (isRank && logScale) {
    const pMin = Math.floor(Math.min(...tVals));
    const pMax = Math.ceil(Math.max(...tVals));
    for (let p = pMin; p <= pMax; p++) gridTicks.push(10 ** p);
    gridTicks = gridTicks.filter((v) => transform(v) >= yMin && transform(v) <= yMax);
    if (!gridTicks.length) gridTicks = [Math.min(...rawValues), Math.max(...rawValues)];
  } else {
    gridTicks = niceTicks(yMin, yMax, 4);
  }

  const gridLines = gridTicks.map((t) => {
    const y = yScale(t);
    return `<line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}" stroke="#333337" stroke-width="1"/>`
      + `<text x="${pad.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#ababb3">${esc(formatAxisVal(t, metric))}</text>`;
  }).join("");

  const step = Math.max(1, Math.ceil(weeks.length / 10));
  const xLabels = weeks.map((gw, i) => {
    if (i % step !== 0 && i !== weeks.length - 1) return "";
    return `<text x="${xScale(gw).toFixed(1)}" y="${H - 10}" text-anchor="middle" font-size="11" fill="#ababb3">GW${gw}</text>`;
  }).join("");

  const paths = series.map((s, si) => {
    const valid = s.points.filter((p) => Number.isFinite(p.value) && (!isRank || p.value > 0));
    if (!valid.length) return "";
    const chipByGw = new Map((s.chips ?? []).map((c) => [c.event, normalizeChip(c.name)]));
    const color = si === 0 ? "#68b6ff" : RIVAL_COLORS[(si - 1) % RIVAL_COLORS.length];
    const d = valid.map((p, i) => `${i === 0 ? "M" : "L"}${xScale(p.gw).toFixed(1)},${yScale(p.value).toFixed(1)}`).join(" ");
    const dash = si === 0 ? "" : ' stroke-dasharray="5 4"';
    const area = si === 0 && !isRank && valid.length > 1
      ? `<path d="${d} L${xScale(valid.at(-1).gw).toFixed(1)},${(pad.top + innerH).toFixed(1)} L${xScale(valid[0].gw).toFixed(1)},${(pad.top + innerH).toFixed(1)} Z" fill="#68b6ff" fill-opacity="0.08"/>`
      : "";
    const dots = valid.map((p) => {
      const cx = xScale(p.gw);
      const cy = yScale(p.value);
      const code = chipByGw.get(p.gw);
      const tip = `${s.name} · GW${p.gw}: ${formatAxisVal(p.value, metric)}${code ? ` (${code})` : ""}`;
      if (code) {
        return `<g>${chipGlyph(code, cx, cy, color)}<text x="${cx.toFixed(1)}" y="${(cy - 11).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="${color}">${code}</text><title>${esc(tip)}</title></g>`;
      }
      return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${si === 0 ? 3.5 : 2.5}" fill="${color}" stroke="#29292d" stroke-width="1"><title>${esc(tip)}</title></circle>`;
    }).join("");
    return `${area}<path d="${d}" fill="none" stroke="${color}" stroke-width="${si === 0 ? 2.5 : 1.75}"${dash} stroke-linejoin="round" stroke-linecap="round"/>${dots}`;
  }).join("");

  const label = isRank ? `Overall Rank trajectory${logScale ? " (log scale, lower is better)" : " (lower is better)"}`
    : metric === "total" ? "Cumulative Points trajectory" : "Gameweek Net Points trajectory";
  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">
    ${gridLines}${xLabels}${paths}
  </svg>`;
}

export function deltaComboChartSvg({ weeks, chips = [] }) {
  if (!weeks?.length) return `<p class="muted">No delta data available.</p>`;
  const W = 720;
  const H = 220;
  const pad = { top: 24, right: 50, bottom: 32, left: 46 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const deltas = weeks.map((w) => w.delta);
  const cums = weeks.map((w) => w.cumDelta);
  const maxAbs = Math.max(1, ...deltas.map((d) => Math.abs(d)));
  const cumMin = Math.min(0, ...cums);
  const cumMax = Math.max(1, ...cums);
  const cumSpan = Math.max(1, cumMax - cumMin);

  const barStep = innerW / weeks.length;
  const barW = Math.max(4, Math.min(26, barStep * 0.62));
  const yZero = pad.top + innerH / 2;
  const yBar = (v) => yZero - (v / (maxAbs * 1.15)) * (innerH / 2);
  const yCum = (v) => pad.top + innerH - ((v - cumMin) / cumSpan) * innerH;
  const chipByGw = new Map(chips.map((c) => [c.event, normalizeChip(c.name)]));

  const bars = weeks.map((w, i) => {
    const cx = pad.left + i * barStep + barStep / 2;
    const y = yBar(w.delta);
    const h = Math.max(1, Math.abs(y - yZero));
    const top = w.delta >= 0 ? y : yZero;
    const fill = w.delta >= 0 ? "#60e5b2" : "#ff8078";
    const chip = chipByGw.get(w.gw);
    const tip = `GW${w.gw}: ${w.delta >= 0 ? "+" : ""}${w.delta} vs avg (Cum: ${w.cumDelta >= 0 ? "+" : ""}${w.cumDelta})${chip ? ` · ${chip}` : ""}`;
    const chipTag = chip ? `<text x="${cx.toFixed(1)}" y="${(w.delta >= 0 ? top - 4 : top + h + 11).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#68b6ff">${chip}</text>` : "";
    return `<rect x="${(cx - barW / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${fill}" fill-opacity="0.82"><title>${esc(tip)}</title></rect>${chipTag}`;
  }).join("");

  const linePath = weeks.map((w, i) => {
    const cx = pad.left + i * barStep + barStep / 2;
    return `${i === 0 ? "M" : "L"}${cx.toFixed(1)},${yCum(w.cumDelta).toFixed(1)}`;
  }).join(" ");

  const step = Math.max(1, Math.ceil(weeks.length / 10));
  const xLabels = weeks.map((w, i) => {
    if (i % step !== 0 && i !== weeks.length - 1) return "";
    const cx = pad.left + i * barStep + barStep / 2;
    return `<text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" font-size="11" fill="#ababb3">GW${w.gw}</text>`;
  }).join("");

  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Weekly and cumulative points delta versus FPL global average">
    <line x1="${pad.left}" y1="${yZero.toFixed(1)}" x2="${W - pad.right}" y2="${yZero.toFixed(1)}" stroke="#94a3b8" stroke-width="1"/>
    <text x="${pad.left - 6}" y="${pad.top + 8}" text-anchor="end" font-size="10.5" fill="#60e5b2">+${fmtInt(maxAbs)}</text>
    <text x="${pad.left - 6}" y="${yZero + 4}" text-anchor="end" font-size="10.5" fill="#ababb3">0</text>
    <text x="${pad.left - 6}" y="${H - pad.bottom}" text-anchor="end" font-size="10.5" fill="#ff8078">-${fmtInt(maxAbs)}</text>
    <text x="${W - pad.right + 6}" y="${pad.top + 8}" text-anchor="start" font-size="10.5" fill="#68b6ff">${cumMax >= 0 ? "+" : ""}${fmtInt(cumMax)}</text>
    <text x="${W - pad.right + 6}" y="${H - pad.bottom}" text-anchor="start" font-size="10.5" fill="#68b6ff">${cumMin >= 0 ? "+" : ""}${fmtInt(cumMin)}</text>
    ${bars}
    <path d="${linePath}" fill="none" stroke="#68b6ff" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>
    ${xLabels}
  </svg>`;
}

export function chipAdoptionChartSvg({ globalWeeks, userChips = [] }) {
  const keys = Object.keys(globalWeeks ?? {}).map(Number).filter(Number.isFinite).sort((a, b) => a - b);
  const rows = keys.map((gw) => {
    const info = globalWeeks[gw];
    const ranked = Number(info?.ranked_count) || 0;
    const plays = Array.isArray(info?.chip_plays) ? info.chip_plays : [];
    const byChip = {};
    let total = 0;
    for (const p of plays) {
      const pct = ranked > 0 ? (Number(p.num_played) / ranked) * 100 : 0;
      byChip[p.chip_name] = pct;
      total += pct;
    }
    return { gw, byChip, total };
  }).filter((r) => r.total > 0);
  if (!rows.length) return `<p class="muted">No global chip adoption data yet.</p>`;

  const W = 720;
  const H = 170;
  const pad = { top: 22, right: 16, bottom: 28, left: 42 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;
  const maxPct = Math.max(5, ...rows.map((r) => r.total));
  const barStep = innerW / rows.length;
  const barW = Math.max(5, Math.min(28, barStep * 0.65));
  const userByGw = new Map(userChips.map((c) => [c.event, normalizeChip(c.name)]));
  const chipOrder = ["bboost", "3xc", "wildcard", "freehit"];

  const cols = rows.map((r, i) => {
    const cx = pad.left + i * barStep + barStep / 2;
    let yCursor = pad.top + innerH;
    const segs = chipOrder.map((name) => {
      const pct = r.byChip[name] || 0;
      if (pct <= 0) return "";
      const h = (pct / (maxPct * 1.1)) * innerH;
      yCursor -= h;
      const meta = CHIP_META[name];
      return `<rect x="${(cx - barW / 2).toFixed(1)}" y="${yCursor.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" fill="${meta.color}"><title>GW${r.gw} ${meta.label}: ${pct.toFixed(1)}%</title></rect>`;
    }).join("");
    const userCode = userByGw.get(r.gw);
    const marker = userCode
      ? `<line x1="${cx.toFixed(1)}" y1="${pad.top}" x2="${cx.toFixed(1)}" y2="${pad.top + innerH}" stroke="#f5f5f7" stroke-width="1.5" stroke-dasharray="3 2"/><text x="${cx.toFixed(1)}" y="${pad.top - 5}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#f5f5f7">${userCode}</text>`
      : "";
    return `${segs}${marker}`;
  }).join("");

  const step = Math.max(1, Math.ceil(rows.length / 10));
  const xLabels = rows.map((r, i) => {
    if (i % step !== 0 && i !== rows.length - 1) return "";
    const cx = pad.left + i * barStep + barStep / 2;
    return `<text x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#ababb3">GW${r.gw}</text>`;
  }).join("");

  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Global chip adoption percentage by Gameweek">
    <text x="${pad.left - 6}" y="${pad.top + 8}" text-anchor="end" font-size="10.5" fill="#ababb3">${maxPct.toFixed(0)}%</text>
    <text x="${pad.left - 6}" y="${pad.top + innerH}" text-anchor="end" font-size="10.5" fill="#ababb3">0%</text>
    <line x1="${pad.left}" y1="${pad.top + innerH}" x2="${W - pad.right}" y2="${pad.top + innerH}" stroke="#494950" stroke-width="1"/>
    ${cols}${xLabels}
  </svg>`;
}

export function percentBarSvg(pct, { cls = "bar-svg", fill = "#60e5b2", height = 8 } = {}) {
  const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
  return `<svg class="${esc(cls)}" viewBox="0 0 100 ${height}" preserveAspectRatio="none" aria-hidden="true"><rect x="0" y="0" width="${clamped.toFixed(1)}" height="${height}" rx="${(height / 2).toFixed(1)}" fill="${esc(fill)}"/></svg>`;
}

export function componentStackHtml(entries) {
  const positives = entries.filter((e) => e.key !== "xp_conceded" && Number.isFinite(e.value) && e.value > 0);
  const conceded = entries.find((e) => e.key === "xp_conceded");
  const totalPos = positives.reduce((sum, e) => sum + e.value, 0);
  if (totalPos <= 0) return `<p class="muted">No positive component projections in this horizon.</p>`;

  let cursor = 0;
  const segments = positives.map((e) => {
    const share = (e.value / totalPos) * 100;
    const width = (e.value / totalPos) * 1000;
    const x = cursor;
    cursor += width;
    const color = COMP_COLORS[e.key] || "#ababb3";
    return `<rect x="${x.toFixed(2)}" y="0" width="${width.toFixed(2)}" height="22" fill="${color}"><title>${esc(e.label)}: ${e.value.toFixed(2)} xP (${share.toFixed(0)}%)</title></rect>`;
  }).join("");
  const legend = positives.map((e) => {
    const pct = (e.value / totalPos) * 100;
    return `<span class="comp-chip"><i class="comp-dot comp-dot-${esc(e.key)}"></i>${esc(e.label)} <b>${e.value.toFixed(2)}</b> <small>(${pct.toFixed(0)}%)</small></span>`;
  }).join("");
  const negPill = conceded && Number.isFinite(conceded.value) && conceded.value < 0
    ? `<span class="comp-chip comp-neg">Conceded <b>${conceded.value.toFixed(2)}</b></span>` : "";
  const aria = positives.slice(0, 3).map((e) => `${e.label} ${((e.value / totalPos) * 100).toFixed(0)}%`).join(", ");

  return `<svg class="comp-bar" viewBox="0 0 1000 22" preserveAspectRatio="none" role="img" aria-label="${esc(`Share of positive xP: ${aria}`)}">${segments}</svg><div class="comp-legend">${legend}${negPill}</div>`;
}

export function gwProjectionBarsSvg(gwRows) {
  if (!gwRows?.length) return `<p class="muted">No fixture projections in this horizon.</p>`;
  const W = 560;
  const H = 130;
  const pad = { top: 20, right: 12, bottom: 30, left: 12 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;
  const maxXp = Math.max(1, ...gwRows.map((r) => Math.max(0, Number(r.xp) || 0)));
  const step = innerW / gwRows.length;
  const barW = Math.max(12, Math.min(44, step * 0.68));
  const fillFor = (cls) => (cls === "fdr-easy" ? "#60e5b2" : cls === "fdr-hard" ? "#ff8078" : "#ababb3");

  const bars = gwRows.map((r, i) => {
    const cx = pad.left + i * step + step / 2;
    const val = Math.max(0, Number(r.xp) || 0);
    const h = (val / (maxXp * 1.15)) * innerH;
    const y = pad.top + innerH - h;
    const tier = fdrTier(r.difficulty);
    const opp = String(r.fixture || "—").split(" ")[0];
    return `<rect x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="4" fill="${fillFor(tier.cls)}" fill-opacity="0.82"><title>GW${r.gw} ${esc(r.fixture || "—")}: ${fmt(r.xp, 2)} xP (FDR ${tier.label})</title></rect>`
      + `<text x="${cx.toFixed(1)}" y="${(y - 4).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="#f5f5f7">${fmt(r.xp, 1)}</text>`
      + `<text x="${cx.toFixed(1)}" y="${H - 14}" text-anchor="middle" font-size="10" fill="#d7d7dc">GW${r.gw}</text>`
      + `<text x="${cx.toFixed(1)}" y="${H - 3}" text-anchor="middle" font-size="9" fill="#ababb3">${esc(opp)}</text>`;
  }).join("");

  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Gameweek expected points bars">${bars}</svg>`;
}

function expectedPoissonFloor3(lambda) {
  if (lambda <= 0) return 0;
  let term = Math.exp(-lambda);
  let sum = 0;
  const limit = Math.max(30, Math.ceil(lambda + 6 * Math.sqrt(lambda) + 12));
  for (let k = 0; k <= limit; k++) {
    if (k >= 3) sum += Math.floor(k / 3) * term;
    term *= lambda / (k + 1);
  }
  return sum;
}

export function projectedSavesFromPts(savePtsPer90) {
  if (!Number.isFinite(savePtsPer90) || savePtsPer90 <= 0) return savePtsPer90 === 0 ? 0 : null;
  let lo = 0;
  let hi = Math.max(6, savePtsPer90 * 3 + 6);
  while (expectedPoissonFloor3(hi) < savePtsPer90 && hi < 60) hi *= 2;
  for (let i = 0; i < 32; i++) {
    const mid = (lo + hi) / 2;
    if (expectedPoissonFloor3(mid) < savePtsPer90) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}

function fmtDeltaPill(actual, expected, unitLabel) {
  const okA = Number.isFinite(actual);
  const okE = Number.isFinite(expected);
  if (!okA && !okE) return `<span class="rc-pill"><b>${esc(unitLabel)}:</b> —</span>`;
  if (!okA || !okE) return `<span class="rc-pill"><b>${esc(unitLabel)}:</b> ${fmt(actual, 0)} vs ${fmt(expected, 2)}</span>`;
  const delta = actual - expected;
  const cls = Math.abs(delta) < 0.05 ? "rc-delta-flat" : (delta > 0 ? "rc-delta-pos" : "rc-delta-neg");
  const sign = delta > 0 ? "+" : "";
  return `<span class="rc-pill"><b>${esc(unitLabel)}:</b> <span class="rc-pill-num">${actual}</span> vs ${expected.toFixed(2)} <span class="rc-delta ${cls}">${sign}${delta.toFixed(2)}</span></span>`;
}

function fmtMetricBadge(actual, expected, projected, expectedLabel) {
  if (expectedLabel && Number.isFinite(actual) && Number.isFinite(expected)) {
    const d = actual - expected;
    const cls = Math.abs(d) < 0.02 ? "rc-delta-flat" : (d > 0 ? "rc-delta-pos" : "rc-delta-neg");
    return `<span class="rc-delta ${cls}">${d > 0 ? "+" : ""}${d.toFixed(2)} vs ${esc(expectedLabel)}</span>`;
  }
  if (Number.isFinite(actual) && Number.isFinite(projected)) {
    const d = projected - actual;
    const cls = Math.abs(d) < 0.02 ? "rc-delta-flat" : (d > 0 ? "rc-delta-pos" : "rc-delta-neg");
    return `<span class="rc-delta ${cls}">${d > 0 ? "+" : ""}${d.toFixed(2)} proj</span>`;
  }
  return "";
}

function renderRcBarRow(label, value, max, color, digits = 2) {
  const W = 140;
  const H = 8;
  const ok = Number.isFinite(value);
  const w = ok && max > 0 ? Math.max(value > 0 ? 3 : 0, Math.min(W, (Math.max(0, value) / max) * W)) : 0;
  const fill = ok && w > 0 ? `<rect x="0" y="0" width="${w.toFixed(1)}" height="${H}" rx="4" fill="${color}"/>` : "";
  return `<div class="rc-bar-row">
    <span class="rc-bar-lbl">${esc(label)}</span>
    <svg class="rc-bar-svg" viewBox="0 0 ${W} ${H}" aria-hidden="true">
      <rect x="0" y="0" width="${W}" height="${H}" rx="4" fill="#1e1f24"/>
      ${fill}
    </svg>
    <span class="rc-bar-val">${ok ? value.toFixed(digits) : "—"}</span>
  </div>`;
}

function renderRcCard({ title, bars, badge, digits = 2 }) {
  const finite = bars.map((b) => b.value).filter(Number.isFinite);
  const max = finite.length ? Math.max(0.05, ...finite) * 1.08 : 1;
  return `<div class="rc-card">
    <div class="rc-card-head">
      <span class="rc-card-title">${esc(title)}</span>
      ${badge}
    </div>
    <div class="rc-bars">
      ${bars.map((b) => renderRcBarRow(b.label, b.value, max, b.color, digits)).join("")}
    </div>
  </div>`;
}

export function realityCheckTriadHtml({
  pos = "M",
  actMins = 0,
  seasonMins = 0,
  actualGoals = null,
  actualXg = null,
  actualAssists = null,
  actualXa = null,
  actualCs = null,
  actualSaves = null,
  g90 = null,
  xg90 = null,
  projG90 = null,
  a90 = null,
  xa90 = null,
  projA90 = null,
  cs90 = null,
  projCs90 = null,
  defconPts90 = null,
  projDefconPts90 = null,
  saves90 = null,
  projSaves90 = null,
  bonus90 = null,
  projBonus90 = null,
  pts90 = null,
  projXp90 = null,
} = {}) {
  const actMinsKnown = Number.isFinite(actMins);
  const hasActMins = actMinsKnown && actMins > 0;
  const smallSample = hasActMins && actMins < 450;
  const hasSeason = hasActMins && Number.isFinite(seasonMins) && seasonMins > 0;

  const sampleBadge = !actMinsKnown
    ? `<span class="rc-pill rc-pill-muted"><b>Sample:</b> —</span>`
    : !hasActMins
      ? `<span class="rc-pill rc-pill-muted"><b>Sample:</b> 0 mins <span class="rc-delta rc-delta-flat">No actual mins</span></span>`
      : `<span class="rc-pill"><b>Sample:</b> ${Math.round(actMins).toLocaleString()} mins${smallSample ? ` <span class="verdict-badge verdict-warn">Small sample</span>` : ""}</span>`;

  const pillsHtml = pos === "G"
    ? `<div class="rc-pills">
        <span class="rc-pill"><b>Clean Sheets:</b> <span class="rc-pill-num">${fmt(actualCs, 0)}</span></span>
        <span class="rc-pill"><b>Saves:</b> <span class="rc-pill-num">${fmt(actualSaves, 0)}</span></span>
        ${sampleBadge}
      </div>`
    : `<div class="rc-pills">
        ${fmtDeltaPill(actualGoals, actualXg, "Goals")}
        ${fmtDeltaPill(actualAssists, actualXa, "Assists")}
        ${sampleBadge}
      </div>`;

  const legendHtml = `<div class="legend-row rc-legend" aria-hidden="true">
    <span class="legend-item"><span class="rc-swatch-bar rc-bar-actual"></span>Actual / 90</span>
    ${pos === "G" ? "" : `<span class="legend-item"><span class="rc-swatch-bar rc-bar-opta"></span>Opta Expected / 90</span>`}
    <span class="legend-item"><span class="rc-swatch-bar rc-bar-proj"></span>Projected / 90</span>
  </div>`;

  const mkTwo = (title, actual, projected, actualLabel = "Act") => ({
    title,
    badge: fmtMetricBadge(actual, null, projected, null),
    bars: [
      { label: actualLabel, value: actual, color: "#68b6ff" },
      { label: "Proj", value: projected, color: "#ffba65" },
    ],
  });
  const mkThree = (title, actual, expected, projected, expLabel) => ({
    title,
    badge: fmtMetricBadge(actual, expected, projected, expLabel),
    bars: [
      { label: "Act", value: actual, color: "#68b6ff" },
      { label: "Opta", value: expected, color: "#8b8d98" },
      { label: "Proj", value: projected, color: "#ffba65" },
    ],
  });

  const ptsCard = mkTwo("FPL Pts / 90", hasSeason ? pts90 : null, projXp90, "Season");
  const goalsCard = mkThree("Goals / 90", hasActMins ? g90 : null, hasActMins ? xg90 : null, projG90, "xG");
  const assistsCard = mkThree("Assists / 90", hasActMins ? a90 : null, hasActMins ? xa90 : null, projA90, "xA");
  const csCard = mkTwo("Clean Sheets / 90", hasActMins ? cs90 : null, projCs90);
  const defconCard = mkTwo("DefCon Pts / 90", hasActMins ? defconPts90 : null, projDefconPts90);
  const savesCard = mkTwo("Saves / 90", hasActMins ? saves90 : null, projSaves90);
  const bonusCard = mkTwo("Bonus / 90", hasSeason ? bonus90 : null, projBonus90, "Season");

  const cardSpecs = pos === "G"
    ? [ptsCard, csCard, savesCard, bonusCard]
    : pos === "D"
      ? [ptsCard, csCard, defconCard, goalsCard, assistsCard, bonusCard]
      : pos === "F"
        ? [ptsCard, goalsCard, assistsCard, defconCard, bonusCard]
        : [ptsCard, goalsCard, assistsCard, csCard, defconCard, bonusCard];

  const gridCls = pos === "G" ? "rc-card-grid rc-grid-2" : "rc-card-grid";
  const gridHtml = `<div class="${gridCls}">${cardSpecs.map(renderRcCard).join("")}</div>`;

  const emptyNote = actMinsKnown && !hasActMins
    ? `<p class="muted rc-note">No completed club minutes yet — showing forward projection only.</p>`
    : "";

  return `<div class="rc-triad">${pillsHtml}${legendHtml}${gridHtml}${emptyNote}</div>`;
}

export function clubXgHistoryChartSvg(fixtures) {
  const rows = fixtures ?? [];
  if (!rows.length) return `<p class="muted">No completed fixtures for this filter.</p>`;

  const W = 52 + rows.length * 84;
  const H = 278;
  const pad = { top: 20, right: 16, bottom: 102, left: 36 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;
  const maxVal = Math.max(1.5, ...rows.flatMap((r) => [Number(r.xg) || 0, Number(r.xga) || 0]));
  const yMax = Math.ceil(maxVal * 2) / 2;
  const ticks = niceTicks(0, yMax, 4);
  const yScale = (v) => pad.top + innerH - (Math.max(0, v) / Math.max(0.1, yMax)) * innerH;

  const grid = ticks.map((t) => {
    const y = yScale(t);
    return `<line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}" stroke="#333337" stroke-width="1"/>`
      + `<text x="${pad.left - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#ababb3">${fmt(t, 1)}</text>`;
  }).join("");

  const step = innerW / rows.length;
  const pairW = Math.max(8, Math.min(34, step * 0.72));
  const barW = Math.max(3, (pairW - 2) / 2);

  const bars = rows.map((r, i) => {
    const cx = pad.left + i * step + step / 2;
    const xg = Math.max(0, Number(r.xg) || 0);
    const xga = Math.max(0, Number(r.xga) || 0);
    const yXg = yScale(xg);
    const yXga = yScale(xga);
    const score = r.goals_for != null && r.goals_against != null ? ` ${r.goals_for}-${r.goals_against}` : "";
    const delta = Number.isFinite(r.net_xgd) ? r.net_xgd : null;
    const net = (delta > 0 ? "+" : "") + fmt(delta, 2);
    const tip = `GW${r.gw} ${r.label || ""}${score} · xG ${fmt(r.xg, 2)} vs xGA ${fmt(r.xga, 2)} · Net xGD ${net}`;
    const color = (v) => v > 0 ? "#60e5b2" : v < 0 ? "#ff8078" : "#d7d7dc";
    const line = (y, value, fill = "#ababb3") =>
      `<text x="${cx}" y="${y}" text-anchor="middle" font-size="12" fill="${fill}">${esc(value)}</text>`;
    const lbl = line(195, `${fmt(r.xg, 2)} / ${fmt(r.xga, 2)}`)
      + line(215, `G${r.gw}`)
      + line(232, r.label || r.opponent, "#f5f5f7")
      + line(251, score ? `${r.result || ""}${score.replace("-", "–")}` : "—", color(r.goals_for - r.goals_against))
      + line(270, net, color(delta));
    return `<g><title>${esc(tip)}</title>`
      + `<rect x="${(cx - pairW / 2).toFixed(1)}" y="${yXg.toFixed(1)}" width="${barW.toFixed(1)}" height="${(pad.top + innerH - yXg).toFixed(1)}" rx="2" fill="#60e5b2" fill-opacity="0.88"/>`
      + `<rect x="${(cx - pairW / 2 + barW + 2).toFixed(1)}" y="${yXga.toFixed(1)}" width="${barW.toFixed(1)}" height="${(pad.top + innerH - yXga).toFixed(1)}" rx="2" fill="#ff8078" fill-opacity="0.85"/>`
      + `</g>${lbl}`;
  }).join("");

  return `<svg class="history-chart" width="${W}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Club past Gameweek xG versus xGA, result and Net xGD">${grid}${bars}</svg>`;
}

const SCATTER_QUADRANTS = {
  tr: { key: "tr", label: "Strong Both", corner: "STRONG ATT · STRONG DEF", color: "#60e5b2", bg: "#0d261f", tint: "rgba(96,229,178,0.04)" },
  tl: { key: "tl", label: "Att / Open", corner: "STRONG ATT · OPEN DEF", color: "#68b6ff", bg: "#102033", tint: "rgba(104,182,255,0.032)" },
  br: { key: "br", label: "Def / Low Att", corner: "LOW ATT · STRONG DEF", color: "#ffba65", bg: "#292014", tint: "rgba(255,186,101,0.032)" },
  bl: { key: "bl", label: "Struggling", corner: "STRUGGLING", color: "#ff8078", bg: "#2d1619", tint: "rgba(255,128,120,0.042)" },
};

function meanFinite(values) {
  const nums = values.filter(Number.isFinite);
  return nums.length ? nums.reduce((sum, v) => sum + v, 0) / nums.length : null;
}

export function summarizeClubXgScatter(clubs, { window = "season", venue = "all" } = {}) {
  const rows = [];
  for (const club of clubs ?? []) {
    const past = Array.isArray(club?.past_fixtures) ? club.past_fixtures : [];
    let filtered = past.filter((f) => Number.isFinite(f?.xg) && Number.isFinite(f?.xga));
    if (venue === "home") filtered = filtered.filter((f) => Boolean(f.is_home));
    else if (venue === "away") filtered = filtered.filter((f) => !f.is_home);
    if (window === "last_6") filtered = filtered.slice(-6);
    if (!filtered.length) continue;
    const xg = meanFinite(filtered.map((f) => f.xg));
    const xga = meanFinite(filtered.map((f) => f.xga));
    rows.push({
      club_id: club.club_id,
      club: club.club,
      club_full: club.club_full || club.club,
      matches: filtered.length,
      xg,
      xga,
      net_xgd: xg - xga,
      gf: meanFinite(filtered.map((f) => f.goals_for)),
      ga: meanFinite(filtered.map((f) => f.goals_against)),
      quadrant: "tr",
    });
  }
  const counts = { tr: 0, tl: 0, br: 0, bl: 0 };
  if (!rows.length) {
    return { clubs: [], avgXg: null, avgXga: null, minMatches: 0, maxMatches: 0, smallSample: false, counts };
  }
  const avgXg = meanFinite(rows.map((r) => r.xg));
  const avgXga = meanFinite(rows.map((r) => r.xga));
  for (const r of rows) {
    const q = r.xg >= avgXg ? (r.xga <= avgXga ? "tr" : "tl") : (r.xga <= avgXga ? "br" : "bl");
    r.quadrant = q;
    counts[q] += 1;
  }
  const matchCounts = rows.map((r) => r.matches);
  const minMatches = Math.min(...matchCounts);
  const maxMatches = Math.max(...matchCounts);
  return {
    clubs: rows,
    avgXg,
    avgXga,
    minMatches,
    maxMatches,
    smallSample: minMatches < 6,
    counts,
  };
}

const roundStep = (v) => Math.round(v * 1000) / 1000;
const floorStep = (v, step) => roundStep(Math.floor((v + 1e-9) / step) * step);
const ceilStep = (v, step) => roundStep(Math.ceil((v - 1e-9) / step) * step);

export function computeShiftSquareBounds(
  points,
  { defaultMin = 0.4, defaultMax = 2.6, margin = 0.15, expandMargin = 0.2, step = 0.2 } = {},
) {
  if (!points?.length) {
    return { xgMin: defaultMin, xgMax: defaultMax, xgaMin: defaultMin, xgaMax: defaultMax, expanded: false };
  }
  const xgVals = points.map((p) => p.xg).filter(Number.isFinite);
  const xgaVals = points.map((p) => p.xga).filter(Number.isFinite);
  if (!xgVals.length || !xgaVals.length) {
    return { xgMin: defaultMin, xgMax: defaultMax, xgaMin: defaultMin, xgaMax: defaultMax, expanded: false };
  }
  const minXg = Math.min(...xgVals);
  const maxXg = Math.max(...xgVals);
  const minXga = Math.min(...xgaVals);
  const maxXga = Math.max(...xgaVals);
  const fitsLocked = minXg >= defaultMin + margin - 1e-9
    && maxXg <= defaultMax - margin + 1e-9
    && minXga >= defaultMin + margin - 1e-9
    && maxXga <= defaultMax - margin + 1e-9;
  if (fitsLocked) {
    return { xgMin: defaultMin, xgMax: defaultMax, xgaMin: defaultMin, xgaMax: defaultMax, expanded: false };
  }
  let xgLo = minXg < defaultMin + margin - 1e-9 ? Math.max(0, floorStep(minXg - expandMargin, step)) : defaultMin;
  let xgHi = maxXg > defaultMax - margin + 1e-9 ? ceilStep(maxXg + expandMargin, step) : defaultMax;
  let xgaLo = minXga < defaultMin + margin - 1e-9 ? Math.max(0, floorStep(minXga - expandMargin, step)) : defaultMin;
  let xgaHi = maxXga > defaultMax - margin + 1e-9 ? ceilStep(maxXga + expandMargin, step) : defaultMax;
  const span = roundStep(Math.max(xgHi - xgLo, xgaHi - xgaLo));
  const matchSpan = (lo, hi) => {
    const deficit = span - (hi - lo);
    if (deficit <= 1e-9) return [roundStep(lo), roundStep(hi)];
    const half = roundStep(deficit / 2);
    let nextLo = roundStep(lo - half);
    let nextHi = roundStep(nextLo + span);
    if (nextLo < 0) {
      nextLo = 0;
      nextHi = roundStep(span);
    }
    return [nextLo, nextHi];
  };
  [xgLo, xgHi] = matchSpan(xgLo, xgHi);
  [xgaLo, xgaHi] = matchSpan(xgaLo, xgaHi);
  return { xgMin: xgLo, xgMax: xgHi, xgaMin: xgaLo, xgaMax: xgaHi, expanded: true };
}

function solveScatterLabels(items, plot, avgX, avgY) {
  const bw = 38;
  const bh = 18;
  const pad = 4;
  const minX = plot.left + bw / 2 + pad;
  const maxX = plot.left + plot.w - bw / 2 - pad;
  const minY = plot.top + bh / 2 + pad + 18;
  const maxY = plot.top + plot.h - bh / 2 - pad - 18;

  const placed = items.map((d) => {
    const origRight = d.px >= avgX;
    const origTop = d.py <= avgY;
    const dxOut = origRight ? 1 : -1;
    const dyOut = origTop ? -1 : 1;
    return {
      ...d,
      origRight,
      origTop,
      bw,
      bh,
      lx: Math.max(minX, Math.min(maxX, d.px + dxOut * 22)),
      ly: Math.max(minY, Math.min(maxY, d.py + dyOut * 16)),
    };
  });

  const clampRect = (p) => {
    p.lx = Math.max(minX, Math.min(maxX, p.lx));
    p.ly = Math.max(minY, Math.min(maxY, p.ly));
  };

  const pushApart = () => {
    for (let i = 0; i < placed.length; i++) {
      for (let j = i + 1; j < placed.length; j++) {
        const a = placed[i];
        const b = placed[j];
        const ox = (a.bw + b.bw) / 2 + 4 - Math.abs(a.lx - b.lx);
        const oy = (a.bh + b.bh) / 2 + 4 - Math.abs(a.ly - b.ly);
        if (ox > 0 && oy > 0) {
          if (ox < oy) {
            const s = a.lx <= b.lx ? -1 : 1;
            a.lx += s * ox * 0.5;
            b.lx -= s * ox * 0.5;
          } else {
            const s = a.ly <= b.ly ? -1 : 1;
            a.ly += s * oy * 0.5;
            b.ly -= s * oy * 0.5;
          }
          clampRect(a);
          clampRect(b);
        }
      }
    }
  };

  const pinClearance = (p) => {
    let fx = 0;
    let fy = 0;
    for (const d of placed) {
      const rx = Math.abs(p.lx - d.px);
      const ry = Math.abs(p.ly - d.py);
      const needX = p.bw / 2 + 7;
      const needY = p.bh / 2 + 7;
      if (rx < needX && ry < needY) {
        const dx = p.lx - d.px;
        const dy = p.ly - d.py;
        const sx = dx === 0 ? (p.origRight ? 1 : -1) : Math.sign(dx);
        const sy = dy === 0 ? (p.origTop ? -1 : 1) : Math.sign(dy);
        if (needX - rx < needY - ry) fx += sx * (needX - rx) * 0.5;
        else fy += sy * (needY - ry) * 0.5;
      }
    }
    p.lx += fx;
    p.ly += fy;
    clampRect(p);
  };

  for (let iter = 0; iter < 60; iter++) {
    for (const p of placed) {
      const d = Math.hypot(p.lx - p.px, p.ly - p.py);
      if (d > 26) {
        const pull = 0.04;
        p.lx += (p.px - p.lx) * pull;
        p.ly += (p.py - p.ly) * pull;
      }
      if (p.origRight !== (p.lx >= avgX)) {
        const sideX = p.origRight ? avgX + p.bw / 2 + 3 : avgX - p.bw / 2 - 3;
        p.lx += (sideX - p.lx) * 0.14;
      }
      if (p.origTop !== (p.ly <= avgY)) {
        const sideY = p.origTop ? avgY - p.bh / 2 - 3 : avgY + p.bh / 2 + 3;
        p.ly += (sideY - p.ly) * 0.14;
      }
      pinClearance(p);
      clampRect(p);
    }
    pushApart();
  }
  for (let k = 0; k < 20; k++) pushApart();
  return placed;
}

function scatterTicks(lo, hi, step) {
  const out = [];
  for (let v = lo; v <= hi + 1e-9; v = roundStep(v + step)) {
    out.push(roundStep(v));
  }
  return out;
}

export function clubXgScatterChartSvg(
  clubs,
  { window = "season", venue = "all", selectedClubId = null, showDiagonal = true } = {},
) {
  const summary = summarizeClubXgScatter(clubs, { window, venue });
  if (!summary.clubs.length) {
    return `<p class="muted club-scatter-empty">No completed Gameweeks yet this season — club xG vs xGA appears after GW1.</p>`;
  }
  const W = 562;
  const H = 532;
  const plot = { left: 54, top: 28, w: 450, h: 450 };
  const right = plot.left + plot.w;
  const bottom = plot.top + plot.h;
  const bounds = computeShiftSquareBounds(summary.clubs);
  const xSpan = bounds.xgaMax - bounds.xgaMin;
  const ySpan = bounds.xgMax - bounds.xgMin;
  const xScale = (xga) => plot.left + ((bounds.xgaMax - xga) / xSpan) * plot.w;
  const yScale = (xg) => bottom - ((xg - bounds.xgMin) / ySpan) * plot.h;
  const avgX = xScale(summary.avgXga);
  const avgY = yScale(summary.avgXg);
  const clipId = "club-scatter-plot-clip";

  const tints = `<g clip-path="url(#${clipId})">`
    + `<rect x="${avgX.toFixed(1)}" y="${plot.top}" width="${Math.max(0, right - avgX).toFixed(1)}" height="${Math.max(0, avgY - plot.top).toFixed(1)}" fill="${SCATTER_QUADRANTS.tr.tint}"/>`
    + `<rect x="${plot.left}" y="${plot.top}" width="${Math.max(0, avgX - plot.left).toFixed(1)}" height="${Math.max(0, avgY - plot.top).toFixed(1)}" fill="${SCATTER_QUADRANTS.tl.tint}"/>`
    + `<rect x="${avgX.toFixed(1)}" y="${avgY.toFixed(1)}" width="${Math.max(0, right - avgX).toFixed(1)}" height="${Math.max(0, bottom - avgY).toFixed(1)}" fill="${SCATTER_QUADRANTS.br.tint}"/>`
    + `<rect x="${plot.left}" y="${avgY.toFixed(1)}" width="${Math.max(0, avgX - plot.left).toFixed(1)}" height="${Math.max(0, bottom - avgY).toFixed(1)}" fill="${SCATTER_QUADRANTS.bl.tint}"/>`
    + `</g>`;

  const subGrid = xSpan <= 2.41
    ? scatterTicks(bounds.xgMin, bounds.xgMax, 0.2).map((t) => {
      const y = yScale(t).toFixed(1);
      const x = xScale(t - bounds.xgMin + bounds.xgaMin).toFixed(1);
      return `<line x1="${plot.left}" y1="${y}" x2="${right}" y2="${y}" stroke="#1f2128" stroke-width="1"/>`
        + `<line x1="${x}" y1="${plot.top}" x2="${x}" y2="${bottom}" stroke="#1f2128" stroke-width="1"/>`;
    }).join("")
    : "";

  const majorStep = 0.4;
  const yStart = ceilStep(bounds.xgMin, majorStep);
  const xStart = ceilStep(bounds.xgaMin, majorStep);
  const yTicks = scatterTicks(yStart, bounds.xgMax, majorStep);
  const xTicks = scatterTicks(xStart, bounds.xgaMax, majorStep);

  const gridAndTicks = subGrid
    + yTicks.map((t) => {
      const y = yScale(t).toFixed(1);
      return `<line x1="${plot.left}" y1="${y}" x2="${right}" y2="${y}" stroke="#2b2e37" stroke-width="1"/>`
        + `<text x="${plot.left - 8}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#9a9ca6">${t.toFixed(1)}</text>`;
    }).join("")
    + xTicks.map((t) => {
      const x = xScale(t).toFixed(1);
      return `<line x1="${x}" y1="${plot.top}" x2="${x}" y2="${bottom}" stroke="#2b2e37" stroke-width="1"/>`
        + `<text x="${x}" y="${bottom + 16}" text-anchor="middle" font-size="10.5" fill="#9a9ca6">${t.toFixed(1)}</text>`;
    }).join("");

  let diagSvg = "";
  if (showDiagonal) {
    const dLo = Math.max(bounds.xgMin, bounds.xgaMin);
    const dHi = Math.min(bounds.xgMax, bounds.xgaMax);
    if (dHi > dLo) {
      diagSvg = `<line data-club-diag x1="${xScale(dLo).toFixed(1)}" y1="${yScale(dLo).toFixed(1)}" x2="${xScale(dHi).toFixed(1)}" y2="${yScale(dHi).toFixed(1)}" stroke="#f5f5f7" stroke-opacity="0.14" stroke-width="1.2" clip-path="url(#${clipId})"/>`;
    }
  }

  const crosshairs = `<g class="club-crosshairs">`
    + `<line x1="${avgX.toFixed(1)}" y1="${plot.top}" x2="${avgX.toFixed(1)}" y2="${bottom}" stroke="#6c707d" stroke-width="1" stroke-dasharray="4 4"/>`
    + `<line x1="${plot.left}" y1="${avgY.toFixed(1)}" x2="${right}" y2="${avgY.toFixed(1)}" stroke="#6c707d" stroke-width="1" stroke-dasharray="4 4"/>`
    + `<text x="${avgX.toFixed(1)}" y="${plot.top - 8}" text-anchor="middle" font-size="10" font-weight="600" fill="#ababb3">avg ${summary.avgXga.toFixed(2)}</text>`
    + `<text x="${right + 6}" y="${(avgY + 3.5).toFixed(1)}" text-anchor="start" font-size="10" font-weight="600" fill="#ababb3">avg ${summary.avgXg.toFixed(2)}</text>`
    + `</g>`;

  const corners = `<g class="club-quad-labels" pointer-events="none">`
    + `<text x="${plot.left + 8}" y="${plot.top + 14}" font-size="8.8" font-weight="700" letter-spacing="0.06em" fill="#68b6ff" fill-opacity="0.68">${SCATTER_QUADRANTS.tl.corner}</text>`
    + `<text x="${right - 8}" y="${plot.top + 14}" text-anchor="end" font-size="8.8" font-weight="700" letter-spacing="0.06em" fill="#60e5b2" fill-opacity="0.72">${SCATTER_QUADRANTS.tr.corner}</text>`
    + `<text x="${plot.left + 8}" y="${bottom - 7}" font-size="8.8" font-weight="700" letter-spacing="0.06em" fill="#ff8078" fill-opacity="0.7">${SCATTER_QUADRANTS.bl.corner}</text>`
    + `<text x="${right - 8}" y="${bottom - 7}" text-anchor="end" font-size="8.8" font-weight="700" letter-spacing="0.06em" fill="#ffba65" fill-opacity="0.72">${SCATTER_QUADRANTS.br.corner}</text>`
    + `</g>`;

  const items = summary.clubs.map((c) => ({ ...c, px: xScale(c.xga), py: yScale(c.xg) }));
  const placed = solveScatterLabels(items, plot, avgX, avgY);

  const isSelected = (id) => selectedClubId != null && String(id) === String(selectedClubId);
  const leaders = [];
  const pins = [];
  const badges = [];
  for (const p of placed) {
    const q = SCATTER_QUADRANTS[p.quadrant];
    const selCls = isSelected(p.club_id) ? " is-selected" : "";
    const cidAttr = esc(p.club_id);
    const dist = Math.hypot(p.lx - p.px, p.ly - p.py);
    if (dist > 6) {
      leaders.push(`<line class="club-leader${selCls}" data-club-id="${cidAttr}" x1="${p.px.toFixed(1)}" y1="${p.py.toFixed(1)}" x2="${p.lx.toFixed(1)}" y2="${p.ly.toFixed(1)}" stroke="${q.color}" stroke-opacity="0.5" stroke-width="1"/>`);
    }
    pins.push(`<circle class="club-pin${selCls}" data-club-id="${cidAttr}" cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="${isSelected(p.club_id) ? "4.6" : "3.2"}" fill="${q.color}" stroke="#0b0d12" stroke-width="1.2"/>`);
    const label = `${p.club_full}: ${p.xg.toFixed(2)} xG, ${p.xga.toFixed(2)} xGA, ${p.matches} matches`;
    const ring = isSelected(p.club_id)
      ? `<rect class="club-sel-ring" x="${(p.lx - p.bw / 2 - 2.5).toFixed(1)}" y="${(p.ly - p.bh / 2 - 2.5).toFixed(1)}" width="${(p.bw + 5).toFixed(1)}" height="${(p.bh + 5).toFixed(1)}" rx="6.5" fill="none" stroke="#f5f5f7" stroke-width="1.6"/>`
      : "";
    badges.push(`<g class="club-node${selCls}" data-club-id="${cidAttr}" data-club="${esc(p.club)}" role="button" tabindex="0" aria-label="${esc(label)}">`
      + ring
      + `<rect x="${(p.lx - p.bw / 2).toFixed(1)}" y="${(p.ly - p.bh / 2).toFixed(1)}" width="${p.bw}" height="${p.bh}" rx="4.5" fill="${q.bg}" stroke="${q.color}" stroke-width="${isSelected(p.club_id) ? "1.6" : "1.1"}"/>`
      + `<text x="${p.lx.toFixed(1)}" y="${(p.ly + 3.4).toFixed(1)}" text-anchor="middle" font-size="9.6" font-weight="700" letter-spacing="0.03em" fill="${q.color}">${esc(p.club)}</text>`
      + `</g>`);
  }

  const axisTitles = `<text x="${(plot.left + plot.w / 2).toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11.2" font-weight="650" fill="#f5f5f7">xGA / match (inverted) <tspan font-weight="450" fill="#9a9ca6">Better Defence →</tspan></text>`
    + `<text x="15" y="${(plot.top + plot.h / 2).toFixed(1)}" text-anchor="middle" font-size="11.2" font-weight="650" fill="#f5f5f7" transform="rotate(-90 15 ${(plot.top + plot.h / 2).toFixed(1)})">xG / match <tspan font-weight="450" fill="#9a9ca6">Better Attack ↑</tspan></text>`;

  return `<svg class="club-scatter-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Club xG per match versus inverted xGA per match scatter plot">`
    + `<defs><clipPath id="${clipId}"><rect x="${plot.left}" y="${plot.top}" width="${plot.w}" height="${plot.h}"/></clipPath></defs>`
    + tints
    + gridAndTicks
    + diagSvg
    + `<rect x="${plot.left}" y="${plot.top}" width="${plot.w}" height="${plot.h}" fill="none" stroke="#30333e" stroke-width="1"/>`
    + crosshairs
    + corners
    + `<g class="club-layer-leaders">${leaders.join("")}</g>`
    + `<g class="club-layer-pins">${pins.join("")}</g>`
    + `<g class="club-layer-badges">${badges.join("")}</g>`
    + axisTitles
    + `</svg>`;
}
