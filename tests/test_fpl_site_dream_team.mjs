import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_DREAM_BUDGET,
  availableDreamBudgets,
  budgetCapNumber,
  budgetLabel,
  hasStartPriceActual,
  playerDisplayPrice,
  resolveActualDreamTeam,
  resolveProjectedDreamTeam,
  summarizeDreamBudget,
} from "../dashboard_site/public/dream-team.js";

test("budget labels and caps map canonical keys cleanly", () => {
  assert.equal(DEFAULT_DREAM_BUDGET, "100");
  assert.equal(budgetLabel("100"), "£100m");
  assert.equal(budgetLabel("104"), "£104m");
  assert.equal(budgetLabel("uncapped"), "Uncapped");
  assert.equal(budgetCapNumber("100"), 100);
  assert.equal(budgetCapNumber("106"), 106);
  assert.equal(budgetCapNumber("uncapped"), null);
});

test("availableDreamBudgets reads meta, variants, or falls back to 100", () => {
  assert.deepEqual(availableDreamBudgets({ meta: { dream_team_budgets: ["100", "102", "uncapped"] } }), ["100", "102", "uncapped"]);
  assert.deepEqual(availableDreamBudgets({ dream_teams_by_budget: { 100: {}, 104: {} } }), ["100", "104"]);
  assert.deepEqual(availableDreamBudgets({ dream_team_actual_variants: { current: { 100: {}, 102: {} } } }), ["100", "102"]);
  assert.deepEqual(availableDreamBudgets({}), ["100"]);
});

test("resolveActualDreamTeam handles start lock, current tiers, and legacy snapshots", () => {
  const startTeam = { player_ids: [1], spent: 99.5, leftover: 0.5, current_value: 107.0, price_basis: "start", budget: 100 };
  const cur100 = { player_ids: [2], spent: 100.0, leftover: 0.0, current_value: 100.0, price_basis: "current", budget: 100 };
  const cur104 = { player_ids: [3], spent: 103.8, leftover: 0.2, current_value: 103.8, price_basis: "current", budget: 104 };
  const data = { dream_team_actual: startTeam, dream_team_actual_variants: { start: startTeam, current: { 100: cur100, 104: cur104 } } };

  assert.equal(hasStartPriceActual(data), true);
  assert.deepEqual(resolveActualDreamTeam(data, "start", "104"), {
    result: startTeam,
    effectivePriceBasis: "start",
    effectiveBudget: "100",
  });
  assert.deepEqual(resolveActualDreamTeam(data, "current", "104"), {
    result: cur104,
    effectivePriceBasis: "current",
    effectiveBudget: "104",
  });
  assert.deepEqual(resolveActualDreamTeam(data, "current", "106"), {
    result: cur100,
    effectivePriceBasis: "current",
    effectiveBudget: "100",
  });

  const legacy = { dream_team_actual: { player_ids: [9], leftover: 0.3 } };
  assert.equal(hasStartPriceActual(legacy), false);
  assert.deepEqual(resolveActualDreamTeam(legacy, "start", "104"), {
    result: legacy.dream_team_actual,
    effectivePriceBasis: "current",
    effectiveBudget: "100",
  });
});

test("resolveProjectedDreamTeam reads multi-tier map and falls back safely", () => {
  const t100 = { player_ids: [1] };
  const t104 = { player_ids: [2] };
  const data = { dream_teams: { "19-28": t100 }, dream_teams_by_budget: { 100: { "19-28": t100 }, 104: { "19-28": t104 } } };
  assert.equal(resolveProjectedDreamTeam(data, 19, 28, "104"), t104);
  assert.equal(resolveProjectedDreamTeam(data, 19, 28, "100"), t100);
  assert.equal(resolveProjectedDreamTeam(data, 19, 28, "106"), null);
  assert.equal(resolveProjectedDreamTeam({ dream_teams: { "19-28": t100 } }, 19, 28, "100"), t100);
  assert.equal(resolveProjectedDreamTeam({ dream_teams: { "19-28": t100 } }, 19, 28, "104"), null);
});

test("playerDisplayPrice and summarizeDreamBudget format all three modes", () => {
  const squad = [{ price: 6.5, start_price: 5.5 }, { price: 5.0, start_price: 5.0 }];
  assert.equal(playerDisplayPrice(squad[0], "start"), 5.5);
  assert.equal(playerDisplayPrice(squad[0], "current"), 6.5);
  assert.equal(playerDisplayPrice({ price: 6.0, start_price: null }, "start"), 6.0);

  const startSummary = summarizeDreamBudget({ spent: 99.5, leftover: 0.5, current_value: 107.0 }, squad, { priceBasis: "start", budgetKey: "100" });
  assert.equal(startSummary.tileLabel, "Launch Cost");
  assert.equal(startSummary.cap, 100);
  assert.equal(startSummary.spent, 99.5);
  assert.equal(startSummary.subText, "£0.5m ITB · Now £107.0m");
  assert.equal(startSummary.showBar, true);
  assert.equal(startSummary.statusSuffix, "£0.5m remaining");

  const capSummary = summarizeDreamBudget({ spent: 103.8, leftover: 0.2 }, squad, { priceBasis: "current", budgetKey: "104" });
  assert.equal(capSummary.tileLabel, "Budget Spent");
  assert.equal(capSummary.cap, 104);
  assert.equal(capSummary.spent, 103.8);
  assert.equal(capSummary.subText, "£0.2m ITB");
  assert.equal(capSummary.showBar, true);

  const uncapSummary = summarizeDreamBudget({ spent: 111.8, leftover: null }, squad, { priceBasis: "current", budgetKey: "uncapped" });
  assert.equal(uncapSummary.tileLabel, "Squad Cost");
  assert.equal(uncapSummary.cap, null);
  assert.equal(uncapSummary.spent, 111.8);
  assert.equal(uncapSummary.subText, "No budget cap");
  assert.equal(uncapSummary.showBar, false);
  assert.equal(uncapSummary.statusSuffix, "£111.8m spent");
});
