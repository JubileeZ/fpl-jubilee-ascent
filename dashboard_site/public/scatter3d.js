const WIDTH = 760;
const HEIGHT = 430;
const COLORS = { G: "#b45309", D: "#15803d", M: "#0066cc", F: "#dc2626" };
const POSITIONS = { G: "GKP", D: "DEF", M: "MID", F: "FWD" };
const CAMERA = { yaw: 0.62, pitch: 0.30, zoom: 1 };
const clamp = (number, min, max) => Math.min(max, Math.max(min, number));
const dotRadius = (player) => Math.sqrt(9 + 27 * clamp(player.minutes ?? 0, 0, 90) / 90);
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]
));

function playerName(player) {
  return [player.full_name || player.name, player.team, POSITIONS[player.pos] || player.pos].filter(Boolean).join(" · ");
}

function playerValues(player, yKey) {
  const minutes = Number.isFinite(player.minutes) ? ` · ${player.minutes.toFixed(1)} xMins/GW` : "";
  return `£${player.price.toFixed(1)}m · ${player[yKey].toFixed(2)} ${yKey === "rate" ? "xP/90" : "xP/GW"} · ${player.ownership_pct.toFixed(2)}% owned${minutes}`;
}

export function chartPlayers(rows, yKey, includeNoAppearances, dreamRoles = new Map()) {
  const available = rows.filter((player) => ["price", yKey, "ownership_pct"].every((key) => Number.isFinite(player[key])));
  return {
    plotted: available.filter((player) => includeNoAppearances || dreamRoles.has(player.id) || (player.minutes_played ?? player.actual_minutes) > 0),
    unavailable: rows.length - available.length,
  };
}

export function projectionScene(players, yKey, camera = CAMERA) {
  const keys = ["price", yKey, "ownership_pct"];
  const ranges = keys.map((key, axis) => {
    const values = players.map((player) => player[key]);
    const min = axis === 0 && values.length ? Math.min(...values) : Math.min(0, ...values);
    const max = Math.max(min + (axis === 0 ? 0.5 : 1), ...values);
    return [min, max];
  });
  const cosYaw = Math.cos(camera.yaw);
  const sinYaw = Math.sin(camera.yaw);
  const cosPitch = Math.cos(camera.pitch);
  const sinPitch = Math.sin(camera.pitch);
  const scale = 120 * camera.zoom;
  function project([x, y, z]) {
    const horizontal = x * cosYaw - z * sinYaw;
    const depth = x * sinYaw + z * cosYaw;
    return {
      x: WIDTH / 2 + horizontal * scale,
      y: HEIGHT / 2 - (y * cosPitch - depth * sinPitch) * scale,
      depth: depth * cosPitch + y * sinPitch,
    };
  }
  const points = players.map((player) => {
    const coordinates = ranges.map(([min, max], axis) => 2 * (player[keys[axis]] - min) / (max - min) - 1);
    return { ...project(coordinates), player };
  }).sort((a, b) => b.depth - a.depth || a.player.id - b.player.id);
  return { points, project, ranges };
}

export function playersAtPoint(points, x, y, radius) {
  return points
    .filter((point) => (point.x - x) ** 2 + (point.y - y) ** 2 <= radius ** 2)
    .map((point) => point.player)
    .sort((a, b) => playerName(a).localeCompare(playerName(b)) || a.id - b.id);
}

export function sceneSvg(scene, yKey, selected, dreamRoles, watchlist, focus = false) {
  const axisNames = ["Price (£m)", yKey === "rate" ? "xP / 90" : "xP / GW", "Ownership (%)"];
  const { points, project, ranges } = scene;
  const origin = project([-1, -1, -1]);
  const extent = (axis, fraction) => project(axisNames.map((_, i) => i === axis ? 2 * fraction - 1 : -1));
  const line = (a, b, cls) => `<line class="${cls}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`;
  const floor = Array.from({ length: 5 }, (_, i) => {
    const t = -1 + i / 2;
    return line(project([t, -1, -1]), project([t, -1, 1]), "scatter-grid")
      + line(project([-1, -1, t]), project([1, -1, t]), "scatter-grid");
  }).join("");
  const axes = axisNames.map((label, axis) => {
    const end = extent(axis, 1);
    const side = Math.sign(end.x - origin.x) || 1;
    const [min, max] = ranges[axis];
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => {
      const { x, y } = extent(axis, fraction);
      const value = min + (max - min) * fraction;
      const offset = axis === 1 ? -8 : side * 5;
      const anchor = offset < 0 ? "end" : "start";
      return `<circle cx="${x}" cy="${y}" r="2" class="scatter-tick"/>
        <text x="${x + offset}" y="${y + (axis === 1 ? 3 : 15)}" text-anchor="${anchor}" class="scatter-scale">${value.toFixed(axis === 2 ? 0 : 1)}</text>`;
    }).join("");
    const labelPoint = axis === 1 ? extent(axis, 0.5) : end;
    return line(origin, end, "scatter-axis") + ticks +
      `<text x="${labelPoint.x + (axis === 1 ? -36 : 0)}" y="${labelPoint.y + (axis === 1 ? 4 : 34)}"
        text-anchor="${axis === 1 ? "end" : "middle"}" class="scatter-axis-label">${label}</text>`;
  }).join("");
  const watched = new Set(watchlist);
  const dots = points.map(({ x, y, player }) => {
    const role = dreamRoles.get(player.id);
    const radius = dotRadius(player);
    const title = [playerName(player), playerValues(player, yKey), role].filter(Boolean).join(" · ");
    return { role, markup: `<g opacity="${focus && !role && player.id !== selected ? .18 : 1}">
      <circle data-point="${player.id}" cx="${x}" cy="${y}" r="${radius}" fill="${COLORS[player.pos] || "#64748b"}"
        stroke="${watched.has(player.id) ? "#0e766e" : "#fff"}" stroke-width="1.25"><title>${escape(title)}</title></circle>
      ${role ? `<circle cx="${x}" cy="${y}" r="${radius + 2.5}" class="dream-outline" data-dream-role="${role}" aria-hidden="true"/>` : ""}
    </g>` };
  }).sort((a, b) => Number(Boolean(a.role)) - Number(Boolean(b.role))).map(({ markup }) => markup).join("");
  const pinned = points.find(({ player }) => player.id === selected);
  let label = "";
  if (pinned && pinned.x >= 0 && pinned.x <= WIDTH && pinned.y >= 0 && pinned.y <= HEIGHT) {
    const { x, y, player } = pinned;
    const name = [player.full_name || player.name, player.team].filter(Boolean).join(" · ");
    const labelX = clamp(x + 10, 8, WIDTH - Math.max(100, name.length * 11));
    const labelY = clamp(y - 12, 20, HEIGHT - 10);
    label = `<circle cx="${x}" cy="${y}" r="${dotRadius(player) + (dreamRoles.has(player.id) ? 5.5 : 3)}" class="scatter-selected"/>
      <text x="${labelX}" y="${labelY}" class="scatter-pin">${escape(name)}</text>`;
  }
  return `<svg class="chart-svg" viewBox="0 0 ${WIDTH} ${HEIGHT}" role="img"
    aria-label="3D player chart. Price on X, ${axisNames[1]} on Y, Ownership on Z. Use the player picker to select by name."
    xmlns="http://www.w3.org/2000/svg">${floor}${axes}${dots}${label}</svg>`;
}

export function mountExplorerScatter(root, { onSelect, onDetails }) {
  const canvas = root.querySelector("[data-scatter-canvas]");
  const picker = root.querySelector("[data-scatter-picker]");
  const preview = root.querySelector("[data-scatter-preview]");
  const matches = root.querySelector("[data-scatter-matches]");
  const details = root.querySelector("[data-scatter-details]");
  const status = root.querySelector("[data-scatter-status]");
  let camera = { ...CAMERA };
  let data = { players: [], yKey: "perGameweek", dreamRoles: new Map(), focus: false, watchlist: [] };
  let selected = null;
  let hovered = null;
  let scene;
  let drag = null;
  let animation = null;

  function draw() {
    scene = projectionScene(data.players, data.yKey, camera);
    canvas.innerHTML = sceneSvg(scene, data.yKey, selected, data.dreamRoles, data.watchlist, data.focus);
  }

  function showPreview() {
    const player = hovered ?? data.players.find((item) => item.id === selected);
    preview.textContent = player ? `${playerName(player)} — ${playerValues(player, data.yKey)}${data.dreamRoles.has(player.id) ? ` · Dream Team ${data.dreamRoles.get(player.id)}` : ""}` : "Select a player to pin their label.";
  }

  function clearMatches() {
    matches.replaceChildren();
    matches.hidden = true;
  }

  function select(id) {
    selected = id;
    hovered = null;
    picker.value = id ?? "";
    details.disabled = id === null;
    clearMatches();
    draw();
    showPreview();
    onSelect(id);
  }

  function hits(event) {
    const svg = canvas.querySelector("svg");
    const matrix = svg.getScreenCTM();
    if (!matrix) return [];
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    const radius = Math.max(9.5, (event.pointerType === "touch" ? 16 : 9) / Math.hypot(matrix.a, matrix.b));
    return playersAtPoint(scene.points, point.x, point.y, radius);
  }

  function moveCamera(yaw, pitch) {
    camera.yaw += yaw;
    camera.pitch = clamp(camera.pitch + pitch, -Math.PI / 2, Math.PI / 2);
  }

  function scheduleDraw() {
    if (animation !== null) return;
    animation = requestAnimationFrame(() => {
      animation = null;
      draw();
    });
  }

  canvas.addEventListener("pointerdown", (event) => {
    if (event.button === 0 && drag === null) {
      drag = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
      canvas.setPointerCapture(event.pointerId);
    }
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!drag) {
      const candidates = hits(event);
      hovered = candidates.length === 1 ? candidates[0] : null;
      showPreview();
      if (candidates.length > 1) preview.textContent = `${candidates.length} players here. Select the point to choose.`;
      return;
    }
    if (event.pointerId !== drag.id) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 5) return;
    drag = { ...drag, x: event.clientX, y: event.clientY, moved: true };
    clearMatches();
    moveCamera(dx / 130, -dy / 130);
    scheduleDraw();
  });
  canvas.addEventListener("pointerleave", () => { hovered = null; showPreview(); });
  canvas.addEventListener("pointercancel", () => { drag = null; });
  canvas.addEventListener("pointerup", (event) => {
    if (event.pointerId !== drag?.id) return;
    const moved = drag.moved;
    drag = null;
    if (moved) return;
    const candidates = hits(event);
    if (candidates.length === 1) select(candidates[0].id);
    if (candidates.length > 1) {
      matches.innerHTML = `<strong>Players at this point</strong>${candidates.map((player) =>
        `<button type="button" data-candidate="${player.id}">${escape(playerName(player))}${data.dreamRoles.has(player.id) ? ` · Dream Team ${data.dreamRoles.get(player.id)}` : ""}<small>${escape(playerValues(player, data.yKey))}</small></button>`
      ).join("")}`;
      matches.hidden = false;
      matches.querySelector("button")?.focus();
    }
  });
  matches.addEventListener("click", (event) => {
    const option = event.target.closest("[data-candidate]");
    if (option) {
      select(Number(option.dataset.candidate));
      picker.focus();
    }
  });
  picker.addEventListener("change", () => select(picker.value ? Number(picker.value) : null));
  details.addEventListener("click", () => { if (selected !== null) onDetails(selected); });
  root.querySelectorAll("[data-camera]").forEach((button) => button.addEventListener("click", () => {
    const action = button.dataset.camera;
    if (action === "reset") camera = { ...CAMERA };
    if (action === "in") camera.zoom = clamp(camera.zoom * 1.25, 0.65, 3.2);
    if (action === "out") camera.zoom = clamp(camera.zoom / 1.25, 0.65, 3.2);
    if (action === "left") moveCamera(-0.24, 0);
    if (action === "right") moveCamera(0.24, 0);
    if (action === "up") moveCamera(0, 0.18);
    if (action === "down") moveCamera(0, -0.18);
    clearMatches();
    draw();
  }));

  return {
    update({ rows, yKey, includeNoAppearances, dreamRoles, watchlist, playerId, focus }) {
      const { plotted, unavailable } = chartPlayers(rows, yKey, includeNoAppearances, dreamRoles);
      data = { players: plotted, yKey, dreamRoles, watchlist, focus };
      selected = plotted.some((player) => player.id === playerId) ? playerId : null;
      hovered = null;
      const hidden = rows.length - plotted.length - unavailable;
      status.textContent = [
        `${plotted.length} players plotted`,
        hidden ? `${hidden} without season minutes` : "",
        unavailable ? `${unavailable} missing a chart value` : "",
        playerId != null && selected === null && rows.some((player) => player.id === playerId) ? "Selected player available in the table" : "",
      ].filter(Boolean).join(" · ");
      const sorted = [...plotted].sort((a, b) => playerName(a).localeCompare(playerName(b)) || a.id - b.id);
      const names = sorted.map(playerName);
      const duplicates = new Set(names.filter((name, index) => names[index - 1] === name));
      picker.innerHTML = '<option value="">Select player</option>' + sorted.map((player, index) => {
        const name = names[index];
        return `<option value="${player.id}">${escape(duplicates.has(name) ? `${name} · #${player.id}` : name)}</option>`;
      }).join("");
      picker.value = selected ?? "";
      details.disabled = selected === null;
      clearMatches();
      draw();
      showPreview();
    },
  };
}
