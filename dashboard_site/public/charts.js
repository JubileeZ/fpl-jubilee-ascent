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

export function trajectoryChartSvg({ weeks, series, metric = "rank", logScale = false, chips = [] }) {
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

  const chipByGw = new Map(chips.map((c) => [c.event, normalizeChip(c.name)]));
  const paths = series.map((s, si) => {
    const valid = s.points.filter((p) => Number.isFinite(p.value) && (!isRank || p.value > 0));
    if (!valid.length) return "";
    const color = si === 0 ? "#68b6ff" : RIVAL_COLORS[(si - 1) % RIVAL_COLORS.length];
    const d = valid.map((p, i) => `${i === 0 ? "M" : "L"}${xScale(p.gw).toFixed(1)},${yScale(p.value).toFixed(1)}`).join(" ");
    const dash = si === 0 ? "" : ' stroke-dasharray="5 4"';
    const area = si === 0 && !isRank && valid.length > 1
      ? `<path d="${d} L${xScale(valid.at(-1).gw).toFixed(1)},${(pad.top + innerH).toFixed(1)} L${xScale(valid[0].gw).toFixed(1)},${(pad.top + innerH).toFixed(1)} Z" fill="#68b6ff" fill-opacity="0.08"/>`
      : "";
    const dots = valid.map((p) => {
      const cx = xScale(p.gw);
      const cy = yScale(p.value);
      const code = si === 0 ? chipByGw.get(p.gw) : null;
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

function niceAxisMax(val, floorVal) {
  const raw = Math.max(floorVal, (Number.isFinite(val) ? val : 0) * 1.15);
  if (raw <= 1) return Math.ceil(raw * 4) / 4;
  if (raw <= 2.5) return Math.ceil(raw * 2) / 2;
  return Math.ceil(raw);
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

function buildDumbbellRowSvg({ row, y, xOf, padLeft, plotW, readoutX, showObserved }) {
  const vals = [row.actual, row.expected, row.projected].filter(Number.isFinite);
  const lineY = y;
  const hasActual = showObserved && Number.isFinite(row.actual);
  const hasExp = showObserved && Number.isFinite(row.expected);
  const hasProj = Number.isFinite(row.projected);

  let connector = "";
  if (hasActual && hasExp) {
    const x1 = xOf(row.expected);
    const x2 = xOf(row.actual);
    const stroke = row.actual >= row.expected ? "#60e5b2" : "#ff8078";
    connector = `<line x1="${x1.toFixed(1)}" y1="${lineY}" x2="${x2.toFixed(1)}" y2="${lineY}" stroke="${stroke}" stroke-width="3" stroke-linecap="round"/>`;
  } else if (hasActual && hasProj) {
    const x1 = xOf(row.actual);
    const x2 = xOf(row.projected);
    connector = `<line x1="${x1.toFixed(1)}" y1="${lineY}" x2="${x2.toFixed(1)}" y2="${lineY}" stroke="#6c6d75" stroke-width="1.8" stroke-dasharray="3 3"/>`;
  }

  // Nudge diamond slightly if horizontally close to another plotted marker so all shapes remain legible.
  const projX = hasProj ? xOf(row.projected) : null;
  const nearOther = hasProj && (
    (hasActual && Math.abs(projX - xOf(row.actual)) < 7) ||
    (hasExp && Math.abs(projX - xOf(row.expected)) < 7)
  );
  const projY = nearOther ? lineY - 7 : lineY;

  const markers = [
    hasExp ? `<circle cx="${xOf(row.expected).toFixed(1)}" cy="${lineY}" r="5.5" fill="#111215" stroke="#d7d7dc" stroke-width="2"/>` : "",
    hasActual ? `<circle cx="${xOf(row.actual).toFixed(1)}" cy="${lineY}" r="4.5" fill="#68b6ff" stroke="#111215" stroke-width="1.4"/>` : "",
    hasProj ? `<polygon points="${projX.toFixed(1)},${(projY - 5).toFixed(1)} ${(projX + 5).toFixed(1)},${projY.toFixed(1)} ${projX.toFixed(1)},${(projY + 5).toFixed(1)} ${(projX - 5).toFixed(1)},${projY.toFixed(1)}" fill="#ffba65" stroke="#111215" stroke-width="1.4"/>` : "",
  ].join("");

  const readoutParts = [
    hasActual ? row.actual.toFixed(2) : "—",
    ...(row.supportsExpected ? [hasExp ? row.expected.toFixed(2) : "—"] : (row.alignThreeSlots ? ["—"] : [])),
    hasProj ? row.projected.toFixed(2) : "—",
  ];
  const tipParts = [
    `${row.label}:`,
    hasActual ? `${row.actualLabel ?? "Actual"} ${row.actual.toFixed(2)}` : null,
    row.supportsExpected && hasExp ? `Opta ${row.expected.toFixed(2)}` : null,
    hasProj ? `${row.projLabel ?? "Projected"} ${row.projected.toFixed(2)}` : null,
  ].filter(Boolean).join(" · ");

  return `<g>
    <title>${esc(vals.length ? tipParts : `${row.label}: no data`)}</title>
    <text x="12" y="${lineY + 4}" fill="#d7d7dc" font-size="11.5" font-weight="600">${esc(row.label)}</text>
    <line x1="${padLeft}" y1="${lineY}" x2="${padLeft + plotW}" y2="${lineY}" stroke="#26272c" stroke-width="1.5"/>
    ${connector}
    ${markers}
    <text x="${readoutX}" y="${lineY + 4}" text-anchor="end" fill="#a0a0a8" font-size="11">${esc(readoutParts.join(" · "))}</text>
  </g>`;
}

export function realityCheckTriadHtml({
  pos = "M",
  actMins = 0,
  seasonMins = 0,
  actualGoals = null,
  actualXg = null,
  actualAssists = null,
  actualXa = null,
  g90 = null,
  xg90 = null,
  projG90 = null,
  a90 = null,
  xa90 = null,
  projA90 = null,
  cs90 = null,
  projCs90 = null,
  pts90 = null,
  projXp90 = null,
} = {}) {
  const actMinsKnown = Number.isFinite(actMins);
  const hasActMins = actMinsKnown && actMins > 0;
  const smallSample = hasActMins && actMins < 450;
  const hasSeasonPts = hasActMins && Number.isFinite(seasonMins) && seasonMins > 0 && Number.isFinite(pts90);

  const sampleBadge = !actMinsKnown
    ? `<span class="rc-pill rc-pill-muted"><b>Sample:</b> —</span>`
    : !hasActMins
      ? `<span class="rc-pill rc-pill-muted"><b>Sample:</b> 0 mins <span class="rc-delta rc-delta-flat">No actual mins</span></span>`
      : `<span class="rc-pill"><b>Sample:</b> ${Math.round(actMins).toLocaleString()} mins${smallSample ? ` <span class="verdict-badge verdict-warn">Small sample</span>` : ""}</span>`;

  const pillsHtml = `<div class="rc-pills">
    ${fmtDeltaPill(actualGoals, actualXg, "Goals")}
    ${fmtDeltaPill(actualAssists, actualXa, "Assists")}
    ${sampleBadge}
  </div>`;

  const legendHtml = `<div class="legend-row rc-legend" aria-hidden="true">
    <span class="legend-item"><span class="rc-swatch rc-swatch-actual"></span>Actual / 90</span>
    <span class="legend-item"><span class="rc-swatch rc-swatch-expected"></span>Opta Expected / 90</span>
    <span class="legend-item"><span class="rc-swatch rc-swatch-proj"></span>Projected / 90</span>
    <span class="legend-item"><span class="rc-swatch-line rc-line-pos"></span>Above</span>
    <span class="legend-item"><span class="rc-swatch-line rc-line-neg"></span>Below</span>
  </div>`;

  const attackRows = [
    { key: "goals", label: "Goals / 90", actual: hasActMins ? g90 : null, expected: hasActMins ? xg90 : null, projected: projG90, supportsExpected: true, alignThreeSlots: true },
    { key: "assists", label: "Assists / 90", actual: hasActMins ? a90 : null, expected: hasActMins ? xa90 : null, projected: projA90, supportsExpected: true, alignThreeSlots: true },
  ];
  const csRow = { key: "cs", label: "Clean Sheets / 90", actual: hasActMins ? cs90 : null, expected: null, projected: projCs90, supportsExpected: false, alignThreeSlots: true };
  const isLowAttackDef = pos === "D" && [g90, xg90, projG90, a90, xa90, projA90].every((v) => !Number.isFinite(v) || v < 0.05);
  const eventRows = (pos === "G" || isLowAttackDef) ? [csRow, ...attackRows] : [...attackRows, csRow];

  const eventVals = eventRows.flatMap((r) => [r.actual, r.expected, r.projected]).filter(Number.isFinite);
  const eventMax = niceAxisMax(eventVals.length ? Math.max(...eventVals) : 0, 0.5);

  const ptsRow = {
    key: "pts",
    label: "FPL Pts / 90",
    actualLabel: "Season Pts / 90",
    projLabel: "Projected xP / 90",
    actual: hasSeasonPts ? pts90 : null,
    expected: null,
    projected: projXp90,
    supportsExpected: false,
    alignThreeSlots: false,
  };
  const ptsVals = [ptsRow.actual, ptsRow.projected].filter(Number.isFinite);
  const ptsMax = niceAxisMax(ptsVals.length ? Math.max(...ptsVals) : 0, 4.0);

  const W = 640;
  const padLeft = 128;
  const padRight = 136;
  const plotW = W - padLeft - padRight;
  const readoutX = W - 12;
  const xEvent = (v) => padLeft + (Math.max(0, v) / eventMax) * plotW;
  const xPts = (v) => padLeft + (Math.max(0, v) / ptsMax) * plotW;

  const eventY = [34, 64, 94];
  const eventTicks = [0, eventMax / 2, eventMax].map((t) => {
    const x = xEvent(t).toFixed(1);
    return `<line x1="${x}" y1="18" x2="${x}" y2="108" stroke="#1e1f24" stroke-width="1"/>
      <text x="${x}" y="121" text-anchor="middle" fill="#6c6d75" font-size="9.5">${t.toFixed(2)}</text>`;
  }).join("");

  const ptsLineY = 160;
  const ptsTicks = [0, ptsMax / 2, ptsMax].map((t) => {
    const x = xPts(t).toFixed(1);
    return `<line x1="${x}" y1="146" x2="${x}" y2="172" stroke="#1e1f24" stroke-width="1"/>
      <text x="${x}" y="184" text-anchor="middle" fill="#6c6d75" font-size="9.5">${t.toFixed(1)}</text>`;
  }).join("");

  const H = 192;
  const svg = `<svg class="chart-svg rc-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Reality Check per-90 triad comparing actual, Opta expected, and projected rates">
    <text x="${padLeft}" y="12" fill="#8b8c94" font-size="9.5">EVENTS / 90</text>
    <text x="${readoutX}" y="12" text-anchor="end" fill="#6c6d75" font-size="9">ACT · OPTA · PROJ</text>
    ${eventTicks}
    ${eventRows.map((row, idx) => buildDumbbellRowSvg({ row, y: eventY[idx], xOf: xEvent, padLeft, plotW, readoutX, showObserved: hasActMins })).join("")}
    <line x1="12" y1="129" x2="${W - 12}" y2="129" stroke="#29292d" stroke-width="1"/>
    <text x="${padLeft}" y="142" fill="#8b8c94" font-size="9.5">FPL PTS / 90</text>
    <text x="${readoutX}" y="142" text-anchor="end" fill="#6c6d75" font-size="9">SEASON · PROJ</text>
    ${ptsTicks}
    ${buildDumbbellRowSvg({ row: ptsRow, y: ptsLineY, xOf: xPts, padLeft, plotW, readoutX, showObserved: hasSeasonPts })}
  </svg>`;

  const emptyNote = actMinsKnown && !hasActMins
    ? `<p class="muted rc-note">No completed club minutes yet — showing forward projection only.</p>`
    : "";

  return `<div class="rc-triad">${pillsHtml}${legendHtml}${svg}${emptyNote}</div>`;
}

export function clubXgHistoryChartSvg(fixtures) {
  const rows = (fixtures ?? []).filter((f) => Number.isFinite(f?.xg) || Number.isFinite(f?.xga));
  if (!rows.length) return `<p class="muted">No completed fixtures for this filter.</p>`;

  const W = 720;
  const H = 200;
  const pad = { top: 20, right: 16, bottom: 38, left: 36 };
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
    const tip = `GW${r.gw} ${r.label || ""}${score} · xG ${fmt(r.xg, 2)} vs xGA ${fmt(r.xga, 2)}`;
    const showLabel = rows.length <= 16 || i % Math.ceil(rows.length / 12) === 0 || i === rows.length - 1;
    const opp = String(r.opponent || "").slice(0, 3);
    const lbl = showLabel
      ? `<text x="${cx.toFixed(1)}" y="${H - 18}" text-anchor="middle" font-size="9.5" fill="#d7d7dc">G${r.gw}</text>`
        + `<text x="${cx.toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="8.5" fill="#ababb3">${esc(opp)}</text>`
      : "";
    return `<g><title>${esc(tip)}</title>`
      + `<rect x="${(cx - pairW / 2).toFixed(1)}" y="${yXg.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, pad.top + innerH - yXg).toFixed(1)}" rx="2" fill="#60e5b2" fill-opacity="0.88"/>`
      + `<rect x="${(cx - pairW / 2 + barW + 2).toFixed(1)}" y="${yXga.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, pad.top + innerH - yXga).toFixed(1)}" rx="2" fill="#ff8078" fill-opacity="0.85"/>`
      + `</g>${lbl}`;
  }).join("");

  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Club past Gameweek xG versus xGA">${grid}${bars}</svg>`;
}
