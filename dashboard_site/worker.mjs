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
const actionsUrl = "https://api.github.com/repos/JubileeZ/fpl-jubilee-ascent/actions/workflows/update-fpl-site.yml/dispatches";
const jobAgeLimit = 20 * 60 * 1000;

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

async function jobKey(meta, start, end) {
  const source = new TextEncoder().encode(JSON.stringify([meta.source_sha, meta.projection_generated_at, start, end]));
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", source));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function dreamTeam(request, url, env) {
  const start = Number(url.searchParams.get("start"));
  const end = Number(url.searchParams.get("end"));
  const meta = await snapshotMeta(env.BUCKET);
  if (!validId(start) || !validId(end) || start > end || end > 38 || end - start >= (meta.max_horizon ?? 19) ||
    !Array.from({ length: end - start + 1 }, (_, step) => start + step).every((gw) => meta.unfinished_gameweeks.includes(gw))) {
    return json({ error: "Choose a contiguous horizon of unfinished Gameweeks." }, 400);
  }
  if (url.searchParams.get("snapshot") !== meta.projection_generated_at) {
    return json({ error: "Projections changed. Reload Explorer before solving." }, 409);
  }
  if (!gitSha(meta.source_sha) || !meta.dream_key || !env.FPL_ACTIONS_TOKEN) {
    return json({ status: "unavailable" });
  }
  const key = await jobKey(meta, start, end);
  const path = `dream-team/${key}.json`;
  const stored = await env.BUCKET.get(path);
  const job = stored ? await stored.json() : null;
  const active = job?.status === "queued" && Date.now() - job.queuedAt < jobAgeLimit;
  if (active || job?.status === "ready") return json(job);
  if (request.method === "GET") return json(job?.status === "queued" ? { status: "expired" } : job ?? { status: "idle" });

  const attempt = crypto.randomUUID();
  const queued = {
    status: "queued", attempt, queuedAt: Date.now(), start, end,
    model: meta.default_model, dreamKey: meta.dream_key,
  };
  const claimed = await env.BUCKET.put(path, JSON.stringify(queued), {
    onlyIf: stored ? { etagMatches: stored.etag } : { etagDoesNotMatch: "*" },
  });
  if (!claimed) return json({ status: "queued" });
  let accepted = false;
  try {
    const dispatch = await fetch(actionsUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json", Accept: "application/vnd.github+json",
        Authorization: `Bearer ${env.FPL_ACTIONS_TOKEN}`, "X-GitHub-Api-Version": "2026-03-10",
        "User-Agent": "FPL-Jubilee-Ascent-Site",
      },
      body: JSON.stringify({ ref: "main", inputs: {
        task: "dream-team", source_sha: meta.source_sha,
        start: String(start), end: String(end), job_key: key, attempt,
      } }),
      signal: AbortSignal.timeout(10000),
    });
    accepted = dispatch.ok;
  } catch {
    // Keep the failure on the job so the dashboard can retry it.
  }
  if (accepted) return json(queued, 202);
  const failed = { ...queued, status: "failed", error: "GitHub Actions could not start Dream Team. Try again." };
  await env.BUCKET.put(path, JSON.stringify(failed), { onlyIf: { etagMatches: claimed.etag } });
  return json(failed);
}

async function dreamInputs(url, bucket) {
  const key = url.searchParams.get("key") ?? "";
  if (!/^[a-f0-9]{64}$/.test(key)) return json({ error: "Invalid Dream Team job." }, 400);
  const record = await bucket.get(`dream-team/${key}.json`);
  const job = record ? await record.json() : null;
  if (job?.status !== "queued" || job.attempt !== url.searchParams.get("attempt")) {
    return json({ error: "Dream Team request expired." }, 409);
  }
  const inputs = await bucket.get(job.dreamKey);
  return inputs
    ? new Response(inputs.body, { headers: { "Content-Type": mime.json, "Cache-Control": "private, no-store" } })
    : json({ error: "Projections changed. Reload Explorer before solving." }, 409);
}

async function finishDreamTeam(request, bucket) {
  const data = await request.json().catch(() => null);
  if (!data || typeof data.key !== "string" || !/^[a-f0-9]{64}$/.test(data.key)) {
    return json({ error: "Invalid Dream Team job." }, 400);
  }
  const path = `dream-team/${data.key}.json`;
  const current = await bucket.get(path);
  const job = current ? await current.json() : null;
  if (!job || job.attempt !== data.attempt) return json({ error: "Dream Team request expired." }, 409);
  if (job.status !== "queued") return json({ status: job.status });
  const result = data.result;
  if (!data.error && (!Array.isArray(result?.player_ids) || new Set(result.player_ids).size !== 15 ||
    result.player_ids.length !== 15 || !result.player_ids.every(validId) ||
    result.horizon_start !== job.start || result.horizon !== job.end - job.start + 1 || result.model !== job.model)) {
    return json({ error: "Result does not match the requested Dream Team." }, 400);
  }
  const state = data.error
    ? { ...job, status: "failed", error: "Dream Team could not be solved. Try again." }
    : { ...job, status: "ready", result };
  const saved = await bucket.put(path, JSON.stringify(state), { onlyIf: { etagMatches: current.etag } });
  return saved ? json({ status: state.status }) : json({ error: "Dream Team request changed." }, 409);
}

async function preferences(request, bucket, key) {
  if (request.method === "GET") {
    const record = await bucket.get(key);
    return json(record ? await record.json() : { entryId: null, watchlist: [] });
  }
  const change = await request.json().catch(() => null);
  if (!change || !(change.entryId === null || validId(change.entryId) ||
    (validId(change.playerId) && typeof change.watched === "boolean"))) {
    return json({ error: "Invalid preference update." }, 400);
  }
  for (let attempt = 0; attempt < 5; attempt++) {
    const record = await bucket.get(key);
    const state = record ? await record.json() : { entryId: null, watchlist: [] };
    if (Object.hasOwn(change, "entryId")) {
      state.entryId = change.entryId;
    } else if (!change.watched) {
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

async function uploadSnapshot(request, bucket, automated = false) {
  const maxSize = automated ? 24_000_000 : 8_000_000;
  if (Number(request.headers.get("Content-Length")) > maxSize) return json({ error: "Projection export is too large." }, 413);
  const body = await request.text();
  if (body.length > maxSize) return json({ error: "Projection export is too large." }, 413);
  const payload = (() => { try { return JSON.parse(body); } catch { return null; } })();
  const snapshot = automated ? payload?.snapshot : payload;
  const solver = payload?.solver;
  const meta = snapshot?.meta;
  if (!meta || !Number.isFinite(Date.parse(meta.projection_generated_at)) ||
    (automated && (!gitSha(meta.source_sha) || !validId(meta.source_run) ||
      solver?.model !== meta.default_model || typeof solver.projections_csv !== "string" ||
      !Array.isArray(solver.bootstrap?.elements) || !Array.isArray(solver.fixtures) ||
      JSON.stringify(solver.unfinished_gameweeks) !== JSON.stringify(meta.unfinished_gameweeks))) ||
    typeof meta.default_model !== "string" || !Array.isArray(meta.unfinished_gameweeks) ||
    !Array.isArray(meta.planning_gw_ids) || !Array.isArray(snapshot.players) ||
    !snapshot.players.length || snapshot.players.some((p) => !validId(p?.id) || typeof p.name !== "string" || !p.weeks)) {
    return json({ error: "Choose a projections.json file produced by the Site exporter." }, 400);
  }
  if (!automated) {
    delete meta.source_sha;
    delete meta.source_run;
  }
  delete meta.dream_key;
  const current = await bucket.head(snapshotKey);
  const previous = await snapshotMeta(bucket);
  const latestRun = previous.last_source_run ?? previous.source_run ?? 0;
  if (Date.parse(meta.projection_generated_at) < Date.parse(previous.projection_generated_at) ||
    (automated && meta.source_run < latestRun)) {
    return json({ error: "This snapshot is older than the one on the Site." }, 409);
  }
  const { source_sha, projection_generated_at, default_model, unfinished_gameweeks, max_horizon } = meta;
  const dreamKey = automated ? `dream-inputs/${crypto.randomUUID()}.json` : undefined;
  if (dreamKey) await bucket.put(dreamKey, JSON.stringify(solver));
  let saved;
  try {
    saved = await bucket.put(snapshotKey, JSON.stringify(snapshot), {
      onlyIf: current ? { etagMatches: current.etag } : { etagDoesNotMatch: "*" },
      customMetadata: { meta: JSON.stringify({
        source_sha, projection_generated_at, default_model, unfinished_gameweeks, max_horizon,
        last_source_run: automated ? meta.source_run : latestRun, dream_key: dreamKey,
      }) },
    });
  } finally {
    const obsolete = saved ? previous.dream_key : dreamKey;
    if (obsolete) await bucket.delete(obsolete).catch(() => {});
  }
  return saved ? json({ updated: meta.projection_generated_at }) : json({ error: "A refresh just completed. Try again." }, 409);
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
      if (method === "GET" && pathname === "/api/automation/dream-inputs") return dreamInputs(url, env.BUCKET);
      if (method !== "POST") return json({ error: "Unknown publishing action." }, 404);
      if (pathname === "/api/automation/projections") return uploadSnapshot(request, env.BUCKET, true);
      if (pathname === "/api/automation/dream-team") return finishDreamTeam(request, env.BUCKET);
      return json({ error: "Unknown publishing action." }, 404);
    }
    const user = request.headers.get("oai-authenticated-user-id");
    if (!user) return new Response("Sign in with ChatGPT to open this private dashboard.", { status: 401 });
    if (method !== "GET" && (method !== "POST" || request.headers.get("Origin") !== url.origin)) {
      return json({ error: "Request not allowed." }, 403);
    }
    if (pathname === "/api/preferences") {
      return preferences(request, env.BUCKET, `preferences/${encodeURIComponent(user)}.json`);
    }
    if (pathname === "/api/dream-team") return dreamTeam(request, url, env);
    if (pathname === "/projections.json") {
      if (method === "POST") return uploadSnapshot(request, env.BUCKET);
      const updated = await env.BUCKET.get(snapshotKey);
      if (updated) return new Response(updated.body, { headers: { "Content-Type": mime.json, "Cache-Control": "private, no-store" } });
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
