import assert from "node:assert/strict";
import { timingSafeEqual } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { snapshotAge } from "../dashboard_site/public/snapshot.js";

const meta = {
  default_model: "champion", unfinished_gameweeks: [17, 18, 20],
  planning_gw_ids: [17, 18], max_horizon: 10, dream_team_horizons: [[17, 18], [17, 17], [18, 18], [20, 20]],
  projection_generated_at: "2026-12-20T06:23:00Z",
  source_sha: "a".repeat(40), source_run: 20,
};
const players = Array.from({ length: 16 }, (_, index) => ({ id: index + 1, name: `Player ${index + 1}`, weeks: {} }));
const actual = {
  player_ids: players.slice(0, 15).map((p) => p.id),
  lineup_ids: players.slice(0, 11).map((p) => p.id),
  bench_ids: players.slice(11, 15).map((p) => p.id),
  captain_id: 1, vice_captain_id: 2, xi_points: 1104, squad_points: 1306, leftover: 0.1,
};
const snapshot = { meta, players, dream_team_actual: actual };
const seed = { players, meta: { ...meta, source_run: 19, projection_generated_at: "2026-12-19T06:23:00Z" } };
const source = await readFile(new URL("../dashboard_site/worker.mjs", import.meta.url), "utf8");
const bootstrap = "const files = " + JSON.stringify({ "/index.html": "<!doctype html>", "/projections.json": JSON.stringify(seed) }) + ";\n";
const { default: worker } = await import("data:text/javascript;base64," + Buffer.from(bootstrap + source).toString("base64"));
crypto.subtle.timingSafeEqual = timingSafeEqual;

function memoryBucket() {
  const data = new Map();
  let version = 0;
  return {
    async head(key) { return data.get(key) ?? null; },
    async get(key) { return data.get(key) ?? null; },
    async list({ prefix }) { return { objects: [...data.keys()].filter((key) => key.startsWith(prefix)).map((key) => ({ key })) }; },
    async delete(keys) { for (const key of Array.isArray(keys) ? keys : [keys]) data.delete(key); },
    async put(key, body, { onlyIf = {}, customMetadata = {} } = {}) {
      const previous = data.get(key);
      if ((onlyIf.etagDoesNotMatch === "*" && previous) ||
        (onlyIf.etagMatches && onlyIf.etagMatches !== previous?.etag)) return null;
      const uploaded = new Date(Date.UTC(2026, 11, 20, 6, 25, version));
      const entry = { etag: String(++version), customMetadata, uploaded, body, json: async () => JSON.parse(body) };
      data.set(key, entry);
      return entry;
    },
  };
}

test("retired preferences endpoint returns 404 for signed-out visitors", async () => {
  const bucket = memoryBucket();
  const origin = "https://dashboard.example";
  const url = origin + "/api/preferences";
  const headers = { "oai-authenticated-user-id": "fixture-owner", Origin: origin };
  assert.equal((await worker.fetch(new Request(url), { BUCKET: bucket })).status, 404);
  assert.equal((await worker.fetch(new Request(url, { headers }), { BUCKET: bucket })).status, 404);
  assert.equal((await worker.fetch(new Request(url, { method: "POST", headers, body: JSON.stringify({ playerId: 5, watched: true }) }), { BUCKET: bucket })).status, 404);
});

test("snapshot age shows an overdue refresh after twenty-four hours", () => {
  const ageAt = (now) => snapshotAge(meta.projection_generated_at, Date.parse(now));
  assert.deepEqual(ageAt("2026-12-20T06:22:59Z"), { label: "Snapshot age unavailable", overdue: false });
  assert.deepEqual(snapshotAge(null), { label: "Snapshot age unavailable", overdue: false });
  assert.deepEqual(ageAt("2026-12-20T06:23:30Z"), { label: "Snapshot age less than 1 min", overdue: false });
  assert.deepEqual(ageAt("2026-12-20T18:23:00Z"), { label: "Snapshot age 12h 0m", overdue: false });
  assert.deepEqual(ageAt("2026-12-21T06:22:59Z"), { label: "Snapshot age 23h 59m", overdue: false });
  assert.deepEqual(ageAt("2026-12-21T06:23:00Z"), { label: "Snapshot age 1d 0h", overdue: true });
  assert.deepEqual(ageAt("2026-12-21T07:23:00Z"), { label: "Snapshot age 1d 1h", overdue: true });
});

test("publishes the new timestamp and Dream Teams together", async () => {
  const env = { BUCKET: memoryBucket(), FPL_SITE_WRITE_KEY: "fixture" };
  const origin = "https://dashboard.example";
  const owner = { "oai-authenticated-user-id": "fixture-owner" };
  const service = { "X-FPL-Publish-Key": "fixture" };
  const inputs = {
    model: meta.default_model, unfinished_gameweeks: meta.unfinished_gameweeks, max_horizon: 10,
    dream_team_horizons: meta.dream_team_horizons,
    bootstrap: { elements: [] }, fixtures: [], projections_csv: "official CSV",
  };
  const visit = (path, options = {}) => worker.fetch(new Request(origin + path, options), env);
  const send = (action, body, run = "123-1", key = "fixture") => visit(`/api/automation/${action}?run=${run}`, {
    method: "POST", headers: { "X-FPL-Publish-Key": key }, body: JSON.stringify(body),
  });
  const active = (headers = {}) => visit("/projections.json", { headers });
  const result = (start, horizon, offset = 0, extra = {}) => ({
    model: meta.default_model, horizon_start: start, horizon, budget: 100, leftover: 0.5,
    player_ids: players.slice(offset, offset + 15).map((p) => p.id),
    ...extra,
  });

  assert.equal((await send("stage", { snapshot, solver: inputs, parts: 2 }, "123-1", "wrong")).status, 403);
  assert.equal((await send("stage", { snapshot, solver: inputs, parts: 2 })).status, 200);
  assert.equal((await visit("/api/automation/inputs?run=123-1", { headers: owner })).status, 403);
  assert.deepEqual(await (await visit("/api/automation/inputs?run=123-1", { headers: service })).json(), inputs);
  assert.equal((await active()).status, 200);
  assert.equal((await visit("/api/preferences", { headers: service })).status, 404);
  await send("shard", { part: 0, results: [
    result(17, 1, 0, {
      lineup_ids: players.slice(0, 11).map((p) => p.id),
      bench_ids: players.slice(11, 15).map((p) => p.id),
      captain_id: 1,
      vice_captain_id: 2,
      total_xp: 72.45,
    }),
    result(17, 2, 1),
  ] });
  assert.equal((await send("finish", {})).status, 409);
  await send("shard", { part: 1, results: [result(18, 1), result(17, 4)] });
  assert.equal((await send("finish", {})).status, 409);
  const previous = await active();
  assert.equal(previous.headers.get("Last-Modified"), null);
  assert.deepEqual(await previous.json(), seed);
  await send("shard", { part: 1, results: [result(18, 1), result(20, 1)] });
  assert.deepEqual(await (await send("finish", {})).json(), { updated: meta.projection_generated_at, dream_teams: 4 });
  const live = await active();
  const published = await live.json();
  assert.equal(live.headers.get("Cache-Control"), "private, no-store");
  assert.equal(live.headers.get("Last-Modified"), (await env.BUCKET.head("dashboard/projections.json")).uploaded.toUTCString());
  assert.equal(published.meta.projection_generated_at, meta.projection_generated_at);
  assert.equal(published.meta.source_run, meta.source_run);
  assert.deepEqual(published.dream_team_actual, actual);
  assert.deepEqual(Object.keys(published.dream_teams).sort(), ["17-17", "17-18", "18-18", "20-20"]);
  assert.equal(published.dream_teams["17-17"].player_ids[0], 1);
  assert.deepEqual(published.dream_teams["17-17"].lineup_ids, players.slice(0, 11).map((p) => p.id));
  assert.deepEqual(published.dream_teams["17-17"].bench_ids, players.slice(11, 15).map((p) => p.id));
  assert.equal(published.dream_teams["17-17"].captain_id, 1);
  assert.equal(published.dream_teams["17-17"].vice_captain_id, 2);
  assert.equal(published.dream_teams["17-17"].total_xp, 72.45);
  assert.equal(published.dream_teams["17-18"].player_ids[0], 2);
  assert.equal("lineup_ids" in published.dream_teams["17-18"], false);

  assert.equal((await send("cleanup", {})).status, 200);
  assert.equal((await visit("/api/automation/inputs?run=123-1", { headers: service })).status, 404);
  assert.deepEqual(await (await active()).json(), published);
  assert.equal((await send("projections", { snapshot: { ...snapshot, meta: { ...meta, source_run: 21 } }, solver: inputs })).status, 404);
  assert.deepEqual(await (await active()).json(), published);
});

test("signed-out homepage loads and CSP allows Inter font stylesheet and files from Google Fonts", async () => {
  const env = { BUCKET: memoryBucket() };
  const response = await worker.fetch(new Request("https://dashboard.example/"), env);
  assert.equal(response.status, 200);
  const csp = response.headers.get("Content-Security-Policy") ?? "";
  assert.match(csp, /default-src 'self'/);
  assert.match(csp, /style-src 'self' https:\/\/fonts\.googleapis\.com/);
  assert.match(csp, /font-src 'self' https:\/\/fonts\.gstatic\.com/);
});

test("publishes multi-budget Dream Teams and mirrors 100 into dream_teams", async () => {
  const env = { BUCKET: memoryBucket(), FPL_SITE_WRITE_KEY: "fixture" };
  const origin = "https://dashboard.example";
  const service = { "X-FPL-Publish-Key": "fixture" };
  const budgets = ["100", "102", "104", "106", "uncapped"];
  const multiHorizons = [[17, 18], [17, 17]];
  const multiMeta = { ...meta, source_run: 25, dream_team_horizons: multiHorizons, dream_team_budgets: budgets };
  const multiSnap = { meta: multiMeta, players, dream_team_actual: actual };
  const multiInputs = {
    model: meta.default_model, unfinished_gameweeks: meta.unfinished_gameweeks, max_horizon: 10,
    dream_team_horizons: multiHorizons, dream_team_budgets: budgets,
    bootstrap: { elements: [] }, fixtures: [], projections_csv: "official CSV",
  };
  const visit = (path, options = {}) => worker.fetch(new Request(origin + path, options), env);
  const send = (action, body, run = "200-1") => visit(`/api/automation/${action}?run=${run}`, {
    method: "POST", headers: service, body: JSON.stringify(body),
  });
  const makeResult = (start, horizon, budgetKey, offset = 0, extra = {}) => ({
    model: meta.default_model,
    horizon_start: start,
    horizon,
    budget_key: budgetKey,
    budget: budgetKey === "uncapped" ? null : Number(budgetKey),
    leftover: budgetKey === "uncapped" ? null : 0.4,
    spent: budgetKey === "uncapped" ? 111.8 : Number(budgetKey) - 0.4,
    player_ids: players.slice(offset, offset + 15).map((p) => p.id),
    ...extra,
  });

  // Reject mismatched budgets on stage.
  assert.equal((await send("stage", {
    snapshot: multiSnap,
    solver: { ...multiInputs, dream_team_budgets: ["100"] },
    parts: 2,
  })).status, 400);

  assert.equal((await send("stage", { snapshot: multiSnap, solver: multiInputs, parts: 2 })).status, 200);
  const allResults = multiHorizons.flatMap(([s, e]) =>
    budgets.map((b, i) => makeResult(s, e - s + 1, b, i % 2))
  );

  // Reject incomplete budget coverage.
  await send("shard", { part: 0, results: allResults.slice(0, 5) });
  await send("shard", { part: 1, results: allResults.slice(5, 9) });
  assert.equal((await send("finish", {})).status, 409);

  // Reject inconsistent budget value.
  await send("shard", {
    part: 1,
    results: [...allResults.slice(5, 9), { ...allResults[9], budget: 106 }],
  });
  assert.equal((await send("finish", {})).status, 409);

  // Accept complete valid multi-budget shards.
  await send("shard", { part: 1, results: allResults.slice(5) });
  assert.deepEqual(await (await send("finish", {})).json(), {
    updated: multiMeta.projection_generated_at,
    dream_teams: 10,
  });

  const published = await (await visit("/projections.json")).json();
  assert.deepEqual(Object.keys(published.dream_teams_by_budget), budgets);
  assert.deepEqual(Object.keys(published.dream_teams_by_budget["100"]).sort(), ["17-17", "17-18"]);
  assert.deepEqual(published.dream_teams, published.dream_teams_by_budget["100"]);
  assert.equal(published.dream_teams_by_budget["uncapped"]["17-18"].budget, null);
  assert.equal(published.dream_teams_by_budget["uncapped"]["17-18"].leftover, null);
  assert.equal(published.dream_teams_by_budget["uncapped"]["17-18"].spent, 111.8);
  assert.equal(published.dream_teams_by_budget["104"]["17-17"].budget, 104);
  assert.equal(published.dream_teams_by_budget["104"]["17-17"].spent, 103.6);
});
