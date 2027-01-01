export const DEFAULT_DREAM_BUDGET = "100";

export function budgetLabel(key) {
  return key === "uncapped" ? "Uncapped" : `£${key}m`;
}

export function budgetCapNumber(key) {
  if (key === "uncapped") return null;
  const n = Number(key);
  return Number.isFinite(n) ? n : null;
}

export function availableDreamBudgets(data) {
  if (Array.isArray(data?.meta?.dream_team_budgets) && data.meta.dream_team_budgets.length) {
    return data.meta.dream_team_budgets.map(String);
  }
  const projectedKeys = Object.keys(data?.dream_teams_by_budget ?? {});
  if (projectedKeys.length) return projectedKeys;
  const actualKeys = Object.keys(data?.dream_team_actual_variants?.current ?? {});
  if (actualKeys.length) return actualKeys;
  return [DEFAULT_DREAM_BUDGET];
}

export function hasStartPriceActual(data) {
  return Boolean(data?.dream_team_actual_variants?.start);
}

export function resolveActualDreamTeam(data, priceBasis, budgetKey = DEFAULT_DREAM_BUDGET) {
  const variants = data?.dream_team_actual_variants;
  if (variants) {
    if (priceBasis === "start" && variants.start) {
      return {
        result: variants.start,
        effectivePriceBasis: "start",
        effectiveBudget: DEFAULT_DREAM_BUDGET,
      };
    }
    const currentMap = variants.current ?? {};
    if (Object.hasOwn(currentMap, budgetKey) && currentMap[budgetKey]) {
      return {
        result: currentMap[budgetKey],
        effectivePriceBasis: "current",
        effectiveBudget: budgetKey,
      };
    }
    if (currentMap[DEFAULT_DREAM_BUDGET]) {
      return {
        result: currentMap[DEFAULT_DREAM_BUDGET],
        effectivePriceBasis: "current",
        effectiveBudget: DEFAULT_DREAM_BUDGET,
      };
    }
    const fallback = data?.dream_team_actual ?? null;
    return {
      result: fallback,
      effectivePriceBasis: fallback?.price_basis === "start" ? "start" : "current",
      effectiveBudget: DEFAULT_DREAM_BUDGET,
    };
  }
  const fallback = data?.dream_team_actual ?? null;
  return {
    result: fallback,
    effectivePriceBasis: fallback?.price_basis === "start" ? "start" : "current",
    effectiveBudget: DEFAULT_DREAM_BUDGET,
  };
}

export function resolveProjectedDreamTeam(data, firstWeek, lastWeek, budgetKey = DEFAULT_DREAM_BUDGET) {
  const periodKey = `${firstWeek}-${lastWeek}`;
  const byBudget = data?.dream_teams_by_budget;
  if (byBudget && Object.hasOwn(byBudget, budgetKey)) {
    return byBudget[budgetKey]?.[periodKey] ?? null;
  }
  return budgetKey === DEFAULT_DREAM_BUDGET ? (data?.dream_teams?.[periodKey] ?? null) : null;
}

export function playerDisplayPrice(player, priceBasis) {
  if (priceBasis === "start" && Number.isFinite(player?.start_price)) return player.start_price;
  return player?.price ?? null;
}

export function summarizeDreamBudget(result, squad, { priceBasis = "current", budgetKey = DEFAULT_DREAM_BUDGET } = {}) {
  const currentValue = Number.isFinite(result?.current_value)
    ? result.current_value
    : squad.reduce((sum, p) => sum + (Number(p?.price) || 0), 0);
  if (priceBasis === "start") {
    const cap = 100;
    const spent = Number.isFinite(result?.spent)
      ? result.spent
      : squad.reduce((sum, p) => sum + (Number(playerDisplayPrice(p, "start")) || 0), 0);
    const leftover = Number.isFinite(result?.leftover) ? result.leftover : Math.max(0, cap - spent);
    return {
      tileLabel: "Launch Cost",
      spent,
      cap,
      currentValue,
      subText: `£${leftover.toFixed(1)}m ITB · Now £${currentValue.toFixed(1)}m`,
      spentPct: Math.min(100, (spent / cap) * 100),
      showBar: true,
      statusSuffix: `£${leftover.toFixed(1)}m remaining`,
    };
  }
  const cap = budgetCapNumber(budgetKey);
  const spent = Number.isFinite(result?.spent)
    ? result.spent
    : squad.reduce((sum, p) => sum + (Number(p?.price) || 0), 0);
  if (cap === null) {
    return {
      tileLabel: "Squad Cost",
      spent,
      cap: null,
      currentValue,
      subText: "No budget cap",
      spentPct: null,
      showBar: false,
      statusSuffix: `£${spent.toFixed(1)}m spent`,
    };
  }
  const leftover = Number.isFinite(result?.leftover) ? result.leftover : Math.max(0, cap - spent);
  return {
    tileLabel: "Budget Spent",
    spent,
    cap,
    currentValue,
    subText: `£${leftover.toFixed(1)}m ITB`,
    spentPct: Math.min(100, (spent / cap) * 100),
    showBar: true,
    statusSuffix: `£${leftover.toFixed(1)}m remaining`,
  };
}
