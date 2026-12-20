import assert from "node:assert/strict";
import { timingSafeEqual } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";

const meta = {
  default_model: "champion", unfinished_gameweeks: [17, 18],
  planning_gw_ids: [17, 18], projection_generated_at: "2026-12-20T06:23:00Z",
  source_sha: "a".repeat(40), source_run: 20,
};
const snapshot = { meta, players: [{ id: 1, name: "Player", weeks: {} }] };
const source = await readFile(new URL("../dashboard_site/worker.mjs", import.meta.url), "utf8");
const bootstrap = "const files = " + JSON.stringify({ "/projections.json": JSON.stringify(snapshot) }) + ";\n";
const { default: worker } = await import("data:text/javascript;base64," + Buffer.from(bootstrap + source).toString("base64"));
crypto.subtle.timingSafeEqual = timingSafeEqual;

function memoryBucket() {
  const data = new Map();
  let version = 0;
  return {
    async head(key) { return data.get(key) ?? null; },
    async get(key) { return data.get(key) ?? null; },
    async delete(key) { data.delete(key); },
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

test("private snapshot publication and exact-horizon Dream Team round trip", async (t) => {
  const env = { BUCKET: memoryBucket(), FPL_SITE_WRITE_KEY: "fixture", FPL_ACTIONS_TOKEN: "fixture" };
  const origin = "https://dashboard.example";
  const owner = { "oai-authenticated-user-id": "fixture-owner" };
  const automation = "/api/automation";
  const inputs = { model: meta.default_model, unfinished_gameweeks: [17, 18], bootstrap: { elements: [] }, fixtures: [], projections_csv: "official CSV" };
  const visit = (path, options = {}) => worker.fetch(new Request(origin + path, options), env);
  const publish = (path, body, key = "fixture") => visit(automation + path, {
    method: "POST", headers: { "X-FPL-Publish-Key": key }, body: JSON.stringify(body),
  });
  let dispatch;
  const github = t.mock.method(globalThis, "fetch", async (_url, options) => {
    dispatch = JSON.parse(options.body).inputs;
    return new Response(null, { status: 204 });
  });

  assert.equal((await publish("/projections", { snapshot, solver: inputs }, "wrong")).status, 403);
  assert.equal((await publish("/projections", { snapshot, solver: inputs })).status, 200);
  assert.deepEqual(await (await visit("/projections.json", { headers: owner })).json(), snapshot);
  const path = "/api/dream-team?" + new URLSearchParams({ start: 17, end: 18, snapshot: meta.projection_generated_at });
  assert.equal((await visit(path)).status, 401);
  const solve = () => visit(path, { method: "POST", headers: { ...owner, Origin: origin } });
  assert.equal((await solve()).status, 202);
  assert.equal((await solve()).status, 200);
  assert.equal(github.mock.callCount(), 1);
  assert.equal(dispatch.source_sha, meta.source_sha);
  const query = new URLSearchParams({ key: dispatch.job_key, attempt: dispatch.attempt });
  const inputPath = automation + "/dream-inputs?" + query;
  assert.equal((await visit(inputPath, { headers: owner })).status, 403);
  const receipt = await visit(inputPath, { headers: { "X-FPL-Publish-Key": "fixture" } });
  assert.deepEqual(await receipt.json(), inputs);

  const result = { model: meta.default_model, horizon_start: 17, horizon: 2, player_ids: Array.from({ length: 15 }, (_, i) => i + 1) };
  const callback = { key: dispatch.job_key, attempt: dispatch.attempt, result };
  assert.equal((await publish("/dream-team", { ...callback, result: { ...result, horizon: 5 } })).status, 400);
  assert.equal((await publish("/dream-team", callback)).status, 200);
  assert.deepEqual((await (await visit(path, { headers: owner })).json()).result, result);

  const next = { ...snapshot, meta: { ...meta, projection_generated_at: "2026-12-21T06:23:00Z", source_run: 19 } };
  assert.equal((await publish("/projections", { snapshot: next, solver: inputs })).status, 409);
  next.meta.source_run = 21;
  assert.equal((await publish("/projections", { snapshot: next, solver: inputs })).status, 200);
  assert.equal((await visit(path, { headers: owner })).status, 409);
});
