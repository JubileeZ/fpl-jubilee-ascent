import assert from "node:assert/strict";
import test from "node:test";
import {
  formatLiveActualProgress,
  formatMultiSelectSummary,
  formatScheduledFixture,
  matchesMultiSelect,
  selectChronologicalGameweeks,
  selectChronologicalHistory,
  selectComparisonGameweeks,
  selectLiveGameweeks,
  toggleMultiSelectValue,
} from "../dashboard_site/public/explorer-helpers.js";

test("selectChronologicalHistory keeps latest N fixtures sorted ASC with DGW fixture_id tiebreak", () => {
  const rows = [
    { gameweek_id: 18, fixture_id: 180 },
    { gameweek_id: 17, fixture_id: 172 },
    { gameweek_id: 17, fixture_id: 171 },
    { gameweek_id: 16, fixture_id: 160 },
    { gameweek_id: 15, fixture_id: 150 },
    { gameweek_id: 14, fixture_id: 140 },
    { gameweek_id: 13, fixture_id: 130 },
    { gameweek_id: 12, fixture_id: 120 },
  ];
  assert.deepEqual(
    selectChronologicalHistory(rows, 6).map((r) => [r.gameweek_id, r.fixture_id]),
    [[14, 140], [15, 150], [16, 160], [17, 171], [17, 172], [18, 180]],
  );
  assert.deepEqual(
    selectChronologicalHistory(rows, null).map((r) => [r.gameweek_id, r.fixture_id]),
    [[12, 120], [13, 130], [14, 140], [15, 150], [16, 160], [17, 171], [17, 172], [18, 180]],
  );
  assert.deepEqual(selectChronologicalHistory([], 6), []);
});

test("selectChronologicalGameweeks excludes projected GWs, takes latest N, and sorts ASC", () => {
  const finished = [1, 2, 13, 14, 15, 16, 17, 18, 19];
  assert.deepEqual(selectChronologicalGameweeks(finished, [19, 20], 6), [13, 14, 15, 16, 17, 18]);
  assert.deepEqual(selectChronologicalGameweeks(finished, [19, 20], null), [1, 2, 13, 14, 15, 16, 17, 18]);
  assert.deepEqual(selectChronologicalGameweeks([18, 18, 17, "bad"], [], 6), [17, 18]);
});

test("selectComparisonGameweeks unions finished and history GWs when fullAvailable, avoids stale padding on legacy snapshots", () => {
  // finished_gameweeks lags behind fixture_history (GW17 already played)
  assert.deepEqual(
    selectComparisonGameweeks([1, 2, 12, 13, 14, 15, 16], [12, 13, 14, 15, 16, 17], [19, 20], { fullAvailable: true, limit: 6 }),
    [12, 13, 14, 15, 16, 17],
  );
  // Preserves blank GW in finished_gameweeks when fullAvailable is true
  assert.deepEqual(
    selectComparisonGameweeks([12, 13, 14, 15, 16, 17], [12, 13, 14, 16, 17], [19], { fullAvailable: true, limit: 6 }),
    [12, 13, 14, 15, 16, 17],
  );
  // Legacy recent_history-only snapshot: prefers historyWeeks so GW11 '— / —' is not padded
  assert.deepEqual(
    selectComparisonGameweeks([1, 11, 12, 13, 14, 15, 16], [12, 13, 14, 15, 16, 17], [19], { fullAvailable: false, limit: 6 }),
    [12, 13, 14, 15, 16, 17],
  );
  // Legacy fallback to finishedWeeks when historyWeeks is empty
  assert.deepEqual(
    selectComparisonGameweeks([13, 14, 15, 16, 17, 18], [], [19], { fullAvailable: false, limit: 6 }),
    [13, 14, 15, 16, 17, 18],
  );
  // Excludes live GWs when rendered in dedicated Live section
  assert.deepEqual(
    selectComparisonGameweeks([13, 14, 15, 16, 17, 18], [13, 14, 15, 16, 17, 18, 19], [20], { fullAvailable: true, limit: 6, excludeWeeks: [19] }),
    [13, 14, 15, 16, 17, 18],
  );
});

test("selectLiveGameweeks returns unfinished live GWs excluding finished and projected", () => {
  assert.deepEqual(selectLiveGameweeks([19, 18, 20], [17, 18], [20, 21]), [19]);
  assert.deepEqual(selectLiveGameweeks([19, 19], [], [20]), [19]);
  assert.deepEqual(selectLiveGameweeks([], [18], [19, 20]), []);
});

test("multi-select Empty = All semantics and non-mutating toggle", () => {
  const clubs = ["ARS", "AVL", "BHA", "BOU", "BRE", "CHE", "COV", "CRY", "EVE", "FUL",
    "HUL", "IPS", "LEE", "LIV", "MCI", "MUN", "NEW", "NFO", "SUN", "TOT"];
  const empty = new Set();
  assert.equal(matchesMultiSelect("ARS", empty, clubs), true);
  assert.equal(matchesMultiSelect("TOT", empty, clubs), true);

  const one = toggleMultiSelectValue(empty, "ARS");
  assert.equal(empty.size, 0);
  assert.equal(matchesMultiSelect("ARS", one, clubs), true);
  assert.equal(matchesMultiSelect("LIV", one, clubs), false);

  const all = new Set(clubs);
  assert.equal(matchesMultiSelect("ARS", all, clubs), true);
  assert.equal(matchesMultiSelect("TOT", all, clubs), true);

  // Exclude 1 club workflow
  const allButArs = toggleMultiSelectValue(all, "ARS");
  assert.equal(allButArs.size, 19);
  assert.equal(matchesMultiSelect("ARS", allButArs, clubs), false);
  assert.equal(matchesMultiSelect("LIV", allButArs, clubs), true);
});

test("formatMultiSelectSummary prints up to 2 codes, N unit for 3+, and All when empty or full", () => {
  const posKeys = ["G", "D", "M", "F"];
  const posLabels = { G: "GKP", D: "DEF", M: "MID", F: "FWD" };
  const posOpts = { labelMap: posLabels, allPillText: "All pos", pluralUnit: "pos", prefix: "Pos" };

  assert.deepEqual(formatMultiSelectSummary(new Set(), posKeys, posOpts), {
    active: false, tokenText: "All", pillText: "All pos", title: "",
  });
  assert.deepEqual(formatMultiSelectSummary(new Set(posKeys), posKeys, posOpts), {
    active: false, tokenText: "All", pillText: "All pos", title: "",
  });
  assert.deepEqual(formatMultiSelectSummary(new Set(["M", "D"]), posKeys, posOpts), {
    active: true, tokenText: "DEF, MID", pillText: "Pos: DEF, MID", title: "DEF, MID",
  });
  assert.deepEqual(formatMultiSelectSummary(new Set(["G", "D", "M"]), posKeys, posOpts), {
    active: true, tokenText: "3 pos", pillText: "Pos: 3 pos", title: "GKP, DEF, MID",
  });

  const clubs = ["ARS", "AVL", "LIV", "MCI"];
  const clubOpts = { allPillText: "All clubs", pluralUnit: "clubs", prefix: "Club" };
  assert.deepEqual(formatMultiSelectSummary(new Set(["LIV", "ARS"]), clubs, clubOpts), {
    active: true, tokenText: "ARS, LIV", pillText: "Club: ARS, LIV", title: "ARS, LIV",
  });
  assert.deepEqual(formatMultiSelectSummary(new Set(["ARS", "AVL", "LIV"]), clubs, clubOpts), {
    active: true, tokenText: "3 clubs", pillText: "Club: 3 clubs", title: "ARS, AVL, LIV",
  });
});

test("selectChronologicalHistory pins live GW rows outside the Last-N cutoff", () => {
  const rows = [
    { gameweek_id: 19, fixture_id: 192 },
    { gameweek_id: 19, fixture_id: 191 },
    { gameweek_id: 18, fixture_id: 180 },
    { gameweek_id: 17, fixture_id: 170 },
    { gameweek_id: 16, fixture_id: 160 },
    { gameweek_id: 15, fixture_id: 150 },
    { gameweek_id: 14, fixture_id: 140 },
    { gameweek_id: 13, fixture_id: 130 },
    { gameweek_id: 12, fixture_id: 120 },
  ];
  assert.deepEqual(
    selectChronologicalHistory(rows, 6, { pinnedWeeks: [19] }).map((r) => [r.gameweek_id, r.fixture_id]),
    [[13, 130], [14, 140], [15, 150], [16, 160], [17, 170], [18, 180], [19, 191], [19, 192]],
  );
  assert.deepEqual(
    selectChronologicalHistory(rows, null, { pinnedWeeks: [19] }).map((r) => [r.gameweek_id, r.fixture_id]),
    [[12, 120], [13, 130], [14, 140], [15, 150], [16, 160], [17, 170], [18, 180], [19, 191], [19, 192]],
  );
});

test("formatScheduledFixture labels SGW, DGW, BGW, and missing cells explicitly", () => {
  assert.deepEqual(formatScheduledFixture({ fixture_count: 1, fixture_label: "TOT (H) 2.75 [x]" }), { text: "TOT (H) 2.75", isBgw: false });
  assert.deepEqual(formatScheduledFixture({ fixture_count: 2, fixture_label: "ARS (H) 3.75, CHE (A) 4.25" }), { text: "ARS (H) 3.75, CHE (A) 4.25", isBgw: false });
  assert.deepEqual(formatScheduledFixture({ fixture_count: 0, fixture_label: "" }), { text: "BGW", isBgw: true });
  assert.deepEqual(formatScheduledFixture({ fixture_label: "" }), { text: "BGW", isBgw: true });
  assert.deepEqual(formatScheduledFixture(null), { text: "—", isBgw: false });
});

test("formatLiveActualProgress displays partial live DGW counts only", () => {
  assert.equal(formatLiveActualProgress(1, 1), "");
  assert.equal(formatLiveActualProgress(0, 2), "");
  assert.equal(formatLiveActualProgress(1, 2), "(1/2)");
  assert.equal(formatLiveActualProgress(2, 2), "");
  assert.equal(formatLiveActualProgress(1, 3), "(1/3)");
  assert.equal(formatLiveActualProgress(1, null), "");
});
