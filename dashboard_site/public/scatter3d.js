const WIDTH = 760;
const HEIGHT = 430;
const COLORS = { G: "#ffba65", D: "#60e5b2", M: "#68b6ff", F: "#ff8078" };
const POSITIONS = { G: "GKP", D: "DEF", M: "MID", F: "FWD" };
const MIN_ZOOM = 0.65;
const MAX_ZOOM = 4.0;
const CAMERA = { yaw: 0.62, pitch: 0.30, zoom: 1, panX: 0, panY: 0 };
export const CAMERA_PRESETS = {
  "3d": { yaw: 0.62, pitch: 0.30, zoom: 1, panX: 0, panY: 0 },
  "value-price": { yaw: 0, pitch: 0, zoom: 1, panX: 0, panY: 0 },
  "value-ownership": { yaw: -Math.PI / 2, pitch: 0, zoom: 1, panX: 0, panY: 0 },
  "ownership-price": { yaw: 0, pitch: -Math.PI / 2, zoom: 1, panX: 0, panY: 0 },
};
export const SCATTER_COMPONENTS = [
  { key: "xpGoals", label: "Goals" },
  { key: "xpAssists", label: "Assists" },
  { key: "xpCs", label: "Clean sheets" },
  { key: "xpDefcon", label: "DefCon" },
  { key: "xpSaves", label: "Saves" },
  { key: "xpBonus", label: "Bonus" },
  { key: "xpAppearance", label: "Appearance" },
  { key: "xpConceded", label: "Conceded" },
];
const COMPONENT_LABELS = new Map(SCATTER_COMPONENTS.map(({ key, label }) => [key, label]));
export const SCATTER_GROUPS = {
  total: SCATTER_COMPONENTS.map(({ key }) => key),
  attack: ["xpGoals", "xpAssists"],
  defence: ["xpCs", "xpDefcon", "xpSaves", "xpConceded"],
};
const sameKeys = (a, b) => a.length === b.length && a.every((key) => b.includes(key));
const clamp = (number, min, max) => Math.min(max, Math.max(min, number));
const normalizeAngleDelta = (delta) => Math.atan2(Math.sin(delta), Math.cos(delta));
const dotRadius = (player, zoom = 1) => {
  const base = Math.sqrt(9 + 27 * clamp(player.minutes ?? 0, 0, 90) / 90);
  return zoom > 1 ? base * clamp(zoom ** 0.18, 1, 1.3) : base;
};
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]
));

export function scatterMetricLabel(selectedKeys, scale = "perGameweek") {
  const keys = SCATTER_COMPONENTS.map(({ key }) => key).filter((key) => selectedKeys.includes(key));
  const suffix = scale === "rate" ? " / 90" : " / GW";
  if (sameKeys(keys, SCATTER_GROUPS.total)) return `xP${suffix}`;
  if (sameKeys(keys, SCATTER_GROUPS.attack)) return `Attacking xP${suffix}`;
  if (sameKeys(keys, SCATTER_GROUPS.defence)) return `Defensive xP${suffix}`;
  if (keys.length === 1) return `${COMPONENT_LABELS.get(keys[0])} xP${suffix}`;
  if (keys.length === 2) return `${COMPONENT_LABELS.get(keys[0])} + ${COMPONENT_LABELS.get(keys[1])} xP${suffix}`;
  return `Custom xP (${keys.length})${suffix}`;
}

export function computeScatterValue(row, mode, selectedKeys, weekCount) {
  const total = mode === "total"
    ? (Number.isFinite(row.xp) ? row.xp : null)
    : selectedKeys.length && selectedKeys.every((key) => Number.isFinite(row[key]))
      ? selectedKeys.reduce((sum, key) => sum + row[key], 0)
      : null;
  const perGameweek = total === null || !(weekCount > 0) ? null : total / weekCount;
  const rate = perGameweek !== null && row.minutes > 0 ? perGameweek / (row.minutes / 90) : null;
  return { total, perGameweek, rate };
}

function playerName(player) {
  return [player.full_name || player.name, player.team, POSITIONS[player.pos] || player.pos].filter(Boolean).join(" · ");
}

function playerValues(player, yKey, yLabel) {
  const label = yLabel || (yKey === "rate" ? "xP / 90" : "xP / GW");
  const minutes = Number.isFinite(player.minutes) ? ` · ${player.minutes.toFixed(1)} xMins/GW` : "";
  return `£${player.price.toFixed(1)}m · ${player[yKey].toFixed(2)} ${label} · ${player.ownership_pct.toFixed(2)}% owned${minutes}`;
}

export function chartPlayers(rows, yKey, includeNoAppearances, dreamRoles = new Map()) {
  const available = rows.filter((player) => ["price", yKey, "ownership_pct"].every((key) => Number.isFinite(player[key])));
  return {
    plotted: available.filter((player) => includeNoAppearances || dreamRoles.has(player.id) || (player.minutes_played ?? player.actual_minutes) > 0),
    unavailable: rows.length - available.length,
  };
}

export function projectionScene(players, yKey, camera = CAMERA, viewport = {}) {
  const width = viewport?.width > 0 ? viewport.width : WIDTH;
  const height = viewport?.height > 0 ? viewport.height : HEIGHT;
  const keys = ["price", yKey, "ownership_pct"];
  const ranges = keys.map((key, axis) => {
    const values = players.map((player) => player[key]);
    if (axis === 1) {
      const rawMin = values.length ? Math.min(...values) : 0;
      const rawMax = values.length ? Math.max(...values) : 0;
      if (rawMax <= 0 && rawMin < 0) return [Math.min(-0.5, rawMin), 0];
      const min = Math.min(0, rawMin);
      return [min, Math.max(min + 0.5, rawMax)];
    }
    const min = axis === 0 && values.length ? Math.min(...values) : Math.min(0, ...values);
    const max = Math.max(min + (axis === 0 ? 0.5 : 1), ...values);
    return [min, max];
  });
  const cosYaw = Math.cos(camera.yaw);
  const sinYaw = Math.sin(camera.yaw);
  const cosPitch = Math.cos(camera.pitch);
  const sinPitch = Math.sin(camera.pitch);
  const padX = Math.min(64, width * 0.14);
  const padY = Math.min(48, height * 0.12);
  const baseScale = Math.min(width - 2 * padX, height - 2 * padY) / 2.75;
  const zoom = camera.zoom ?? 1;
  const scale = baseScale * zoom;
  const panX = camera.panX ?? 0;
  const panY = camera.panY ?? 0;
  function project([x, y, z]) {
    const horizontal = x * cosYaw - z * sinYaw;
    const depth = x * sinYaw + z * cosYaw;
    return {
      x: width / 2 + panX + horizontal * scale,
      y: height / 2 + panY - (y * cosPitch - depth * sinPitch) * scale,
      depth: depth * cosPitch + y * sinPitch,
    };
  }
  const points = players.map((player) => {
    const coordinates = ranges.map(([min, max], axis) => 2 * (player[keys[axis]] - min) / (max - min) - 1);
    return { ...project(coordinates), player };
  }).sort((a, b) => b.depth - a.depth || a.player.id - b.player.id);
  return { points, project, ranges, width, height, scale, zoom };
}

export function playersAtPoint(points, x, y, radius) {
  return points
    .filter((point) => (point.x - x) ** 2 + (point.y - y) ** 2 <= radius ** 2)
    .map((point) => point.player)
    .sort((a, b) => playerName(a).localeCompare(playerName(b)) || a.id - b.id);
}

export function sceneSvg(scene, yKey, selected, dreamRoles, watchlist, focus = false, yLabel = null) {
  const resolvedYLabel = yLabel || (yKey === "rate" ? "xP / 90" : "xP / GW");
  const axisNames = ["Price (£m)", resolvedYLabel, "Ownership (%)"];
  const { points, project, ranges } = scene;
  const width = scene.width ?? WIDTH;
  const height = scene.height ?? HEIGHT;
  const zoom = scene.zoom ?? 1;
  const origin = project([-1, -1, -1]);
  const extent = (axis, fraction) => project(axisNames.map((_, i) => i === axis ? 2 * fraction - 1 : -1));
  const line = (a, b, cls) => `<line class="${cls}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`;
  const floor = Array.from({ length: 5 }, (_, i) => {
    const t = -1 + i / 2;
    return line(project([t, -1, -1]), project([t, -1, 1]), "scatter-grid")
      + line(project([-1, -1, t]), project([1, -1, t]), "scatter-grid");
  }).join("");
  const axis0End = extent(0, 1);
  const axis0Visible = Math.hypot(axis0End.x - origin.x, axis0End.y - origin.y) >= 12;
  const axes = axisNames.map((label, axis) => {
    const end = extent(axis, 1);
    const dx = end.x - origin.x;
    const dy = end.y - origin.y;
    const axisLen = Math.hypot(dx, dy);
    if (axisLen < 12) return "";
    const isVertical = Math.abs(dy) > Math.abs(dx) * 2;
    const isHorizontal = Math.abs(dy) < 12;
    const side = Math.sign(dx) || 1;
    const [min, max] = ranges[axis];
    const allTicks = axisLen < 110 ? [0, 1] : axisLen < 210 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1];
    const tickFractions = axis === 2 && axis0Visible ? allTicks.filter((fraction) => fraction !== 0) : allTicks;
    const ticks = tickFractions.map((fraction) => {
      const { x, y } = extent(axis, fraction);
      const value = min + (max - min) * fraction;
      const offset = isVertical ? -8 : isHorizontal ? 0 : side * 5;
      const anchor = isVertical ? "end" : isHorizontal ? "middle" : offset < 0 ? "end" : "start";
      const textY = y + (isVertical ? 3 : isHorizontal ? 16 : 15);
      return `<circle cx="${x}" cy="${y}" r="2" class="scatter-tick"/>
        <text x="${x + offset}" y="${textY}" text-anchor="${anchor}" class="scatter-scale">${value.toFixed(axis === 2 ? 0 : 1)}</text>`;
    }).join("");
    const labelPoint = isVertical || isHorizontal ? extent(axis, 0.5) : end;
    let labelMarkup;
    if (isVertical) {
      const labelX = Math.max(14, labelPoint.x - 38);
      const labelY = clamp(labelPoint.y, 44, height - 44);
      labelMarkup = `<text x="${labelX}" y="${labelY}" text-anchor="middle" transform="rotate(-90 ${labelX} ${labelY})" class="scatter-axis-label">${escape(label)}</text>`;
    } else {
      const labelX = clamp(labelPoint.x, 44, width - 44);
      const labelY = clamp(labelPoint.y + 34, 16, height - 8);
      labelMarkup = `<text x="${labelX}" y="${labelY}" text-anchor="middle" class="scatter-axis-label">${escape(label)}</text>`;
    }
    return line(origin, end, "scatter-axis") + ticks + labelMarkup;
  }).join("");
  const watched = new Set(watchlist);
  const dots = points
    .filter(({ x, y }) => x >= -24 && x <= width + 24 && y >= -24 && y <= height + 24)
    .map(({ x, y, player }) => {
      const role = dreamRoles.get(player.id);
      const radius = dotRadius(player, zoom);
      const title = [playerName(player), playerValues(player, yKey, resolvedYLabel), role].filter(Boolean).join(" · ");
      return { role, markup: `<g opacity="${focus && !role && player.id !== selected ? .18 : 1}">
      <circle data-point="${player.id}" cx="${x}" cy="${y}" r="${radius}" fill="${COLORS[player.pos] || "#ababb3"}"
        stroke="${watched.has(player.id) ? "#64ddd9" : "#29292d"}" stroke-width="1.25"><title>${escape(title)}</title></circle>
      ${role ? `<circle cx="${x}" cy="${y}" r="${radius + 2.5}" class="dream-outline" data-dream-role="${role}" aria-hidden="true"/>` : ""}
    </g>` };
    }).sort((a, b) => Number(Boolean(a.role)) - Number(Boolean(b.role))).map(({ markup }) => markup).join("");
  const pinned = points.find(({ player }) => player.id === selected);
  let label = "";
  if (pinned && pinned.x >= 0 && pinned.x <= width && pinned.y >= 0 && pinned.y <= height) {
    const { x, y, player } = pinned;
    const name = [player.full_name || player.name, player.team].filter(Boolean).join(" · ");
    const anchor = x > width * 0.62 ? "end" : "start";
    const estWidth = Math.max(72, name.length * 7.5);
    const labelX = anchor === "end"
      ? clamp(x - 10, estWidth + 8, width - 8)
      : clamp(x + 10, 8, Math.max(8, width - estWidth - 8));
    const labelY = clamp(y - 12, 20, height - 10);
    label = `<circle cx="${x}" cy="${y}" r="${dotRadius(player, zoom) + (dreamRoles.has(player.id) ? 5.5 : 3)}" class="scatter-selected"/>
      <text x="${labelX}" y="${labelY}" text-anchor="${anchor}" class="scatter-pin">${escape(name)}</text>`;
  }
  return `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img"
    aria-label="3D player chart. Price on X, ${escape(resolvedYLabel)} on Y, Ownership on Z. Use the player picker to select by name."
    xmlns="http://www.w3.org/2000/svg">${floor}${axes}${dots}${label}</svg>`;
}

export function mountExplorerScatter(root, { onSelect, onDetails }) {
  const canvas = root.querySelector("[data-scatter-canvas]");
  const picker = root.querySelector("[data-scatter-picker]");
  const preview = root.querySelector("[data-scatter-preview]");
  const matches = root.querySelector("[data-scatter-matches]");
  const details = root.querySelector("[data-scatter-details]");
  const status = root.querySelector("[data-scatter-status]");
  const expandBtn = root.querySelector("[data-scatter-expand]");
  const viewButtons = [...root.querySelectorAll("[data-view]")];
  let camera = { ...CAMERA };
  let viewport = { width: WIDTH, height: HEIGHT };
  let data = { players: [], yKey: "perGameweek", yLabel: null, dreamRoles: new Map(), focus: false, watchlist: [] };
  let selected = null;
  let hovered = null;
  let scene;
  const activePointers = new Map();
  let gestureMoved = false;
  let gestureWasMulti = false;
  let prevPinch = null;
  let suppressContextMenu = false;
  let lastTap = { time: 0, x: 0, y: 0 };
  let animation = null;
  let cameraAnim = null;

  function syncViewport() {
    const w = canvas.clientWidth > 0 ? Math.max(300, Math.round(canvas.clientWidth)) : WIDTH;
    const h = canvas.clientHeight > 0 ? Math.max(240, Math.round(canvas.clientHeight)) : HEIGHT;
    if (Math.abs(w - viewport.width) >= 2 || Math.abs(h - viewport.height) >= 2) {
      viewport = { width: w, height: h };
      return true;
    }
    return false;
  }

  function setActiveView(name) {
    viewButtons.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.view === name)));
  }

  function cancelCameraAnim() {
    if (cameraAnim !== null) {
      cancelAnimationFrame(cameraAnim);
      cameraAnim = null;
    }
  }

  function clampPan(panX, panY) {
    const maxX = viewport.width * 0.6 * camera.zoom;
    const maxY = viewport.height * 0.6 * camera.zoom;
    return { panX: clamp(panX, -maxX, maxX), panY: clamp(panY, -maxY, maxY) };
  }

  function panBySvg(dx, dy) {
    cancelCameraAnim();
    const clamped = clampPan(camera.panX + dx, camera.panY + dy);
    camera.panX = clamped.panX;
    camera.panY = clamped.panY;
  }

  function zoomAt(factor, fx, fy) {
    cancelCameraAnim();
    const oldZoom = camera.zoom;
    const newZoom = clamp(oldZoom * factor, MIN_ZOOM, MAX_ZOOM);
    if (newZoom === oldZoom) return;
    const r = newZoom / oldZoom;
    const dx = fx - (viewport.width / 2 + camera.panX);
    const dy = fy - (viewport.height / 2 + camera.panY);
    camera.zoom = newZoom;
    const clamped = clampPan(camera.panX + dx * (1 - r), camera.panY + dy * (1 - r));
    camera.panX = clamped.panX;
    camera.panY = clamped.panY;
  }

  function clientToSvg(clientX, clientY) {
    const svg = canvas.querySelector("svg");
    if (!svg) return { x: viewport.width / 2, y: viewport.height / 2, scale: 1 };
    const matrix = svg.getScreenCTM();
    if (matrix) {
      const point = new DOMPoint(clientX, clientY).matrixTransform(matrix.inverse());
      return { x: point.x, y: point.y, scale: Math.hypot(matrix.a, matrix.b) || 1 };
    }
    const rect = svg.getBoundingClientRect();
    const sx = rect.width ? viewport.width / rect.width : 1;
    const sy = rect.height ? viewport.height / rect.height : 1;
    return { x: (clientX - rect.left) * sx, y: (clientY - rect.top) * sy, scale: rect.width ? rect.width / viewport.width : 1 };
  }

  function pinchState() {
    const [a, b] = [...activePointers.values()];
    return {
      mx: (a.x + b.x) / 2,
      my: (a.y + b.y) / 2,
      dist: Math.hypot(b.x - a.x, b.y - a.y),
    };
  }

  function draw() {
    scene = projectionScene(data.players, data.yKey, camera, viewport);
    canvas.innerHTML = sceneSvg(scene, data.yKey, selected, data.dreamRoles, data.watchlist, data.focus, data.yLabel);
  }

  function animateTo(target, name) {
    cancelCameraAnim();
    setActiveView(name);
    const nextCamera = {
      yaw: camera.yaw + normalizeAngleDelta(target.yaw - camera.yaw),
      pitch: target.pitch,
      zoom: target.zoom ?? 1,
      panX: target.panX ?? 0,
      panY: target.panY ?? 0,
    };
    const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    if (reduced) {
      camera = { ...nextCamera };
      draw();
      return;
    }
    const start = { ...camera };
    const duration = 250;
    const startedAt = performance.now();
    const step = (now) => {
      const raw = clamp((now - startedAt) / duration, 0, 1);
      const eased = 1 - (1 - raw) ** 3;
      camera = {
        yaw: start.yaw + (nextCamera.yaw - start.yaw) * eased,
        pitch: start.pitch + (nextCamera.pitch - start.pitch) * eased,
        zoom: start.zoom + (nextCamera.zoom - start.zoom) * eased,
        panX: start.panX + (nextCamera.panX - start.panX) * eased,
        panY: start.panY + (nextCamera.panY - start.panY) * eased,
      };
      draw();
      cameraAnim = raw < 1 ? requestAnimationFrame(step) : null;
    };
    cameraAnim = requestAnimationFrame(step);
  }

  function showPreview() {
    const player = hovered ?? data.players.find((item) => item.id === selected);
    preview.textContent = player ? `${playerName(player)} — ${playerValues(player, data.yKey, data.yLabel)}${data.dreamRoles.has(player.id) ? ` · Dream Team ${data.dreamRoles.get(player.id)}` : ""}` : "Select a player to pin their label.";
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
    const pt = clientToSvg(event.clientX, event.clientY);
    const radius = Math.max(9.5, (event.pointerType === "touch" ? 20 : 9) / pt.scale);
    return playersAtPoint(scene.points, pt.x, pt.y, radius);
  }

  function moveCamera(yaw, pitch) {
    cancelCameraAnim();
    setActiveView(null);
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

  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(() => {
      if (syncViewport()) scheduleDraw();
    });
    observer.observe(canvas);
  }

  function setExpanded(expanded) {
    root.classList.toggle("is-expanded", expanded);
    document.body.classList.toggle("scatter-expanded", expanded);
    if (expandBtn) {
      expandBtn.setAttribute("aria-pressed", String(expanded));
      expandBtn.setAttribute("aria-label", expanded ? "Exit expanded chart" : "Expand chart");
      expandBtn.setAttribute("title", expanded ? "Exit expanded chart" : "Expand chart");
      expandBtn.textContent = expanded ? "×" : "⤢";
    }
    requestAnimationFrame(() => {
      if (syncViewport()) draw();
    });
  }

  expandBtn?.addEventListener("click", () => setExpanded(!root.classList.contains("is-expanded")));
  const onEscape = (event) => {
    if (!root.isConnected) {
      document.removeEventListener("keydown", onEscape);
      document.body.classList.remove("scatter-expanded");
      return;
    }
    if (event.key === "Escape" && root.classList.contains("is-expanded")) setExpanded(false);
  };
  document.addEventListener("keydown", onEscape);

  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    const dy = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
    const factor = Math.exp(-clamp(dy, -120, 120) * 0.0022);
    const pt = clientToSvg(event.clientX, event.clientY);
    zoomAt(factor, pt.x, pt.y);
    clearMatches();
    scheduleDraw();
  }, { passive: false });

  canvas.addEventListener("contextmenu", (event) => {
    if (suppressContextMenu) {
      event.preventDefault();
      suppressContextMenu = false;
    }
  });

  canvas.addEventListener("dblclick", () => {
    clearMatches();
    animateTo(CAMERA_PRESETS["3d"], "3d");
  });

  canvas.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") { moveCamera(-0.24, 0); }
    else if (event.key === "ArrowRight") { moveCamera(0.24, 0); }
    else if (event.key === "ArrowUp") { moveCamera(0, 0.18); }
    else if (event.key === "ArrowDown") { moveCamera(0, -0.18); }
    else if (event.key === "+" || event.key === "=") { zoomAt(1.25, viewport.width / 2, viewport.height / 2); }
    else if (event.key === "-" || event.key === "_") { zoomAt(1 / 1.25, viewport.width / 2, viewport.height / 2); }
    else if (event.key === "0" || event.key === "Home") {
      event.preventDefault();
      clearMatches();
      animateTo(CAMERA_PRESETS["3d"], "3d");
      return;
    } else {
      return;
    }
    event.preventDefault();
    clearMatches();
    scheduleDraw();
  });

  canvas.addEventListener("pointerdown", (event) => {
    if (event.button > 2 && event.pointerType === "mouse") return;
    cancelCameraAnim();
    activePointers.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
      button: event.button,
      shiftKey: event.shiftKey,
    });
    canvas.setPointerCapture?.(event.pointerId);
    if (activePointers.size === 1) {
      gestureMoved = false;
      gestureWasMulti = false;
      prevPinch = null;
      suppressContextMenu = false;
    } else if (activePointers.size === 2) {
      gestureWasMulti = true;
      gestureMoved = true;
      prevPinch = pinchState();
    }
  });
  canvas.addEventListener("pointermove", (event) => {
    if (activePointers.size === 0) {
      const candidates = hits(event);
      hovered = candidates.length === 1 ? candidates[0] : null;
      showPreview();
      if (candidates.length > 1) preview.textContent = `${candidates.length} players here. Select the point to choose.`;
      return;
    }
    const prev = activePointers.get(event.pointerId);
    if (!prev) return;
    activePointers.set(event.pointerId, { ...prev, x: event.clientX, y: event.clientY });
    if (activePointers.size === 2) {
      const nextPinch = pinchState();
      if (prevPinch && prevPinch.dist > 4) {
        const midSvg = clientToSvg(nextPinch.mx, nextPinch.my);
        panBySvg((nextPinch.mx - prevPinch.mx) / midSvg.scale, (nextPinch.my - prevPinch.my) / midSvg.scale);
        zoomAt(nextPinch.dist / prevPinch.dist, midSvg.x, midSvg.y);
        clearMatches();
        scheduleDraw();
      }
      prevPinch = nextPinch;
      return;
    }
    if (activePointers.size === 1) {
      const dx = event.clientX - prev.x;
      const dy = event.clientY - prev.y;
      if (!gestureMoved && Math.hypot(dx, dy) < 5) {
        activePointers.set(event.pointerId, prev);
        return;
      }
      gestureMoved = true;
      clearMatches();
      if (prev.shiftKey || prev.button === 1 || prev.button === 2) {
        if (prev.button === 2) suppressContextMenu = true;
        const svgScale = clientToSvg(event.clientX, event.clientY).scale;
        panBySvg(dx / svgScale, dy / svgScale);
      } else {
        moveCamera(dx / 130, -dy / 130);
      }
      scheduleDraw();
    }
  });
  canvas.addEventListener("pointerleave", () => {
    if (activePointers.size === 0) {
      hovered = null;
      showPreview();
    }
  });
  function endPointer(event) {
    if (!activePointers.has(event.pointerId)) return;
    activePointers.delete(event.pointerId);
    if (activePointers.size === 1) {
      prevPinch = null;
      gestureWasMulti = true;
      return;
    }
    if (activePointers.size > 0) return;
    prevPinch = null;
    if (event.type !== "pointerup" || gestureMoved || gestureWasMulti || event.button !== 0) return;
    if (event.pointerType === "touch") {
      const now = performance.now();
      if (now - lastTap.time < 300 && Math.hypot(event.clientX - lastTap.x, event.clientY - lastTap.y) < 24) {
        lastTap = { time: 0, x: 0, y: 0 };
        clearMatches();
        animateTo(CAMERA_PRESETS["3d"], "3d");
        return;
      }
      lastTap = { time: now, x: event.clientX, y: event.clientY };
    }
    const candidates = hits(event);
    if (candidates.length === 1) select(candidates[0].id);
    if (candidates.length > 1) {
      matches.innerHTML = `<strong>Players at this point</strong>${candidates.map((player) =>
        `<button type="button" data-candidate="${player.id}">${escape(playerName(player))}${data.dreamRoles.has(player.id) ? ` · Dream Team ${data.dreamRoles.get(player.id)}` : ""}<small>${escape(playerValues(player, data.yKey, data.yLabel))}</small></button>`
      ).join("")}`;
      matches.hidden = false;
      matches.querySelector("button")?.focus();
    }
  }
  canvas.addEventListener("pointercancel", endPointer);
  canvas.addEventListener("pointerup", endPointer);
  matches.addEventListener("click", (event) => {
    const option = event.target.closest("[data-candidate]");
    if (option) {
      select(Number(option.dataset.candidate));
      picker.focus();
    }
  });
  picker.addEventListener("change", () => select(picker.value ? Number(picker.value) : null));
  details.addEventListener("click", () => { if (selected !== null) onDetails(selected); });
  viewButtons.forEach((button) => button.addEventListener("click", () => {
    const preset = CAMERA_PRESETS[button.dataset.view];
    if (!preset) return;
    clearMatches();
    animateTo(preset, button.dataset.view);
  }));
  root.querySelectorAll("[data-camera]").forEach((button) => button.addEventListener("click", () => {
    const action = button.dataset.camera;
    if (action === "reset") {
      clearMatches();
      animateTo(CAMERA_PRESETS["3d"], "3d");
      return;
    }
    cancelCameraAnim();
    if (action === "in") zoomAt(1.25, viewport.width / 2, viewport.height / 2);
    if (action === "out") zoomAt(1 / 1.25, viewport.width / 2, viewport.height / 2);
    if (action === "left") moveCamera(-0.24, 0);
    if (action === "right") moveCamera(0.24, 0);
    if (action === "up") moveCamera(0, 0.18);
    if (action === "down") moveCamera(0, -0.18);
    clearMatches();
    draw();
  }));

  return {
    update({ rows, yKey, yLabel = null, includeNoAppearances, dreamRoles, watchlist, playerId, focus }) {
      syncViewport();
      const { plotted, unavailable } = chartPlayers(rows, yKey, includeNoAppearances, dreamRoles);
      data = { players: plotted, yKey, yLabel, dreamRoles, watchlist, focus };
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
