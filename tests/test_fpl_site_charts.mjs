import assert from "node:assert/strict";
import test from "node:test";
import {
  bulletBarHtml,
  chipAdoptionChartSvg,
  componentStackHtml,
  deltaComboChartSvg,
  fdrTier,
  gwProjectionBarsSvg,
  normalizeChip,
  pickStartingXI,
  trajectoryChartSvg,
  xpHeatClass,
} from "../dashboard_site/public/charts.js";
import { chartPlayers, playersAtPoint, projectionScene, sceneSvg } from "../dashboard_site/public/scatter3d.js";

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
      { name: "Me", points: [{ gw: 1, value: 500000 }, { gw: 2, value: 250000 }, { gw: 3, value: 120000 }] },
      { name: "Rival", points: [{ gw: 1, value: 600000 }, { gw: 2, value: 400000 }, { gw: 3, value: 300000 }] },
    ],
    metric: "rank",
    logScale: true,
    chips: [{ event: 2, name: "wildcard" }],
  });
  assert.match(traj, /<svg[^>]+role="img"/);
  assert.match(traj, /stroke-dasharray="5 4"/);
  assert.match(traj, />WC</);

  const delta = deltaComboChartSvg({
    weeks: [{ gw: 1, delta: 12, cumDelta: 12 }, { gw: 2, delta: -6, cumDelta: 6 }],
    chips: [{ event: 1, name: "bboost" }],
  });
  assert.match(delta, /#15803d/);
  assert.match(delta, /#dc2626/);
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
  assert.match(stack, /comp-bar/);
  assert.match(stack, /Conceded <b>-0\.50<\/b>/);

  const bars = gwProjectionBarsSvg([{ gw: 16, fixture: "WOL (H)", difficulty: 2, xp: 7.2 }]);
  assert.match(bars, /WOL/);
  assert.match(bars, /7\.2/);

  const bullet = bulletBarHtml(5, 3.8, "Goals vs xG");
  assert.match(bullet, /\+1\.20/);
});
