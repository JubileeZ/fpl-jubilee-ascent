const mime = {
  html: "text/html; charset=utf-8",
  css: "text/css; charset=utf-8",
  js: "text/javascript; charset=utf-8",
  json: "application/json; charset=utf-8",
  md: "text/plain; charset=utf-8",
};
const snapshotKey = "dashboard/projections.json";
const watchLimit = 15;
const json = (value, status = 200) => Response.json(value, { status, headers: { "Cache-Control": "private, no-store" } });
const validId = (id) => Number.isSafeInteger(id) && id > 0;
const gitSha = (sha) => typeof sha === "string" && /^[a-f0-9]{40}$/.test(sha);

function canPublish(request, env) {
  const expected = env.FPL_SITE_WRITE_KEY;
  const supplied = request.headers.get("X-FPL-Publish-Key");
  if (!expected || !supplied) return false;
  const encoder = new TextEncoder();
  const left = encoder.encode(expected);
  const right = encoder.encode(supplied);
  return left.length === right.length && crypto.subtle.timingSafeEqual(left, right);
}

async function snapshotMeta(bucket) {
  const current = await bucket.head(snapshotKey);
  if (current?.customMetadata?.meta) return JSON.parse(current.customMetadata.meta);
  const file = current ? await bucket.get(snapshotKey) : null;
  return file ? (await file.json()).meta : JSON.parse(files["/projections.json"]).meta;
}

async function preferences(request, bucket, key) {
  if (request.method === "GET") {
    const record = await bucket.get(key);
    const { watchlist = [] } = record ? await record.json() : {};
    return json({ watchlist });
  }
  const change = await request.json().catch(() => null);
  if (!change || !validId(change.playerId) || typeof change.watched !== "boolean") {
    return json({ error: "Invalid preference update." }, 400);
  }
  for (let attempt = 0; attempt < 5; attempt++) {
    const record = await bucket.get(key);
    const { watchlist = [] } = record ? await record.json() : {};
    const state = { watchlist };
    if (!change.watched) {
      state.watchlist = state.watchlist.filter((id) => id !== change.playerId);
    } else if (!state.watchlist.includes(change.playerId)) {
      if (state.watchlist.length >= watchLimit) return json({ error: "Your Watchlist is full." }, 409);
      state.watchlist.push(change.playerId);
    }
    const result = await bucket.put(key, JSON.stringify(state), {
      onlyIf: record ? { etagMatches: record.etag } : { etagDoesNotMatch: "*" },
    });
    if (result) return json(state);
  }
  return json({ error: "Another device updated your dashboard. Try again." }, 409);
}

function snapshotValid(snapshot) {
  const meta = snapshot?.meta;
  return meta && Number.isFinite(Date.parse(meta.projection_generated_at)) &&
    typeof meta.default_model === "string" && Array.isArray(meta.unfinished_gameweeks) &&
    Array.isArray(meta.planning_gw_ids) && Array.isArray(snapshot.players) &&
    snapshot.players.length > 0 && snapshot.players.every((p) => validId(p?.id) && typeof p.name === "string" && p.weeks);
}

async function readPayload(request) {
  const maximum = 24_000_000;
  if (Number(request.headers.get("Content-Length")) > maximum) return null;
  const body = await request.text();
  if (body.length > maximum) return null;
  try { return JSON.parse(body); } catch { return null; }
}

function completeDreamTeams(snapshot, results) {
  const { dream_team_horizons, default_model } = snapshot.meta;
  const players = new Set(snapshot.players.map((player) => player.id));
  const expected = new Set(dream_team_horizons.map(([start, end]) => `${start}-${end}`));
  return results.length === expected.size && results.every((result) => {
    const { horizon_start: start, horizon, model, player_ids: ids, budget } = result ?? {};
    return expected.delete(`${start}-${start + horizon - 1}`) && model === default_model &&
      budget === 100 && Array.isArray(ids) && ids.length === 15 && new Set(ids).size === 15 &&
      ids.every((id) => players.has(id));
  });
}

async function updateSnapshot(bucket, snapshot, kind) {
  const current = await bucket.head(snapshotKey);
  const previous = await snapshotMeta(bucket);
  const latestRun = previous.last_source_run ?? previous.source_run ?? 0;
  // Keep the old main workflow compatible during rollout without replacing a complete batch.
  if (kind === "legacy" && previous.has_dream_teams) {
    return json({ retained: previous.projection_generated_at });
  }
  const meta = snapshot.meta;
  if (Date.parse(meta.projection_generated_at) < Date.parse(previous.projection_generated_at) ||
    meta.source_run < latestRun) {
    return json({ error: "This snapshot is older than the one on the Site." }, 409);
  }
  const saved = await bucket.put(snapshotKey, JSON.stringify(snapshot), {
    onlyIf: current ? { etagMatches: current.etag } : { etagDoesNotMatch: "*" },
    customMetadata: { meta: JSON.stringify({
      last_source_run: meta.source_run,
      has_dream_teams: kind === "batch",
      projection_generated_at: meta.projection_generated_at,
    }) },
  });
  if (saved && previous.dream_key) await bucket.delete(previous.dream_key).catch(() => {});
  return saved ? json({ updated: meta.projection_generated_at, dream_teams: Object.keys(snapshot.dream_teams ?? {}).length })
    : json({ error: "A refresh just completed. Try again." }, 409);
}

async function automation(request, url, bucket) {
  const action = url.pathname.split("/").at(-1);
  if (action === "projections" && request.method === "POST") {
    const payload = await readPayload(request);
    const snapshot = payload?.snapshot;
    if (!snapshotValid(snapshot) || !gitSha(snapshot.meta.source_sha) || !validId(snapshot.meta.source_run)) {
      return json({ error: "Invalid projection snapshot." }, 400);
    }
    delete snapshot.dream_teams;
    return updateSnapshot(bucket, snapshot, "legacy");
  }

  const run = url.searchParams.get("run") ?? "";
  if (!/^\d+-\d+$/.test(run)) return json({ error: "Invalid refresh run." }, 400);
  const prefix = `precompute/${run}/`;
  if (action === "inputs" && request.method === "GET") {
    const inputs = await bucket.get(prefix + "inputs");
    return inputs ? new Response(inputs.body, { headers: { "Content-Type": mime.json, "Cache-Control": "private, no-store" } })
      : json({ error: "Refresh inputs not found." }, 404);
  }
  if (request.method !== "POST") return json({ error: "Unknown publishing action." }, 404);
  const data = await readPayload(request);
  if (action === "stage") {
    const { snapshot, solver, parts } = data ?? {};
    if (!snapshotValid(snapshot) || !gitSha(snapshot.meta.source_sha) || !validId(snapshot.meta.source_run) ||
      !Array.isArray(snapshot.meta.dream_team_horizons) || snapshot.meta.dream_team_horizons.length > 11 ||
      !validId(parts) || parts > 4 || solver?.model !== snapshot.meta.default_model ||
      typeof solver.projections_csv !== "string" || !Array.isArray(solver.bootstrap?.elements) ||
      !Array.isArray(solver.fixtures) || solver.max_horizon !== snapshot.meta.max_horizon ||
      JSON.stringify(solver.dream_team_horizons) !== JSON.stringify(snapshot.meta.dream_team_horizons) ||
      JSON.stringify(solver.unfinished_gameweeks) !== JSON.stringify(snapshot.meta.unfinished_gameweeks)) {
      return json({ error: "Invalid refresh inputs." }, 400);
    }
    await bucket.put(prefix + "inputs", JSON.stringify(solver));
    await bucket.put(prefix + "snapshot", JSON.stringify({ snapshot, parts }));
    return json({ staged: true });
  }
  if (action === "cleanup") {
    const staged = await bucket.list({ prefix });
    if (staged.objects.length) await bucket.delete(staged.objects.map((object) => object.key));
    return json({ cleared: staged.objects.length });
  }
  const staged = await bucket.get(prefix + "snapshot");
  if (!staged) return json({ error: "Refresh snapshot not found." }, 404);
  const { snapshot, parts } = await staged.json();
  if (action === "shard") {
    if (!Number.isInteger(data?.part) || data.part < 0 || data.part >= parts || !Array.isArray(data.results)) {
      return json({ error: "Invalid Dream Team shard." }, 400);
    }
    await bucket.put(prefix + `shard-${data.part}`, JSON.stringify(data.results));
    return json({ received: data.results.length });
  }
  if (action === "finish") {
    const shards = await Promise.all(Array.from({ length: parts }, (_, part) => bucket.get(prefix + `shard-${part}`)));
    if (shards.some((shard) => !shard)) return json({ error: "Dream Team shards are incomplete." }, 409);
    const results = (await Promise.all(shards.map((shard) => shard.json()))).flat();
    if (!completeDreamTeams(snapshot, results)) return json({ error: "Dream Team coverage is incomplete or invalid." }, 409);
    snapshot.dream_teams = Object.fromEntries(results.map((entry) => {
      const { horizon_start: start, horizon, player_ids, leftover, lineup_ids, bench_ids, captain_id, vice_captain_id, total_xp } = entry;
      const saved = { player_ids, leftover };
      if (Array.isArray(lineup_ids) && lineup_ids.length) saved.lineup_ids = lineup_ids;
      if (Array.isArray(bench_ids) && bench_ids.length) saved.bench_ids = bench_ids;
      if (captain_id != null) saved.captain_id = captain_id;
      if (vice_captain_id != null) saved.vice_captain_id = vice_captain_id;
      if (total_xp != null) saved.total_xp = total_xp;
      return [`${start}-${start + horizon - 1}`, saved];
    }));
    return updateSnapshot(bucket, snapshot, "batch");
  }
  return json({ error: "Unknown publishing action." }, 404);
}

async function officialFpl(path) {
  try {
    const response = await fetch(`https://fantasy.premierleague.com/api${path}/`, {
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(10000),
    });
    if (response.ok) return json(await response.json());
    if (response.status === 404) return json({ error: "Entry or league not found in Official FPL." }, 404);
  } catch {
    // Return a consistent message for upstream timeouts and network errors.
  }
  return json({ error: "Official FPL is temporarily unavailable. Try again shortly." }, 502);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const { pathname } = url;
    const { method } = request;
    if (pathname.startsWith("/api/automation/")) {
      if (!canPublish(request, env)) return json({ error: "Publishing access required." }, 403);
      return automation(request, url, env.BUCKET);
    }
    const user = request.headers.get("oai-authenticated-user-id");
    const publisherRead = !user && method === "GET" && pathname === "/projections.json" && canPublish(request, env);
    if (!user && !publisherRead) return new Response("Sign in with ChatGPT to open this private dashboard.", { status: 401 });
    if (method !== "GET" && (method !== "POST" || request.headers.get("Origin") !== url.origin)) {
      return json({ error: "Request not allowed." }, 403);
    }
    if (pathname === "/api/preferences") {
      return preferences(request, env.BUCKET, `preferences/${encodeURIComponent(user)}.json`);
    }
    if (pathname === "/projections.json") {
      if (method === "POST") return json({ error: "Projection snapshots are updated by GitHub Actions." }, 405);
      const updated = await env.BUCKET.get(snapshotKey);
      if (updated) return new Response(updated.body, { headers: {
        "Content-Type": mime.json,
        "Cache-Control": "private, no-store",
        "Last-Modified": updated.uploaded.toUTCString(),
      } });
    }
    if (method !== "GET") return json({ error: "Unknown action." }, 404);
    const entry = pathname.match(/^\/api\/entry\/([1-9]\d{0,9})(\/history)?$/);
    if (entry) return officialFpl(`/entry/${entry[1]}${entry[2] ?? ""}`);
    const league = pathname.match(/^\/api\/league\/([1-9]\d{0,9})$/);
    if (league) return officialFpl(`/leagues-classic/${league[1]}/standings`);
    const route = pathname === "/" ? "/index.html" : decodeURI(pathname);
    const body = Object.hasOwn(files, route) ? files[route] : null;
    return new Response(body ?? "Not found", { status: body === null ? 404 : 200, headers: {
      "Content-Type": mime[route.split(".").at(-1)] ?? "text/plain",
      "Cache-Control": "private, no-store",
      "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'",
      "X-Content-Type-Options": "nosniff",
    } });
  },
};
