import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import {
  projectedSavesFromPts,
  realityCheckTriadHtml,
  chipAdoptionChartSvg,
  clubXgHistoryChartSvg,
  clubXgScatterChartSvg,
  computeShiftSquareBounds,
  componentStackHtml,
  deltaComboChartSvg,
  fdrTier,
  gwProjectionBarsSvg,
  matchupTier,
  normalizeChip,
  pickStartingXI,
  summarizeClubXgScatter,
  summarizeScheduleAnomalies,
  trajectoryChartSvg,
  xpHeatClass,
} from "../dashboard_site/public/charts.js";
import {
  CAMERA_PRESETS,
  chartPlayers,
  computeScatterValue,
  playersAtPoint,
  projectionScene,
  scatterMetricLabel,
  sceneSvg,
} from "../dashboard_site/public/scatter3d.js";

test("Dream Team focus keeps all 15 outlined and dims other players without hiding them", () => {
  const players = Array.from({ length: 16 }, (_, id) => ({ id, name: `Player ${id}`, price: 5,
    perGameweek: 4, ownership_pct: 5, minutes: id === 0 ? 90 : 0, minutes_played: 100 }));
  const roles = new Map(players.slice(0, 15).map(({ id }) => [id, id < 11 ? "XI" : "Bench"]));
  const html = sceneSvg(projectionScene(players, "perGameweek"), "perGameweek", null, roles, [], true);
  assert.equal(html.match(/data-dream-role="XI"/g).length, 11);
  assert.equal(html.match(/data-dream-role="Bench"/g).length, 4);
  assert.match(html, /opacity="0.18">\s*<circle data-point="15"/);
  assert.match(html, /data-point="0"[^>]+r="6"/);
  assert.match(html, /data-point="1"[^>]+r="3"/);
});

test("fdrTier, xpHeatClass, and normalizeChip map thresholds accurately", () => {
  assert.deepEqual(fdrTier(2), { label: "2", cls: "fdr-easy" });
  assert.deepEqual(fdrTier(3), { label: "3", cls: "fdr-mid" });
  assert.deepEqual(fdrTier(4.2), { label: "4.2", cls: "fdr-hard" });
  assert.equal(fdrTier(null).cls, "fdr-mid");

  assert.equal(xpHeatClass(7.4), "xp-tier-4");
  assert.equal(xpHeatClass(5.0), "xp-tier-3");
  assert.equal(xpHeatClass(3.1), "xp-tier-2");
  assert.equal(xpHeatClass(1.2), "xp-tier-1");

  assert.equal(normalizeChip("wildcard"), "WC");
  assert.equal(normalizeChip("bboost"), "BB");
  assert.equal(normalizeChip("freehit"), "FH");
  assert.equal(normalizeChip("3xc"), "TC");
});

function makeSquad() {
  const mk = (id, pos, price, xp) => ({
    id, name: `P${id}`, pos, team: "ARS", price,
    weeks: { 16: { total_xp: xp }, 17: { total_xp: xp } },
  });
  return [
    mk(1, "G", 5.5, 4.5), mk(2, "G", 4.0, 2.0),
    mk(3, "D", 6.0, 5.2), mk(4, "D", 5.5, 4.8), mk(5, "D", 5.0, 4.6), mk(6, "D", 4.5, 3.0), mk(7, "D", 4.0, 1.5),
    mk(8, "M", 12.5, 8.5), mk(9, "M", 10.0, 7.2), mk(10, "M", 7.5, 5.9), mk(11, "M", 6.5, 5.5), mk(12, "M", 5.0, 4.1),
    mk(13, "F", 9.0, 6.8), mk(14, "F", 7.5, 6.1), mk(15, "F", 4.5, 2.5),
  ];
}

test("3D chart keeps eligible players identifiable, including identical coordinates and zero ownership", () => {
  const shared = { name: "Smith", price: 4.5, ownership_pct: 0, perGameweek: 3, rate: 4, minutes_played: 100 };
  const players = Array.from({ length: 251 }, (_, index) => ({ id: 1 + index, ...shared, team: "ARS" }));
  players[250].team = "MCI";
  players.push({ ...shared, id: 252, minutes_played: 0 }, { ...shared, id: 253, rate: null });
  const { plotted, unavailable } = chartPlayers(players, "rate", false);
  assert.equal(unavailable, 1);
  assert.equal(plotted.length, 251);
  assert.equal(chartPlayers(players, "rate", true).plotted.length, 252);
  const initial = projectionScene(plotted, "rate");
  const zoomed = projectionScene(plotted.toReversed(), "rate", { yaw: 0.62, pitch: 0.30, zoom: 2 });
  const [center] = zoomed.points;
  assert.notEqual(center.x, initial.points[0].x);
  const ids = playersAtPoint(zoomed.points, center.x, center.y, 1).map((p) => p.id);
  assert.equal(ids.length, 251);
  assert.equal(ids[250], 251);
});

test("pickStartingXI picks best legal formation and honors saved MILP picks", () => {
  const squad = makeSquad();
  const auto = pickStartingXI(squad, [16, 17]);
  assert.equal(auto.starters.length, 11);
  assert.equal(auto.bench.length, 4);
  assert.equal(auto.formation, "3-5-2");
  assert.equal(auto.captainId, 8);
  assert.equal(auto.viceId, 9);
  assert.equal(auto.bench[0].pos, "G");
  assert.ok(auto.gw1XiXp > 60);

  const saved = {
    lineup_ids: [1, 3, 4, 5, 6, 8, 9, 10, 11, 13, 14],
    bench_ids: [2, 12, 7, 15],
    captain_id: 9,
    vice_captain_id: 8,
  };
  const exact = pickStartingXI(squad, [16, 17], saved);
  assert.equal(exact.formation, "4-4-2");
  assert.equal(exact.captainId, 9);
  assert.equal(exact.viceId, 8);
  assert.deepEqual(exact.bench.map((p) => p.id), [2, 12, 7, 15]);
});

test("SVG and HTML chart builders produce valid accessible markup", () => {
  const traj = trajectoryChartSvg({
    weeks: [1, 2, 3],
    series: [
      { name: "Me", chips: [{ event: 2, name: "wildcard" }], points: [{ gw: 1, value: 500000 }, { gw: 2, value: 250000 }, { gw: 3, value: 120000 }] },
      { name: "Rival", chips: [{ event: 2, name: "freehit" }], points: [{ gw: 1, value: 600000 }, { gw: 2, value: 400000 }, { gw: 3, value: 300000 }] },
      { name: "No chips", points: [{ gw: 2, value: 350000 }] },
    ],
    metric: "rank",
    logScale: true,
  });
  assert.match(traj, /<svg[^>]+role="img"/);
  assert.match(traj, /stroke-dasharray="5 4"/);
  assert.match(traj, />WC<\/text><title>Me · GW2: 250k \(WC\)<\/title>/);
  assert.match(traj, />FH<\/text><title>Rival · GW2: 400k \(FH\)<\/title>/);
  assert.match(traj, /<title>No chips · GW2: 350k<\/title>/);

  const delta = deltaComboChartSvg({
    weeks: [{ gw: 1, delta: 12, cumDelta: 12 }, { gw: 2, delta: -6, cumDelta: 6 }],
    chips: [{ event: 1, name: "bboost" }],
  });
  assert.match(delta, /#60e5b2/);
  assert.match(delta, /#ff8078/);
  assert.match(delta, />BB</);

  const adopt = chipAdoptionChartSvg({
    globalWeeks: { 1: { ranked_count: 1000, chip_plays: [{ chip_name: "bboost", num_played: 100 }] } },
    userChips: [{ event: 1, name: "bboost" }],
  });
  assert.match(adopt, /Global chip adoption/);
  assert.match(adopt, />BB</);

  const stack = componentStackHtml([
    { key: "xp_minutes", label: "Appearance", value: 2.0 },
    { key: "xp_goals", label: "Goals", value: 3.0 },
    { key: "xp_conceded", label: "Conceded", value: -0.5 },
  ]);
  assert.match(stack, /<svg class="comp-bar"/);
  assert.match(stack, /<rect[^>]+fill="#ababb3"/);
  assert.match(stack, /<rect[^>]+fill="#68b6ff"/);
  assert.match(stack, /comp-dot-xp_goals/);
  assert.match(stack, /Conceded <b>-0\.50<\/b>/);
  assert.doesNotMatch(stack, /style="/);

  const bars = gwProjectionBarsSvg([{ gw: 16, fixture: "WOL (H)", difficulty: 2, xp: 7.2 }]);
  assert.match(bars, /WOL/);
  assert.match(bars, /7\.2/);

  const triad = realityCheckTriadHtml({
    pos: "F",
    actMins: 2140,
    seasonMins: 2140,
    actualGoals: 16,
    actualXg: 13.43,
    actualAssists: 1,
    actualXa: 1.27,
    g90: 0.67,
    xg90: 0.56,
    projG90: 0.51,
    a90: 0.04,
    xa90: 0.05,
    projA90: 0.08,
    defconPts90: 0.0,
    projDefconPts90: 0.01,
    bonus90: 0.93,
    projBonus90: 1.15,
    pts90: 6.4,
    projXp90: 5.85,
  });
  assert.match(triad, /\+2\.57/);
  assert.match(triad, /-0\.27/);
  assert.match(triad, /rc-card-grid/);
  assert.match(triad, /FPL Pts \/ 90/);
  assert.match(triad, /Goals \/ 90/);
  assert.match(triad, /Assists \/ 90/);
  assert.match(triad, /DefCon Pts \/ 90/);
  assert.match(triad, /Bonus \/ 90/);
  assert.doesNotMatch(triad, /Clean Sheets \/ 90/);
  assert.doesNotMatch(triad, /Saves \/ 90/);
  assert.doesNotMatch(triad, /preserveAspectRatio="none"/);
  assert.doesNotMatch(triad, /style="/);
  assert.match(triad, /Actual \/ 90/);
  assert.match(triad, /Opta Expected \/ 90/);
  assert.match(triad, /Projected \/ 90/);
  assert.doesNotMatch(triad, /Small sample/);

  const smallSample = realityCheckTriadHtml({
    pos: "M", actMins: 180, seasonMins: 180,
    actualGoals: 2, actualXg: 0.8, actualAssists: 0, actualXa: 0.2,
    g90: 1.0, xg90: 0.4, projG90: 0.3, a90: 0, xa90: 0.1, projA90: 0.2,
    cs90: 0.5, projCs90: 0.3, defconPts90: 0.5, projDefconPts90: 0.4,
    bonus90: 0.5, projBonus90: 0.4, pts90: 7.0, projXp90: 4.5,
  });
  assert.match(smallSample, /Small sample/);
  assert.match(smallSample, /Clean Sheets \/ 90/);
  assert.match(smallSample, /DefCon Pts \/ 90/);

  const zeroMins = realityCheckTriadHtml({
    pos: "F", actMins: 0, seasonMins: 900,
    actualGoals: 0, actualXg: 0, actualAssists: 0, actualXa: 0,
    pts90: 5.1, projG90: 0.4, projA90: 0.1, projDefconPts90: 0.02, projBonus90: 0.3, projXp90: 4.2,
  });
  assert.match(zeroMins, /No completed club minutes yet/);
  assert.match(zeroMins, /No actual mins/);
  assert.doesNotMatch(zeroMins, /fill="#68b6ff"/);
  assert.match(zeroMins, /fill="#ffba65"/);

  const missingMins = realityCheckTriadHtml({
    pos: "M", actMins: null, seasonMins: 0, projG90: 0.2, projA90: 0.2, projCs90: 0.2, projXp90: 4.0,
  });
  assert.match(missingMins, /<b>Sample:<\/b> —/);

  const gkp = realityCheckTriadHtml({
    pos: "G", actMins: 900, seasonMins: 900,
    actualCs: 4, actualSaves: 22, cs90: 0.4, projCs90: 0.35,
    saves90: 2.2, projSaves90: projectedSavesFromPts(0.4),
    bonus90: 0.3, projBonus90: 0.25, pts90: 4.1, projXp90: 3.9,
  });
  assert.match(gkp, /FPL Pts \/ 90/);
  assert.match(gkp, /Clean Sheets \/ 90/);
  assert.match(gkp, /Saves \/ 90/);
  assert.match(gkp, /Bonus \/ 90/);
  assert.doesNotMatch(gkp, /Goals \/ 90/);
  assert.doesNotMatch(gkp, /Assists \/ 90/);
  assert.doesNotMatch(gkp, /DefCon Pts \/ 90/);
  assert.doesNotMatch(gkp, /Opta Expected \/ 90/);

  const def = realityCheckTriadHtml({
    pos: "D", actMins: 900, seasonMins: 900,
    actualGoals: 1, actualXg: 0.8, actualAssists: 0, actualXa: 0.2,
    g90: 0.1, xg90: 0.08, projG90: 0.07, a90: 0.0, xa90: 0.02, projA90: 0.03,
    cs90: 0.3, projCs90: 0.28, defconPts90: 0.67, projDefconPts90: 0.65,
    bonus90: 0.4, projBonus90: 0.38, pts90: 3.8, projXp90: 3.6,
  });
  assert.match(def, /Clean Sheets \/ 90/);
  assert.match(def, /DefCon Pts \/ 90/);
  assert.match(def, /Goals \/ 90/);
  assert.match(def, /Assists \/ 90/);
  assert.match(def, /Bonus \/ 90/);
});

test("projectedSavesFromPts inverts E[floor(Poisson(lambda)/3)] accurately", () => {
  assert.equal(projectedSavesFromPts(0), 0);
  assert.equal(projectedSavesFromPts(null), null);
  const raya = projectedSavesFromPts(0.4);
  const kelleher = projectedSavesFromPts(0.87);
  assert.ok(raya > 2.0 && raya < 2.5, `expected ~2.2 for 0.40 save pts, got ${raya}`);
  assert.ok(kelleher > 3.5 && kelleher < 4.0, `expected ~3.7 for 0.87 save pts, got ${kelleher}`);
});

test("camera presets hide collapsed depth axes and keep Ownership vs Price oriented properly", () => {
  const players = [
    { id: 1, name: "Cheap Low", price: 4.0, perGameweek: 2, ownership_pct: 1, minutes: 90, minutes_played: 90 },
    { id: 2, name: "Expensive High", price: 12.0, perGameweek: 8, ownership_pct: 60, minutes: 90, minutes_played: 90 },
  ];
  const labelMatches = (svg) => [...svg.matchAll(/class="scatter-axis-label">([^<]+)</g)].map((m) => m[1]);

  assert.deepEqual(CAMERA_PRESETS["3d"], { yaw: 0.20, pitch: 0.24, zoom: 1, panX: 0, panY: 0 });
  const threeD = sceneSvg(projectionScene(players, "perGameweek", CAMERA_PRESETS["3d"]), "perGameweek", null, new Map(), []);
  assert.deepEqual(labelMatches(threeD), ["Price (£m)", "xP / GW", "Ownership (%)"]);

  const vp = sceneSvg(projectionScene(players, "perGameweek", CAMERA_PRESETS["value-price"]), "perGameweek", null, new Map(), []);
  assert.deepEqual(labelMatches(vp), ["Price (£m)", "xP / GW"]);

  const vo = sceneSvg(projectionScene(players, "perGameweek", CAMERA_PRESETS["value-ownership"]), "perGameweek", null, new Map(), []);
  assert.deepEqual(labelMatches(vo), ["xP / GW", "Ownership (%)"]);

  const opScene = projectionScene(players, "perGameweek", CAMERA_PRESETS["ownership-price"]);
  const op = sceneSvg(opScene, "perGameweek", null, new Map(), []);
  assert.deepEqual(labelMatches(op), ["Price (£m)", "Ownership (%)"]);
  const lowPt = opScene.points.find((p) => p.player.id === 1);
  const highPt = opScene.points.find((p) => p.player.id === 2);
  assert.ok(highPt.x > lowPt.x, "Higher price plots further right");
  assert.ok(highPt.y < lowPt.y, "Higher ownership plots higher up");
});

test("scatterMetricLabel and computeScatterValue support groups, custom mixes, and negative components", () => {
  assert.equal(scatterMetricLabel(["xpGoals", "xpAssists", "xpCs", "xpDefcon", "xpSaves", "xpBonus", "xpAppearance", "xpConceded"], "perGameweek"), "xP / GW");
  assert.equal(scatterMetricLabel(["xpGoals", "xpAssists"], "rate"), "Attacking xP / 90");
  assert.equal(scatterMetricLabel(["xpCs", "xpDefcon", "xpSaves", "xpConceded"], "perGameweek"), "Defensive xP / GW");
  assert.equal(scatterMetricLabel(["xpGoals"], "perGameweek"), "Goals xP / GW");
  assert.equal(scatterMetricLabel(["xpBonus", "xpGoals"], "rate"), "Goals + Bonus xP / 90");
  assert.equal(scatterMetricLabel(["xpGoals", "xpAssists", "xpBonus"], "perGameweek"), "Custom xP (3) / GW");

  const row = {
    xp: 20, minutes: 90,
    xpGoals: 8, xpAssists: 4, xpCs: 2, xpDefcon: 1, xpSaves: 0, xpBonus: 2, xpAppearance: 4, xpConceded: -1,
  };
  assert.deepEqual(computeScatterValue(row, "total", [], 4), { total: 20, perGameweek: 5, rate: 5 });
  assert.deepEqual(computeScatterValue(row, "attack", ["xpGoals", "xpAssists"], 4), { total: 12, perGameweek: 3, rate: 3 });
  assert.deepEqual(computeScatterValue(row, "defence", ["xpCs", "xpDefcon", "xpSaves", "xpConceded"], 4), { total: 2, perGameweek: 0.5, rate: 0.5 });
  const custom = computeScatterValue({ ...row, minutes: 45 }, "custom", ["xpGoals", "xpBonus"], 2);
  assert.deepEqual(custom, { total: 10, perGameweek: 5, rate: 10 });

  const negScene = projectionScene([
    { id: 1, name: "A", price: 5, scatterPerGameweek: -0.5, ownership_pct: 5, minutes: 90 },
    { id: 2, name: "B", price: 6, scatterPerGameweek: -1.5, ownership_pct: 10, minutes: 90 },
  ], "scatterPerGameweek");
  assert.deepEqual(negScene.ranges[1], [-1.5, 0]);
  const negSvg = sceneSvg(negScene, "scatterPerGameweek", null, new Map(), [], false, "Conceded xP / GW");
  assert.match(negSvg, /Conceded xP \/ GW/);
});

test("projectionScene and sceneSvg adapt viewBox, scale, pan offsets, and vertical axis rotation", () => {
  const players = [
    { id: 1, name: "Low", price: 4.5, perGameweek: 2, ownership_pct: 2, minutes: 90, minutes_played: 90 },
    { id: 2, name: "High", price: 11.5, perGameweek: 8, ownership_pct: 40, minutes: 0, minutes_played: 90 },
  ];
  const phone = projectionScene(players, "perGameweek", CAMERA_PRESETS["3d"], { width: 330, height: 380 });
  assert.equal(phone.width, 330);
  assert.equal(phone.height, 380);
  const phoneSvg = sceneSvg(phone, "perGameweek", null, new Map(), []);
  assert.match(phoneSvg, /viewBox="0 0 330 380"/);
  assert.match(phoneSvg, /data-point="1"[^>]+r="6"/);
  assert.match(phoneSvg, /data-point="2"[^>]+r="3"/);
  assert.match(phoneSvg, /transform="rotate\(-90 [^"]+\)" class="scatter-axis-label">xP \/ GW<\/text>/);

  const base = projectionScene(players, "perGameweek", CAMERA_PRESETS["3d"], { width: 800, height: 500 });
  const panned = projectionScene(players, "perGameweek", { ...CAMERA_PRESETS["3d"], panX: 45, panY: -25 }, { width: 800, height: 500 });
  assert.equal(Math.round(panned.points[0].x - base.points[0].x), 45);
  assert.equal(Math.round(panned.points[0].y - base.points[0].y), -25);
});

test("matchupTier applies fixed thresholds across overall, attack, and defence modes", () => {
  assert.deepEqual(matchupTier(0.40, "overall"), { label: "+0.40", cls: "fdr-easy" });
  assert.deepEqual(matchupTier(0.39, "overall"), { label: "+0.39", cls: "fdr-mid" });
  assert.deepEqual(matchupTier(-0.40, "overall"), { label: "-0.40", cls: "fdr-mid" });
  assert.deepEqual(matchupTier(-0.41, "overall"), { label: "-0.41", cls: "fdr-hard" });
  assert.deepEqual(matchupTier(null, "overall"), { label: "—", cls: "fdr-mid" });

  assert.deepEqual(matchupTier(1.70, "attack"), { label: "1.70", cls: "fdr-easy" });
  assert.deepEqual(matchupTier(1.20, "attack"), { label: "1.20", cls: "fdr-mid" });
  assert.deepEqual(matchupTier(1.19, "attack"), { label: "1.19", cls: "fdr-hard" });

  assert.deepEqual(matchupTier(1.20, "defence"), { label: "1.20", cls: "fdr-easy" });
  assert.deepEqual(matchupTier(1.70, "defence"), { label: "1.70", cls: "fdr-mid" });
  assert.deepEqual(matchupTier(1.71, "defence"), { label: "1.71", cls: "fdr-hard" });
});

test("summarizeScheduleAnomalies reports empty state and detects BGW/DGW clubs", () => {
  const normalClubs = [
    { club: "ARS", weeks: { 16: { count: 1 }, 17: { count: 1 } } },
    { club: "MCI", weeks: { 16: { count: 1 }, 17: { count: 1 } } },
  ];
  assert.deepEqual(summarizeScheduleAnomalies(normalClubs, [16, 17]), { bgws: [], dgws: [] });

  const anomalyClubs = [
    { club: "ARS", weeks: { 26: { count: 2 }, 31: { count: 0 } } },
    { club: "MCI", weeks: { 26: { count: 1 }, 31: { count: 0 } } },
    { club: "WOL", weeks: { 26: { count: 2 }, 31: { count: 1 } } },
  ];
  assert.deepEqual(summarizeScheduleAnomalies(anomalyClubs, [26, 31]), {
    bgws: [{ gw: 31, clubs: ["ARS", "MCI"] }],
    dgws: [{ gw: 26, clubs: ["ARS", "WOL"] }],
  });
});

test("long club histories label every match and separate wins from negative Net xGD", () => {
  const svg = clubXgHistoryChartSvg(Array.from({ length: 38 }, (_, i) => ({
    gw: i + 1, opponent: "BRE", label: "BRE (H)", is_home: true, result: "W",
    goals_for: 2, goals_against: 1, xg: 0.85, xga: 2.1, net_xgd: -1.25,
  })));
  assert.equal(svg.match(/>BRE \(H\)</g)?.length, 38);
  assert.match(svg, />G38</);
  assert.match(svg, /fill="#60e5b2">W 2–1</);
  assert.match(svg, /fill="#ff8078">-1.25</);
});

test("completed matches without expected goals retain their actual score", () => {
  const svg = clubXgHistoryChartSvg([{ gw: 7, label: "AVL (A)", result: "D", goals_for: 0, goals_against: 0 }]);
  assert.match(svg, />D 0–0</);
  assert.match(svg, />— \/ —</);
  assert.match(svg, /Net xGD —/);
  assert.equal(svg.match(/height="0.0"/g)?.length, 2);
});

test("clubXgHistoryChartSvg renders accessible grouped bars and handles empty input", () => {
  assert.match(clubXgHistoryChartSvg([]), /No completed fixtures/);
  const svg = clubXgHistoryChartSvg([
    { gw: 1, opponent: "BRE", label: "BRE (H)", goals_for: 2, goals_against: 1, xg: 2.1, xga: 0.8 },
    { gw: 2, opponent: "MCI", label: "MCI (A)", goals_for: 1, goals_against: 2, xg: 1.0, xga: 1.9 },
  ]);
  assert.match(svg, /<svg[^>]+role="img"/);
  assert.match(svg, /#60e5b2/);
  assert.match(svg, /#ff8078/);
  assert.match(svg, /GW1 BRE \(H\) 2-1 · xG 2\.10 vs xGA 0\.80/);
  assert.match(svg, /G1/);
  assert.match(svg, /MCI/);
});

test("summarizeClubXgScatter aggregates season, last_6, venue slices, quadrants, and small-sample flags", () => {
  const mkFix = (gw, isHome, xg, xga, gf, ga) => ({ gw, is_home: isHome, xg, xga, goals_for: gf, goals_against: ga });
  const clubs = [
    {
      club_id: 1, club: "ARS", club_full: "Arsenal",
      past_fixtures: [
        mkFix(1, true, 1.0, 1.0, 1, 1),
        mkFix(2, false, 1.0, 1.0, 1, 0),
        mkFix(3, true, 2.0, 0.6, 2, 0),
        mkFix(4, false, 2.0, 0.8, 3, 1),
        mkFix(5, true, 2.2, 0.6, 2, 0),
        mkFix(6, false, 1.8, 1.0, 1, 1),
        mkFix(7, true, 2.4, 0.5, 3, 0),
      ],
    },
    {
      club_id: 2, club: "BUR", club_full: "Burnley",
      past_fixtures: [
        mkFix(1, false, 0.8, 2.0, 0, 2),
        mkFix(2, true, 0.9, 1.8, 1, 2),
        mkFix(3, false, 0.7, 2.1, 0, 3),
        mkFix(4, true, 1.0, 1.7, 1, 1),
        mkFix(5, false, 0.6, 2.2, 0, 2),
        mkFix(6, true, 1.1, 1.9, 1, 2),
        mkFix(7, false, 0.8, 2.0, 0, 2),
      ],
    },
    {
      club_id: 3, club: "NEW", club_full: "Newcastle",
      past_fixtures: [{ gw: 1, is_home: true, xg: null, xga: null, goals_for: 0, goals_against: 0 }],
    },
  ];

  const season = summarizeClubXgScatter(clubs, { window: "season", venue: "all" });
  assert.equal(season.clubs.length, 2);
  assert.equal(season.minMatches, 7);
  assert.equal(season.maxMatches, 7);
  assert.equal(season.smallSample, false);
  const ars = season.clubs.find((c) => c.club === "ARS");
  const bur = season.clubs.find((c) => c.club === "BUR");
  assert.equal(ars.quadrant, "tr");
  assert.equal(bur.quadrant, "bl");
  assert.ok(Math.abs(ars.xg - 12.4 / 7) < 1e-6);
  assert.ok(Math.abs(ars.xga - 5.5 / 7) < 1e-6);
  assert.ok(Math.abs(ars.gf - 13 / 7) < 1e-6);
  assert.ok(Math.abs(ars.ga - 3 / 7) < 1e-6);
  assert.equal(season.counts.tr, 1);
  assert.equal(season.counts.bl, 1);

  const last6Home = summarizeClubXgScatter(clubs, { window: "last_6", venue: "home" });
  const arsHome = last6Home.clubs.find((c) => c.club === "ARS");
  assert.equal(arsHome.matches, 4);
  assert.equal(last6Home.smallSample, true);
  assert.equal(last6Home.minMatches, 3);
  assert.ok(Math.abs(arsHome.xg - (1.0 + 2.0 + 2.2 + 2.4) / 4) < 1e-6);

  const empty = summarizeClubXgScatter([{ club_id: 1, club: "ARS", past_fixtures: [] }]);
  assert.equal(empty.clubs.length, 0);
  assert.equal(empty.avgXg, null);
  assert.equal(empty.smallSample, false);
});

test("computeShiftSquareBounds locks 0.4–2.6 normally and Shift-expands 1:1 on outliers with zero floor", () => {
  const locked = computeShiftSquareBounds([
    { xg: 0.86, xga: 2.0 },
    { xg: 1.89, xga: 0.75 },
  ]);
  assert.deepEqual(locked, { xgMin: 0.4, xgMax: 2.6, xgaMin: 0.4, xgaMax: 2.6, expanded: false });

  // One-sided top-right outlier: expands only top/right while matching 1:1 span
  const oneSided = computeShiftSquareBounds([
    { xg: 0.9, xga: 1.9 },
    { xg: 3.15, xga: 0.3 },
  ]);
  assert.equal(oneSided.expanded, true);
  assert.ok(oneSided.xgaMin >= 0);
  assert.ok(oneSided.xgMax >= 3.35 - 1e-9);
  assert.ok(Math.abs((oneSided.xgMax - oneSided.xgMin) - (oneSided.xgaMax - oneSided.xgaMin)) < 1e-9);
  assert.ok(oneSided.xgMin >= 0.4, `Expected one-sided expansion to keep lower bound near 0.4+, got ${oneSided.xgMin}`);

  // Two-sided extreme outliers: preserves exact 1:1 and >= 0 floor
  const twoSided = computeShiftSquareBounds([
    { xg: 0.35, xga: 3.2 },
    { xg: 3.15, xga: 0.3 },
  ]);
  assert.equal(twoSided.expanded, true);
  assert.equal(twoSided.xgMin, 0);
  assert.equal(twoSided.xgaMin, 0);
  assert.ok(twoSided.xgMax >= 3.4 - 1e-9);
  assert.ok(twoSided.xgaMax >= 3.4 - 1e-9);
  assert.ok(Math.abs((twoSided.xgMax - twoSided.xgMin) - (twoSided.xgaMax - twoSided.xgaMin)) < 1e-9);

  // Near-zero values floor at 0.0 and shift max upward to preserve 1:1
  const nearZero = computeShiftSquareBounds([{ xg: 0.05, xga: 0.05 }, { xg: 3.0, xga: 1.5 }]);
  assert.equal(nearZero.xgMin, 0);
  assert.equal(nearZero.xgaMin, 0);
  assert.ok(Math.abs((nearZero.xgMax - nearZero.xgMin) - (nearZero.xgaMax - nearZero.xgaMin)) < 1e-9);

  // Small 0.2 deficit matches symmetrically around midpoint (0.3–2.7 rather than 0.4–2.8)
  const smallDeficit = computeShiftSquareBounds([{ xg: 0.6, xga: 1.0 }, { xg: 2.6, xga: 1.8 }]);
  assert.equal(smallDeficit.xgMin, 0.4);
  assert.equal(smallDeficit.xgMax, 2.8);
  assert.equal(smallDeficit.xgaMin, 0.3);
  assert.equal(smallDeficit.xgaMax, 2.7);
});

test("clubXgScatterChartSvg renders empty state, decluttered 1:1 SVG, diagonal toggle, selection, and zero inline styles", () => {
  const emptySvg = clubXgScatterChartSvg([{ club_id: 1, club: "ARS", past_fixtures: [] }]);
  assert.match(emptySvg, /No completed Gameweeks yet/);

  const mkClub = (id, code, name, xg, xga) => ({
    club_id: id, club: code, club_full: name,
    past_fixtures: [{ gw: 1, is_home: true, xg, xga, goals_for: 1, goals_against: 1 }],
  });
  const clubs = [
    mkClub(1, "ARS", "Arsenal", 1.8, 0.75),
    mkClub(2, "MCI", "Man City", 1.9, 1.1),
    mkClub(3, "BOU", "Bournemouth", 1.6, 1.55),
    mkClub(4, "TOT", "Spurs", 1.1, 1.25),
    mkClub(5, "BUR", "Burnley", 0.85, 2.0),
  ];
  const svg = clubXgScatterChartSvg(clubs, { window: "season", venue: "all", selectedClubId: 1, showDiagonal: true });
  assert.match(svg, /<svg[^>]+class="club-scatter-svg"/);
  assert.match(svg, /Better Defence/);
  assert.match(svg, /Better Attack/);
  assert.match(svg, /data-club-diag/);
  assert.doesNotMatch(svg, /\+1\.0|\+0\.5|-0\.5|-1\.0/);
  assert.doesNotMatch(svg, /\bstyle=/);
  assert.doesNotMatch(svg, /\bonclick=/);
  for (const c of clubs) {
    assert.match(svg, new RegExp(`data-club-id="${c.club_id}"`));
    assert.match(svg, new RegExp(`>${c.club}</text>`));
  }
  assert.match(svg, /class="club-node is-selected"[^>]*data-club-id="1"|data-club-id="1"[^>]*class="club-node is-selected"/);

  const noDiag = clubXgScatterChartSvg(clubs, { showDiagonal: false });
  assert.doesNotMatch(noDiag, /data-club-diag/);

  // Dense 20-club cluster: verify zero bounding-box overlaps across rendered badges
  const dense = Array.from({ length: 20 }, (_, i) => mkClub(
    i + 1,
    `C${String(i).padStart(2, "0")}`,
    `Club ${i}`,
    1.35 + (i % 5) * 0.04,
    1.32 + Math.floor(i / 5) * 0.04,
  ));
  const denseSvg = clubXgScatterChartSvg(dense);
  const rects = [...denseSvg.matchAll(/<g class="club-node[^"]*"[^>]*>(?:<rect class="club-sel-ring"[^>]*\/>)?<rect x="([^"]+)" y="([^"]+)" width="([^"]+)" height="([^"]+)"/g)]
    .map((m) => ({ x: Number(m[1]), y: Number(m[2]), w: Number(m[3]), h: Number(m[4]) }));
  assert.equal(rects.length, 20);
  for (let i = 0; i < rects.length; i++) {
    for (let j = i + 1; j < rects.length; j++) {
      const a = rects[i];
      const b = rects[j];
      const overlapX = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const overlapY = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      assert.ok(!(overlapX > 0 && overlapY > 0), `Badges ${i} and ${j} overlap (${overlapX.toFixed(1)}×${overlapY.toFixed(1)}px)`);
    }
  }
});

test("dashboard_site JS modules emit zero inline style attributes for strict production CSP", async () => {
  for (const name of ["app.js", "charts.js", "scatter3d.js", "table.js", "snapshot.js"]) {
    const source = await readFile(new URL(`../dashboard_site/public/${name}`, import.meta.url), "utf8");
    assert.doesNotMatch(source, /style="/, `${name} must not emit inline style="..." attributes under strict CSP`);
  }
});
