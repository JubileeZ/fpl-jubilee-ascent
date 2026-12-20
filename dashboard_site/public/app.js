const main = document.querySelector("#main");
const pages = ["performance", "explorer", "research", "methodology"];
const position = { G: "GKP", D: "DEF", M: "MID", F: "FWD" };
const formatted = new Intl.NumberFormat("en-GB");
const el = (selector, root = document) => root.querySelector(selector);
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const number = (value, digits = 0) => Number.isFinite(value) ? value.toFixed(digits) : "—";
const integer = (value) => Number.isFinite(value) ? formatted.format(value) : "—";
const stamp = (value) => value ? new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(value)) + " UTC" : "Unavailable";
const option = (value, label = value, selected = false) => `<option value="${escape(value)}"${selected ? " selected" : ""}>${escape(label)}</option>`;
const tile = (label, value) => `<div class="tile"><small>${escape(label)}</small><b>${escape(value)}</b></div>`;
const empty = (message) => `<p class="muted">${escape(message)}</p>`;
const table = (headers, rows) => `<div class="table-wrap" tabindex="0"><table><thead><tr>${headers.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;

async function get(url, options) {
  const result = await fetch(url, options);
  if (!result.ok) {
    const body = await result.json().catch(() => ({}));
    throw new Error(body.error || `Could not load the dashboard (HTTP ${result.status}).`);
  }
  return result.headers.get("Content-Type")?.includes("application/json") ? result.json() : result.text();
}

const getPrefs = () => get("/api/preferences");
const savePrefs = (change) => get("/api/preferences", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change) });

function message(target, error) {
  target.classList.toggle("error", Boolean(error));
  target.textContent = error?.message ?? "";
}

async function performance(root) {
  const prefs = await getPrefs();
  root.innerHTML = `<h1>Performance</h1><div class="card"><form class="row">
    <label>FPL Entry ID<input required name="entry" maxlength="10" inputmode="numeric" pattern="[1-9][0-9]{0,9}" value="${escape(prefs.entryId)}"></label>
    <button class="primary">Load entry</button></form><p class="notice" role="status"></p></div><div class="results"></div>`;
  const form = el("form", root);
  const results = el(".results", root);
  async function loadEntry(id, save = false) {
    const button = el("button", form);
    const status = el(".notice", root);
    button.disabled = true;
    status.textContent = "Loading Official FPL…";
    results.innerHTML = "";
    try {
      const [profile, history, snapshot] = await Promise.all([
        get(`/api/entry/${id}`), get(`/api/entry/${id}/history`), get("/projections.json"),
      ]);
      if (save) await savePrefs({ entryId: id });
      const weeks = history.current ?? [];
      const chips = new Map((history.chips ?? []).map((chip) => [chip.event, chip.name]));
      const leagueList = (profile.leagues?.classic ?? []).filter((league) => league.league_type === "x");
      results.innerHTML = `<section class="card"><h2>${escape(profile.name || `Entry ${id}`)}</h2>
        <div class="tiles">${tile("Overall points", integer(profile.summary_overall_points))}
        ${tile("Overall rank", integer(profile.summary_overall_rank))}${tile("Latest GW points", integer(weeks.at(-1)?.points))}</div></section>
        <section class="card"><h2>Gameweek results</h2>${weeks.length ? table(
          ["GW", "Points", "Net points", "FPL average", "Overall rank", "Bench", "Chip"],
          weeks.slice().reverse().map((gw) => [gw.event, gw.points, gw.points - gw.event_transfers_cost,
            integer(snapshot.meta.global_gameweeks?.[gw.event]?.average_entry_score), integer(gw.overall_rank),
            gw.points_on_bench, escape(chips.get(gw.event) || "—")]),
        ) : empty("No completed Gameweeks.")}</section>
        ${leagueList.length ? `<section class="card"><h2>Classic Mini-Leagues</h2><label>League<select id="league"><option value="">Select a league</option>${leagueList.map((league) => option(league.id, league.name)).join("")}</select></label><div id="standings" class="notice"></div></section>` : ""}`;
      el("#league", results)?.addEventListener("change", async (event) => {
        const league = event.target.value;
        const standings = el("#standings", results);
        standings.textContent = league ? "Loading standings…" : "";
        if (!league) return;
        try {
          const data = await get(`/api/league/${league}`);
          if (event.target.value !== league) return;
          const rows = data.standings?.results ?? [];
          standings.innerHTML = rows.length ? table(["Rank", "Entry", "Manager", "Total"], rows.map((manager) =>
            [integer(manager.rank), escape(manager.entry_name), escape(manager.player_name), integer(manager.total)])) : empty("No standings available.");
        } catch (error) {
          if (event.target.value === league) message(standings, error);
        }
      });
      message(status);
    } catch (error) {
      message(status, error);
    } finally {
      button.disabled = false;
    }
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void loadEntry(Number(new FormData(form).get("entry")), true);
  });
  if (prefs.entryId) await loadEntry(prefs.entryId);
}

const components = {
  xp_minutes: "Appearance", xp_goals: "Goals", xp_assists: "Assists", xp_clean_sheet: "Clean sheets",
  xp_conceded: "Conceded", xp_defcon: "Defensive contributions", xp_saves: "Saves", xp_bonus: "Bonus",
};

function totals(player, weeks) {
  const cells = weeks.map((week) => player.weeks[week]);
  const sum = (key) => cells.length && cells.every((cell) => Number.isFinite(cell?.[key]))
    ? cells.reduce((total, cell) => total + cell[key], 0) : null;
  const xp = sum("total_xp");
  const minutes = sum("xmins");
  return { xp, perGameweek: xp === null ? null : xp / weeks.length,
    minutes: minutes === null ? null : minutes / weeks.length,
    rate: xp !== null && minutes > 0 ? xp / (minutes / 90) : null };
}

async function explorer(root) {
  const [data, prefs] = await Promise.all([get("/projections.json"), getPrefs()]);
  const { players, meta } = data;
  let watchlist = prefs.watchlist;
  let sort = "xp";
  let direction = -1;
  let tab = "pool";
  let page = 0;
  const size = 30;
  const allWeeks = meta.unfinished_gameweeks;
  const first = allWeeks[0];
  const last = allWeeks.includes(meta.planning_gw_ids.at(-1)) ? meta.planning_gw_ids.at(-1) : allWeeks.at(-1);
  const lookup = new Map(players.map((p) => [p.id, p]));
  root.innerHTML = `<h1>Explorer</h1>
    <p class="muted">Champion ${escape(meta.default_model)} · Projections generated ${escape(stamp(meta.projection_generated_at))}</p>
    <section class="card">
      <div class="row">
        <label>Search players<input id="search" type="search" placeholder="Player or club"></label>
        <label>Position<select id="position"><option value="">All positions</option>${Object.entries(position).map(([key, label]) => option(key, label)).join("")}</select></label>
        <label>Horizon Start<select id="start">${allWeeks.map((week) => option(week, `GW ${week}`)).join("")}</select></label>
        <label>Horizon End<select id="end"></select></label>
      </div>
    </section>
    <section class="card">
      <div class="title-row"><h2 id="list-title">Player projections</h2><div class="row">
        <button id="pool" aria-pressed="true">Player pool</button><button id="watchlist" aria-pressed="false">Watchlist</button>
      </div></div>
      <p id="watch-status" role="status" class="notice"></p><div id="player-list"></div>
      <div id="paging" class="row"></div>
    </section>
    <section class="card">
      <div class="title-row"><h2>Dream Team</h2><button id="solve-dream" class="primary" type="button" disabled>Solve Dream Team</button></div>
      <p class="muted">One legal 15 for the selected Planning Horizon · £100m budget</p>
      <p id="dream-status" role="status" class="notice"></p><div id="dream-result"></div>
    </section>
    <details class="card"><summary>Projection snapshot</summary>
      <p>FPL inputs updated ${escape(stamp(meta.inputs_updated_at))}.</p>
      <form id="upload" class="row"><label>Upload projections.json<input name="snapshot" type="file" accept=".json,application/json" required></label>
      <button class="primary">Update projections</button></form><p id="upload-status" class="notice" role="status"></p>
    </details>
    <dialog id="player-dialog"></dialog>`;
  const start = el("#start", root);
  const end = el("#end", root);
  const watchStatus = el("#watch-status", root);
  const list = el("#player-list", root);
  const paging = el("#paging", root);
  const dialog = el("#player-dialog", root);
  const solveButton = el("#solve-dream", root);
  const dreamStatus = el("#dream-status", root);
  const dreamResult = el("#dream-result", root);
  let dreamQuery = 0;
  let dreamPlayers = new Set();
  const weeks = () => allWeeks.filter((week) => week >= Number(start.value) && week <= Number(end.value));
  const setEnds = (selected = Number(end.value)) => {
    const ends = allWeeks.filter((week) => week >= Number(start.value) && week < Number(start.value) + (meta.max_horizon ?? 19));
    const next = ends.includes(selected) ? selected : ends.at(-1);
    end.innerHTML = ends.map((week) => option(week, `GW ${week}`, week === next)).join("");
  };
  start.value = first ?? "";
  setEnds(last);
  const columns = [["name", "Player"], ["pos", "Position"], ["team", "Club"], ["price", "Price"],
    ["xp", "xP"], ["perGameweek", "xP / GW"], ["rate", "xP / 90"], ["minutes", "xMins / GW"], ["ownership_pct", "Ownership"]];
  function draw() {
    const selected = weeks();
    const query = el("#search", root).value.trim().toLowerCase();
    const pos = el("#position", root).value;
    const pool = tab === "watchlist" ? watchlist.map((id) => lookup.get(id)).filter(Boolean) : players;
    const rows = pool.filter((p) => (!pos || p.pos === pos) && `${p.name} ${p.full_name} ${p.team} ${p.team_full}`.toLowerCase().includes(query))
      .map((p) => ({ ...p, ...totals(p, selected) })).sort((a, b) => {
        if (a[sort] == null || b[sort] == null) return Number(a[sort] == null) - Number(b[sort] == null);
        return direction * (typeof a[sort] === "string" ? a[sort].localeCompare(b[sort]) : a[sort] - b[sort]);
      });
    const pagesCount = Math.ceil(rows.length / size);
    page = Math.min(page, Math.max(0, pagesCount - 1));
    el("#list-title", root).textContent = tab === "watchlist" ? "Player Watchlist" : "Player projections";
    el("#watchlist", root).textContent = `Watchlist (${watchlist.length}/15)`;
    for (const name of ["pool", "watchlist"]) el(`#${name}`, root).setAttribute("aria-pressed", tab === name);
    const headers = columns.map(([key, label]) => `<button data-sort="${key}" aria-label="Sort by ${label}">${label}${key === sort ? (direction < 0 ? " ↓" : " ↑") : ""}</button>`);
    const missing = tab === "watchlist" ? watchlist.filter((id) => !lookup.has(id)) : [];
    const shown = rows.slice(page * size, (page + 1) * size);
    list.innerHTML = (shown.length ? table([...headers, "Watchlist"], shown.map((p) => [
      `<button class="link" data-player="${p.id}">${escape(p.name)}</button>${dreamPlayers.has(p.id) ? " <small>Dream</small>" : ""}`, escape(position[p.pos] || p.pos_name), escape(p.team), `£${number(p.price, 1)}m`,
      number(p.xp, 2), number(p.perGameweek, 2), number(p.rate, 2), number(p.minutes, 1), `${number(p.ownership_pct, 1)}%`,
      `<button data-watch="${p.id}" aria-label="${watchlist.includes(p.id) ? "Remove" : "Watch"} ${escape(p.name)}">${watchlist.includes(p.id) ? "Remove" : "Watch"}</button>`,
    ])) : empty(tab === "watchlist" && !watchlist.length ? "Watch players from the player pool to see them here." : "No matching players.")) +
      missing.map((id) => `<p>Player ${id} is unavailable in this snapshot. <button data-watch="${id}">Remove</button></p>`).join("");
    paging.innerHTML = pagesCount > 1 ? `<button data-page="-1" ${page === 0 ? "disabled" : ""}>Previous</button><small>Page ${page + 1} of ${pagesCount}</small><button data-page="1" ${page + 1 === pagesCount ? "disabled" : ""}>Next</button>` : "";
  }
  function showPlayer(id) {
    const p = lookup.get(id);
    const selected = weeks();
    dialog.innerHTML = `<div class="title-row"><h2>${escape(p.full_name || p.name)}</h2><form method="dialog"><button>Close</button></form></div>
      <p>${escape(p.team_full || p.team)} · ${escape(position[p.pos])} · £${number(p.price, 1)}m</p>
      ${p.news ? `<p>${escape(p.news)}</p>` : ""}
      <div class="tiles">${tile("Goals / xG", `${number(p.actual_goals)} / ${number(p.actual_xg, 2)}`)}
      ${tile("Assists / xA", `${number(p.actual_assists)} / ${number(p.actual_xa, 2)}`)}
      ${tile("Actual minutes", integer(p.actual_minutes))}</div>
      <h3>Fixtures and Gameweek projections</h3>${table(["GW", "Fixture", "xP", "xMins"], selected.map((week) => {
        const cell = p.weeks[week];
        return [week, escape(cell?.fixture_label || "—"), number(cell?.total_xp, 2), number(cell?.xmins, 1)];
      }))}
      <h3>Projected scoring components</h3>${table(["Component", "Horizon xP"], Object.entries(components).map(([key, label]) => {
        const values = selected.map((week) => p.weeks[week]?.[key]);
        return [label, number(values.length && values.every(Number.isFinite) ? values.reduce((a, b) => a + b, 0) : null, 2)];
      }))}`;
    dialog.showModal();
  }
  async function checkDreamTeam(run = false) {
    const selected = weeks();
    const query = ++dreamQuery;
    const start = selected[0];
    const end = selected.at(-1);
    solveButton.disabled = true;
    dreamPlayers = new Set();
    dreamResult.replaceChildren();
    message(dreamStatus);
    draw();
    if (!selected.length) {
      dreamStatus.textContent = "No unfinished Gameweeks in this snapshot.";
      return;
    }
    const params = new URLSearchParams({ start, end, snapshot: meta.projection_generated_at });
    const url = "/api/dream-team?" + params;
    try {
      let state = await get(url, run ? { method: "POST" } : undefined);
      while (state.status === "queued" && query === dreamQuery && root.isConnected) {
        dreamStatus.textContent = "Dream Team is queued or solving in GitHub Actions.";
        await new Promise((resolve) => setTimeout(resolve, 5000));
        if (query !== dreamQuery || !root.isConnected) return;
        state = await get(url);
      }
      if (query !== dreamQuery || !root.isConnected) return;
      if (state.status === "unavailable") {
        dreamStatus.textContent = "Dream Team is available after the first automated Git projection refresh.";
        return;
      }
      if (state.status === "ready") {
        const result = state.result;
        dreamPlayers = new Set(result.player_ids);
        const squad = result.player_ids.map((id) => lookup.get(id)).filter(Boolean)
          .sort((a, b) => Object.keys(position).indexOf(a.pos) - Object.keys(position).indexOf(b.pos));
        dreamResult.innerHTML = table(["Player", "Position", "Club", "Price", "Horizon xP"], squad.map((p) =>
          [escape(p.name), escape(position[p.pos]), escape(p.team), `£${number(p.price, 1)}m`, number(totals(p, selected).xp, 2)]));
        dreamStatus.textContent = `GW ${start}–${end} · ${number(result.leftover, 1)}m remaining`;
        draw();
        return;
      }
      if (state.status === "failed" || state.status === "expired") {
        message(dreamStatus, new Error(state.error || "The solve timed out. Try again."));
      }
      solveButton.disabled = false;
    } catch (error) {
      if (query !== dreamQuery || !root.isConnected) return;
      message(dreamStatus, error);
      solveButton.disabled = false;
    }
  }
  el("#search", root).addEventListener("input", () => { page = 0; draw(); });
  el("#position", root).addEventListener("change", () => { page = 0; draw(); });
  start.addEventListener("change", () => { setEnds(); page = 0; void checkDreamTeam(); });
  end.addEventListener("change", () => { page = 0; void checkDreamTeam(); });
  solveButton.addEventListener("click", () => void checkDreamTeam(true));
  for (const name of ["pool", "watchlist"]) el(`#${name}`, root).addEventListener("click", () => { tab = name; page = 0; draw(); });
  function syncVisibleWatchlist() {
    if (!root.isConnected) {
      document.removeEventListener("visibilitychange", syncVisibleWatchlist);
    } else if (document.visibilityState === "visible" && !saving) {
      void getPrefs().then((state) => {
        if (!saving && root.isConnected) { watchlist = state.watchlist; draw(); }
      }).catch((error) => message(watchStatus, error));
    }
  }
  paging.addEventListener("click", (event) => {
    if (event.target.dataset.page) { page += Number(event.target.dataset.page); draw(); }
  });
  let saving = false;
  document.addEventListener("visibilitychange", syncVisibleWatchlist);
  list.addEventListener("click", async (event) => {
    const { sort: key, watch, player } = event.target.dataset;
    if (key) { direction = sort === key ? -direction : key === "name" || key === "team" || key === "pos" ? 1 : -1; sort = key; page = 0; draw(); }
    if (player) showPlayer(Number(player));
    if (watch && !saving) {
      const id = Number(watch);
      saving = true;
      event.target.disabled = true;
      try {
        ({ watchlist } = await savePrefs({ playerId: id, watched: !watchlist.includes(id) }));
        watchStatus.classList.remove("error");
        watchStatus.textContent = "Watchlist saved.";
        draw();
      } catch (error) {
        message(watchStatus, error);
      } finally {
        saving = false;
        event.target.disabled = false;
      }
    }
  });
  el("#upload", root).addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = el("#upload-status", root);
    const button = el("button", event.target);
    const file = new FormData(event.target).get("snapshot");
    button.disabled = true;
    status.textContent = "Updating projections…";
    try {
      await get("/projections.json", { method: "POST", headers: { "Content-Type": "application/json" }, body: file });
      await renderPage();
    } catch (error) {
      message(status, error);
    } finally {
      button.disabled = false;
    }
  });
  void checkDreamTeam();
}

function noteHtml(markdown) {
  const parts = markdown.split(/\n\s*\n/);
  return parts.map((part) => {
    const safe = escape(part.trim());
    if (!safe) return "";
    if (safe.startsWith("```")) return `<pre>${safe.split("\n").slice(1, -1).join("\n")}</pre>`;
    if (safe.startsWith("|")) return `<pre>${safe}</pre>`;
    return safe.split("\n").map((line) => {
      const heading = line.match(/^(#{1,6})\s+(.+)$/);
      if (heading) { const level = Math.min(6, heading[1].length + 1); return `<h${level}>${heading[2]}</h${level}>`; }
      return `<p>${line.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")}</p>`;
    }).join("");
  }).join("");
}

async function research(root) {
  const topics = await get("/research.json");
  root.innerHTML = `<h1>Research</h1><section class="card"><div class="row">
    <label>Find research topic<input type="search"></label><label>Topic<select></select></label></div></section>
    <article class="card" id="note"></article>`;
  const search = el("input", root);
  const select = el("select", root);
  const note = el("#note", root);
  let request = 0;
  async function show() {
    const current = ++request;
    const topic = topics.find((t) => t.slug === select.value);
    if (!topic) { note.innerHTML = empty("No matching topics."); return; }
    note.textContent = "Loading research note…";
    const path = `/research/${encodeURIComponent(topic.slug)}/${encodeURIComponent(topic.file)}`;
    try {
      const markdown = await get(path);
      if (current !== request) return;
      const repo = `https://github.com/JubileeZ/FPL-Jubilee-Ascent/blob/main/docs/research/${encodeURIComponent(topic.slug)}/`;
      note.innerHTML = `<div class="title-row"><small>${escape(topic.status)}</small><a href="${path}" download>Download note</a></div>
        <div class="note">${noteHtml(markdown)}</div>${topic.csv_files.length ? `<h3>Companion data</h3><ul>${topic.csv_files.map((name) => `<li><a href="${repo}${encodeURIComponent(name)}">${escape(name)}</a></li>`).join("")}</ul>` : ""}`;
    } catch (error) {
      if (current === request) message(note, error);
    }
  }
  function filter() {
    const query = search.value.trim().toLowerCase();
    select.innerHTML = topics.filter((t) => `${t.title} ${t.slug}`.toLowerCase().includes(query)).map((t) => option(t.slug, t.title)).join("");
    void show();
  }
  search.addEventListener("input", filter);
  select.addEventListener("change", show);
  filter();
}

async function methodology(root) {
  const data = await get("/methodology.json");
  const ledger = data.candidate_ledger_summary;
  root.innerHTML = `<h1>Model Methodology</h1><p class="muted">Champion at build time · ${escape(data.champion)}</p>
    ${data.pipeline_layers.map((layer) => `<details class="card" open><summary>${escape(layer.name)}</summary>
      <p>${escape(layer.summary)}</p><pre>${escape(layer.formula)}</pre><p>${escape(layer.details)}</p></details>`).join("")}
    <section class="card"><h2>Candidate policy</h2><p>${escape(ledger.policy)}</p>
      <div class="tiles">${tile("Shipped levers", ledger.shipped_count)}${tile("Dead levers", ledger.dead_count)}</div>
      <details><summary>Comparison Slate</summary><p>${escape(ledger.slate.join(", "))}</p></details></section>`;
}

const views = { performance, explorer, research, methodology };
async function renderPage() {
  const hash = location.hash.slice(1);
  const page = pages.includes(hash) ? hash : "performance";
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const root = document.createElement("div");
  root.textContent = "Loading dashboard…";
  main.replaceChildren(root);
  try {
    await views[page](root);
  } catch (error) {
    message(root, error);
  }
}

window.addEventListener("hashchange", renderPage);
void renderPage();
