import assert from "node:assert/strict";
import test from "node:test";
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
} from "../dashboard_site/public/charts.js";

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

  const scatter = explorerScatterSvg({
    players: [
      { id: 1, name: "Salah", pos: "M", team: "LIV", price: 13.0, ownership_pct: 40, perGameweek: 7.5, rate: 8.1, minutes: 88 },
      { id: 2, name: "Palmer", pos: "M", team: "CHE", price: 11.0, ownership_pct: 30, perGameweek: 6.8, rate: 7.4, minutes: 85 },
    ],
    xKey: "price",
    yKey: "perGameweek",
    dreamPlayers: new Set([1]),
    watchlist: [2],
  });
  assert.match(scatter, /data-player="1"/);
  assert.match(scatter, /High value/);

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
