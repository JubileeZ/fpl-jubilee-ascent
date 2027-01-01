export function selectChronologicalHistory(rows, limit = 6, { pinnedWeeks = [] } = {}) {
  const list = Array.isArray(rows) ? [...rows] : [];
  if (!list.length) return [];
  const compareAsc = (a, b) => {
    const ga = Number.isFinite(Number(a?.gameweek_id)) ? Number(a.gameweek_id) : 0;
    const gb = Number.isFinite(Number(b?.gameweek_id)) ? Number(b.gameweek_id) : 0;
    const fa = Number.isFinite(Number(a?.fixture_id)) ? Number(a.fixture_id) : 0;
    const fb = Number.isFinite(Number(b?.fixture_id)) ? Number(b.fixture_id) : 0;
    return (ga - gb) || (fa - fb);
  };
  const pinnedSet = new Set((pinnedWeeks ?? []).filter(Number.isInteger));
  if (!pinnedSet.size) {
    const sortedAsc = list.sort(compareAsc);
    if (limit == null || sortedAsc.length <= limit) return sortedAsc;
    return sortedAsc.slice(sortedAsc.length - limit);
  }
  const prior = list.filter((row) => !pinnedSet.has(Number(row?.gameweek_id))).sort(compareAsc);
  const pinned = list.filter((row) => pinnedSet.has(Number(row?.gameweek_id))).sort(compareAsc);
  const slicedPrior = limit == null || prior.length <= limit ? prior : prior.slice(prior.length - limit);
  return [...slicedPrior, ...pinned].sort(compareAsc);
}

export function formatScheduledFixture(cell) {
  if (!cell) return { text: "—", isBgw: false };
  if (cell.fixture_count === 0 || (cell.fixture_count == null && cell.fixture_label === "")) {
    return { text: "BGW", isBgw: true };
  }
  return { text: String(cell.fixture_label || "—").split(" [")[0], isBgw: false };
}

export function formatLiveActualProgress(finishedCount, scheduledCount) {
  if (
    Number.isInteger(scheduledCount)
    && scheduledCount > 1
    && Number.isInteger(finishedCount)
    && finishedCount > 0
    && finishedCount < scheduledCount
  ) {
    return `(${finishedCount}/${scheduledCount})`;
  }
  return "";
}

export function selectChronologicalGameweeks(finishedWeeks, selectedProjected, limit = 6) {
  const excluded = new Set(selectedProjected ?? []);
  const sortedAsc = [...new Set(finishedWeeks ?? [])]
    .filter((gw) => Number.isInteger(gw) && !excluded.has(gw))
    .sort((a, b) => a - b);
  if (limit == null || sortedAsc.length <= limit) return sortedAsc;
  return sortedAsc.slice(sortedAsc.length - limit);
}

export function selectLiveGameweeks(liveWeeks, finishedWeeks, selectedProjected) {
  const excluded = new Set([...(finishedWeeks ?? []), ...(selectedProjected ?? [])]);
  return [...new Set(liveWeeks ?? [])]
    .filter((gw) => Number.isInteger(gw) && !excluded.has(gw))
    .sort((a, b) => a - b);
}

export function selectComparisonGameweeks(
  finishedWeeks,
  historyWeeks,
  selectedProjected,
  { fullAvailable = true, limit = 6, excludeWeeks = [] } = {},
) {
  const history = Array.isArray(historyWeeks) ? historyWeeks : [];
  const finished = Array.isArray(finishedWeeks) ? finishedWeeks : [];
  const source = fullAvailable
    ? [...finished, ...history]
    : (history.length ? history : finished);
  return selectChronologicalGameweeks(source, [...(selectedProjected ?? []), ...excludeWeeks], limit);
}

export function matchesMultiSelect(value, selectedSet, allItems) {
  if (!selectedSet || selectedSet.size === 0 || selectedSet.size >= allItems.length) return true;
  return selectedSet.has(value);
}

export function toggleMultiSelectValue(selectedSet, value) {
  const next = new Set(selectedSet);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
}

export function formatMultiSelectSummary(selectedSet, allItems, { labelMap = null, allPillText = "All", pluralUnit = "items", prefix = "" } = {}) {
  const ordered = (allItems ?? []).filter((item) => selectedSet?.has(item));
  if (ordered.length === 0 || ordered.length >= (allItems?.length ?? 0)) {
    return { active: false, tokenText: "All", pillText: allPillText, title: "" };
  }
  const labels = ordered.map((item) => (labelMap && labelMap[item]) ? labelMap[item] : String(item));
  const fullList = labels.join(", ");
  const tokenText = labels.length <= 2 ? fullList : `${labels.length} ${pluralUnit}`;
  return {
    active: true,
    tokenText,
    pillText: prefix ? `${prefix}: ${tokenText}` : tokenText,
    title: fullList,
  };
}
