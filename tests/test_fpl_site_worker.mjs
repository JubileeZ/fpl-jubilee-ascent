import assert from "node:assert/strict";
import { timingSafeEqual } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";

const meta = {
  default_model: "champion", unfinished_gameweeks: [17, 18, 20],
  planning_gw_ids: [17, 18], max_horizon: 10, dream_team_horizons: [[17, 18], [17, 17], [18, 18], [20, 20]],
  projection_generated_at: "2026-12-20T06:23:00Z",
  source_sha: "a".repeat(40), source_run: 20,
};
const players = Array.from({ length: 16 }, (_, index) => ({ id: index + 1, name: `Player ${index + 1}`, weeks: {} }));
const snapshot = { meta, players };
const seed = { ...snapshot, meta: { ...meta, source_run: 19, projection_generated_at: "2026-12-19T06:23:00Z" } };
const source = await readFile(new URL("../dashboard_site/worker.mjs", import.meta.url), "utf8");
const bootstrap = "const files = " + JSON.stringify({ "/projections.json": JSON.stringify(seed) }) + ";\n";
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
      const entry = { etag: String(++version), customMetadata, body, json: async () => JSON.parse(body) };
      data.set(key, entry);
      return entry;
    },
  };
}

test("publishes matching Dream Teams only when every valid horizon is complete", async () => {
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
  const active = async () => (await visit("/projections.json", { headers: owner })).json();
  const result = (start, horizon, offset = 0, extra = {}) => ({
    model: meta.default_model, horizon_start: start, horizon, budget: 100, leftover: 0.5,
    player_ids: players.slice(offset, offset + 15).map((p) => p.id),
    ...extra,
  });

  assert.equal((await send("stage", { snapshot, solver: inputs, parts: 2 }, "123-1", "wrong")).status, 403);
  assert.equal((await send("stage", { snapshot, solver: inputs, parts: 2 })).status, 200);
  assert.equal((await visit("/api/automation/inputs?run=123-1", { headers: owner })).status, 403);
  assert.deepEqual(await (await visit("/api/automation/inputs?run=123-1", { headers: service })).json(), inputs);
  assert.equal((await visit("/projections.json")).status, 401);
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
  assert.deepEqual(await active(), seed);
  await send("shard", { part: 1, results: [result(18, 1), result(20, 1)] });
  assert.deepEqual(await (await send("finish", {})).json(), { updated: meta.projection_generated_at, dream_teams: 4 });
  const published = await active();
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
  assert.deepEqual(await active(), published);
  const oldClient = await send("projections", { snapshot: { ...snapshot, meta: { ...meta, source_run: 21 } }, solver: inputs });
  assert.deepEqual(await oldClient.json(), { retained: meta.projection_generated_at });
  assert.deepEqual(await active(), published);
});
