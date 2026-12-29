"""Run with python tests/explorer_smoke.py path/to/projections.json on a populated snapshot."""

import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

public = Path(__file__).resolve().parents[1] / "dashboard_site/public"
snapshot = Path(sys.argv[1]).resolve()


def serve(route):
    name = route.request.url.split("/")[-1] or "index.html"
    path = snapshot if name == "projections.json" else public / name
    if path.is_file():
        route.fulfill(path=path)
    else:
        route.abort()


with sync_playwright() as playwright:
    exe = shutil.which("chromium") or shutil.which("google-chrome")
    browser = playwright.chromium.launch(executable_path=exe) if exe else playwright.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 940}, reduced_motion="reduce")
    page.set_default_timeout(12000)
    page.route("**/*", serve)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.goto("http://explorer.test/#explorer")
    find = page.locator
    names = find("#workspace-body [data-player]")
    names.first.wait_for()

    # Desktop drawer open by default; no obsolete toggle or hover-only legacy chrome
    assert find("#filter-panel").is_visible()
    assert find(".control-card").get_attribute("data-drawer-open") == "true"
    assert find(".filter-toggle").count() == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    # 3-plane Split alignment: Plane 1 (Expand), Plane 2 (Controls bar), Plane 3 (Stage top/bottom)
    planes = page.evaluate("""() => {
      const r = (sel) => document.querySelector(sel).getBoundingClientRect();
      const ce = r('[data-panel-expand="chart"]');
      const te = r('[data-panel-expand="table"]');
      const cb = r('.scatter-viewbar');
      const tb = r('.results-bar');
      const cs = r('.scatter-stage');
      const ts = r('.overview-table-wrap');
      return {
        expandDy: Math.abs(ce.top - te.top),
        barTopDy: Math.abs(cb.top - tb.top),
        barBotDy: Math.abs(cb.bottom - tb.bottom),
        stageTopDy: Math.abs(cs.top - ts.top),
        stageBotDy: Math.abs(cs.bottom - ts.bottom),
      };
    }""")
    assert planes["expandDy"] <= 3, planes
    assert planes["barTopDy"] <= 4 and planes["barBotDy"] <= 4, planes
    assert planes["stageTopDy"] <= 4 and planes["stageBotDy"] <= 4, planes

    # Draggable split handle + keyboard resize + double-click reset
    handle = find("#split-handle")
    assert handle.is_visible()
    assert handle.get_attribute("aria-valuenow") == "55"
    handle.focus()
    page.keyboard.press("ArrowLeft")
    assert handle.get_attribute("aria-valuenow") == "50"
    box = handle.bounding_box()
    assert box is not None
    mid_y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] / 2, mid_y)
    page.mouse.down()
    page.mouse.move(box["x"] - 140, mid_y, steps=4)
    page.mouse.up()
    dragged_pct = int(handle.get_attribute("aria-valuenow") or "0")
    assert 30 <= dragged_pct < 50, dragged_pct
    handle.dblclick()
    assert handle.get_attribute("aria-valuenow") == "55"

    # Five single-row concise preset tabs with zero wrapping / overflow
    presets = find("#preset-seg button")
    assert presets.count() == 5
    assert [presets.nth(i).inner_text().strip() for i in range(5)] == [
        "Summary", "Reality Check", "Components", "Attack", "Defence",
    ]
    assert find("#preset-seg").evaluate("el => el.scrollWidth <= el.clientWidth + 1")

    # 3-tier toggle-pill consistency: Tier 1 white active pill & #232429 tracks, Tier 2 soft frosted pill
    pill_styles = page.evaluate("""() => {
      const bg = (sel) => getComputedStyle(document.querySelector(sel)).backgroundColor;
      return {
        metric: bg('.rail-seg-metric button[aria-pressed="true"]'),
        scale: bg('.rail-seg-scale button[aria-pressed="true"]'),
        camera: bg('.scatter-presets button[aria-pressed="true"]'),
        compact: bg('#compact-metric-pill'),
        preset: bg('#preset-seg button.active'),
        workspaceTrack: bg('.workspace-tabs'),
        railTrack: bg('.rail-seg-metric'),
        presetTrack: bg('#preset-seg'),
      };
    }""")
    for key in ("metric", "scale", "camera", "compact"):
        assert pill_styles[key] == "rgb(245, 245, 247)", (key, pill_styles)
    for key in ("workspaceTrack", "railTrack", "presetTrack"):
        assert pill_styles[key] == "rgb(35, 36, 41)", (key, pill_styles)
    assert pill_styles["preset"] == "rgba(245, 245, 247, 0.15)", pill_styles

    # Split Overview freezes ONLY col 1 (Player) horizontally and its header stays above scrolling headers
    wrap = find(".overview-table-wrap")
    split_sticky = wrap.locator("thead th").evaluate_all(
        "ths => ths.slice(0, 5).map(th => ({ pos: getComputedStyle(th).position, left: getComputedStyle(th).left, z: parseInt(getComputedStyle(th).zIndex, 10) || 0 }))"
    )
    assert split_sticky[0]["pos"] == "sticky" and split_sticky[0]["left"] == "0px", split_sticky
    assert all(c["left"] == "auto" for c in split_sticky[1:4]), split_sticky
    assert split_sticky[0]["z"] > split_sticky[4]["z"], split_sticky
    wrap.evaluate("el => el.scrollLeft = 180")
    find(".overview-table-wrap.is-scrolled-x").wait_for()
    wrap.evaluate("el => el.scrollLeft = 0")

    # Expanded Table freezes Player, Pos, Club, Price horizontally with header z-index > scrolling header z-index
    find("[data-panel-expand=table]").click()
    assert not find("#scatter-card").is_visible()
    find("[data-preset=reality]").click()
    wrap = find(".overview-table-wrap")
    exp_sticky = wrap.locator("thead th").evaluate_all(
        "ths => ths.slice(0, 5).map(th => ({ pos: getComputedStyle(th).position, left: getComputedStyle(th).left, z: parseInt(getComputedStyle(th).zIndex, 10) || 0 }))"
    )
    assert all(c["pos"] == "sticky" and c["left"] != "auto" for c in exp_sticky[:4]), exp_sticky
    assert all(c["z"] > exp_sticky[4]["z"] for c in exp_sticky[:4]), exp_sticky
    offsets = wrap.evaluate(
        "el => [1,2,3].map(i => parseInt(getComputedStyle(el).getPropertyValue(`--sticky-left-${i}`), 10))"
    )
    assert offsets[0] > 0 and offsets[1] > offsets[0] and offsets[2] > offsets[1], offsets
    wrap.evaluate("el => el.scrollLeft = 220")
    find(".overview-table-wrap.is-scrolled-x").wait_for()
    wrap.evaluate("el => el.scrollLeft = 0")
    page.keyboard.press("Escape")
    assert find("#scatter-card").is_visible()
    find("[data-panel-expand=chart]").click()
    assert not find("#results-panel").is_visible()
    find("[data-panel-expand=chart]").click()
    assert find("#results-panel").is_visible()

    # Shared selection across table, search picker, dock
    second = names.nth(1).inner_text()
    names.first.click()
    assert find(".compare-dock").is_visible()
    find("#picker-search").fill(second)
    find(".picker-option:not(.is-picked)").first.click()
    assert find("[data-dock-remove]").count() == 2
    assert find("#picker-count-badge").inner_text().strip() == "2/6"
    find("#picker-search").press("Tab")

    # Capture invariant Command Bar coordinates before compacting
    exp_cmd = page.evaluate("""() => {
      const cmd = document.querySelector('.rail-cmd-row').getBoundingClientRect();
      const h = document.querySelector('.rail-horizon').getBoundingClientRect();
      const s = document.querySelector('.picker-search-wrap').getBoundingClientRect();
      return { cmdH: cmd.height, hLeft: h.left, sRight: s.right };
    }""")

    # Scroll into By Gameweek: drawer glides shut, 4 muted default pills shown, 0px Horizon/Search jump
    find("[data-wtab=by-gw]").click()
    find(".matrix-wrap").evaluate("node => node.scrollTop = 180")
    page.evaluate("window.scrollTo(0, 260)")
    find(".control-card.compact").wait_for()
    cmp_cmd = page.evaluate("""() => {
      const cmd = document.querySelector('.rail-cmd-row').getBoundingClientRect();
      const h = document.querySelector('.rail-horizon').getBoundingClientRect();
      const s = document.querySelector('.picker-search-wrap').getBoundingClientRect();
      const wsTop = document.querySelector('#workspace-card').getBoundingClientRect().top;
      return { cmdH: cmd.height, hLeft: h.left, sRight: s.right, wsTop };
    }""")
    assert abs(cmp_cmd["cmdH"] - exp_cmd["cmdH"]) <= 2, (exp_cmd, cmp_cmd)
    assert abs(cmp_cmd["hLeft"] - exp_cmd["hLeft"]) <= 2, (exp_cmd, cmp_cmd)
    assert abs(cmp_cmd["sRight"] - exp_cmd["sRight"]) <= 2, (exp_cmd, cmp_cmd)
    assert not find("#position").is_visible()
    chips_text = find("#filter-chips").inner_text()
    for expected in ("All pos", "All clubs", "Any £m", "Any xMins"):
        assert expected in chips_text, chips_text
    assert "Hide unavail" not in chips_text

    # By Gameweek Player header stays strictly under compact bar
    hit_inside_rail = page.evaluate("""() => {
      const card = document.querySelector('.rail-cmd-row');
      const r = card.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + 80, r.top + r.height / 2);
      return Boolean(hit && card.contains(hit));
    }""")
    assert hit_inside_rail

    # Mouse hover smoothly drops drawer over #workspace-card with ZERO layout shift
    pill_box = find("#compact-metric-pill").bounding_box()
    assert pill_box is not None
    page.mouse.move(pill_box["x"] + pill_box["width"] / 2, pill_box["y"] + pill_box["height"] / 2)
    find(".control-card[data-drawer-open=true]").wait_for()
    assert find("#position").is_visible()
    ws_top_open = page.evaluate("document.querySelector('#workspace-card').getBoundingClientRect().top")
    assert abs(ws_top_open - cmp_cmd["wsTop"]) <= 2, (cmp_cmd["wsTop"], ws_top_open)

    # Moving pointer away collapses drawer back to compact
    page.mouse.move(700, 620)
    find(".control-card.compact").wait_for()

    # Clicking Position pill opens drawer AND focuses #position; Escape collapses drawer
    find("#filter-chips [data-focus-filter=position]").click()
    find("#position").wait_for(state="visible")
    assert page.evaluate("document.activeElement?.id") == "position"
    find("#position").select_option("M")
    page.keyboard.press("Escape")
    find(".control-card.compact").wait_for()
    assert "MID" in find("#filter-chips").inner_text()

    # Clicking x clears active filter in place WITHOUT opening drawer
    find("#filter-chips [data-reset=position]").click()
    assert find("#position").input_value() == ""
    assert find(".control-card.compact").is_visible()
    assert "All pos" in find("#filter-chips").inner_text()

    # Click metric pill to pin drawer; clicking below collapses it back to compact
    find("#compact-metric-pill").click()
    find("[data-smetric=custom]").wait_for(state="visible")
    find("#workspace-body .matrix-wrap").click(position={"x": 400, "y": 240})
    find(".control-card.compact").wait_for()

    # Back to Overview top & verify decoupled metric sync
    page.evaluate("window.scrollTo(0, 0)")
    find("[data-wtab=overview]").click()
    find(".control-card[data-drawer-open=true]").wait_for()
    assert find("[data-preset=reality]").evaluate("b => b.classList.contains('active')")
    find("[data-smetric=attack]").click()
    assert find("[data-preset=reality]").evaluate("b => b.classList.contains('active')")
    find("[data-smetric=custom]").click()
    find("[data-scomp=xpGoals]").click()
    assert find("[data-preset=reality]").evaluate("b => b.classList.contains('active')")
    assert "Custom xP" in find("#workspace-body thead").inner_text()
    find("[data-sort=price]").click()
    assert find("[data-sort=price]").evaluate("b => b.classList.contains('is-sorted')")

    # Unconditional 6-player selection cap and alert
    for _ in range(4):
        find("[data-toggle-pick]:not(.is-selected)").first.click()
    assert find("[data-dock-remove]").count() == 6
    assert find("#picker-count-badge").inner_text().strip() == "6/6"
    find("[data-toggle-pick]:not(.is-selected)").first.click()
    assert find("[role=alert]").first.is_visible()
    find("[data-dock-go]").click()
    assert find("[data-dock-go]").inner_text().startswith("Back")
    find("[data-dock-go]").click()

    # Multi-device zero-overflow & alignment checks
    for vw, vh in ((1150, 860), (1024, 768), (768, 1024)):
        page.set_viewport_size({"width": vw, "height": vh})
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(120)
        ov = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert ov <= 1, (vw, ov)
        cmd_h = page.evaluate("document.querySelector('.rail-cmd-row').getBoundingClientRect().height")
        assert cmd_h <= 52, (vw, cmd_h)

    # Confirm iPad portrait (768px) syncs sticky rail top to 45px mobile chrome
    page.set_viewport_size({"width": 768, "height": 1024})
    rail_top_css = page.evaluate("getComputedStyle(document.querySelector('.control-card')).top")
    assert rail_top_css == "45px", rail_top_css

    # Phone viewports (390px iPhone, 360px compact Android): zero overflow, bottom sheet, slim sticky bar
    for vw, vh in ((390, 844), (360, 780)):
        page.set_viewport_size({"width": vw, "height": vh})
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(100)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), vw
    page.set_viewport_size({"width": 390, "height": 844})
    assert find("#mobile-filter-bar").is_visible()
    find("#mobile-filter-open").click()
    find("#filter-panel.sheet-open").wait_for()
    sheet_visible = page.evaluate("""() => {
      const r = document.querySelector('#filter-panel.sheet-open').getBoundingClientRect();
      return r.top < window.innerHeight && r.bottom <= window.innerHeight + 2 && r.height > 120;
    }""")
    assert sheet_visible
    find("#sheet-done").click()
    assert find("#filter-panel.sheet-open").count() == 0
    page.evaluate("window.scrollTo(0, 500)")
    find("#mobile-sticky-bar:not([hidden])").wait_for()
    assert find("[data-dock-go]").is_visible()
    assert not errors, errors
    browser.close()
