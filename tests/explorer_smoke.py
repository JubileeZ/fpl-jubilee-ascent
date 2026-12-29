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

    # Desktop filters always visible; no obsolete chevron or metric select dropdowns
    assert find("#filter-panel").is_visible()
    assert not find(".filter-toggle").is_visible()
    assert find("#expand-controls").count() == 0
    assert find(".compact-metric").count() == 0

    # Draggable split handle + keyboard resize + double-click reset + symmetric expand/restore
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

    find("[data-panel-expand=table]").click()
    assert not find("#scatter-card").is_visible()
    assert not handle.is_visible()
    page.keyboard.press("Escape")
    assert find("#scatter-card").is_visible()
    assert handle.is_visible()
    find("[data-panel-expand=chart]").click()
    assert not find("#results-panel").is_visible()
    find("[data-panel-expand=chart]").click()
    assert find("#results-panel").is_visible()

    # Five wrapping compact-pill presets with zero horizontal scrollbar
    presets = find("#preset-seg button")
    assert presets.count() == 5
    preset_labels = [presets.nth(i).inner_text().strip() for i in range(5)]
    assert preset_labels == [
        "Summary",
        "Reality Check",
        "All Components",
        "Underlying Attack",
        "Underlying Defence",
    ]
    assert find("#preset-seg").evaluate("el => el.scrollWidth <= el.clientWidth + 1")

    # Four frozen identity columns with measured offsets and horizontal scroll shadow state
    wrap = find(".overview-table-wrap")
    sticky_positions = wrap.locator("thead th").evaluate_all(
        "ths => ths.slice(0, 4).map(th => getComputedStyle(th).position)"
    )
    assert sticky_positions == ["sticky", "sticky", "sticky", "sticky"]
    offsets = wrap.evaluate(
        "el => [1,2,3].map(i => parseInt(getComputedStyle(el).getPropertyValue(`--sticky-left-${i}`), 10))"
    )
    assert offsets[0] > 0 and offsets[1] > offsets[0] and offsets[2] > offsets[1], offsets
    find("[data-preset=reality]").click()
    wrap = find(".overview-table-wrap")
    wrap.evaluate("el => el.scrollLeft = 180")
    assert wrap.evaluate("el => el.scrollLeft > 4"), wrap.evaluate("el => ({sl: el.scrollLeft, sw: el.scrollWidth, cw: el.clientWidth})")
    find(".overview-table-wrap.is-scrolled-x").wait_for()
    wrap.evaluate("el => el.scrollLeft = 0")

    # Shared selection across table, search picker, dock
    second = names.nth(1).inner_text()
    names.first.click()
    assert find(".compare-dock").is_visible()
    find("#picker-search").fill(second)
    find(".picker-option:not(.is-picked)").first.click()
    assert find("[data-dock-remove]").count() == 2
    find("#picker-search").press("Tab")

    # Active filter chips stay hidden when expanded on desktop, show in compact mode
    find("#position").select_option("M")
    assert not find("#filter-chips").is_visible()

    # Compact on scroll shows active metric pill + active filter chips; hover expands
    find("[data-wtab=by-gw]").click()
    find(".matrix-wrap").evaluate("node => node.scrollTop = 160")
    find(".control-card.compact").wait_for()
    assert find("#compact-metric-pill").is_visible()
    assert find("#filter-chips").is_visible()
    assert "MID" in find("#filter-chips").inner_text()
    find("[data-toggle-pick]:not(.is-selected)").nth(6).click()
    assert find(".matrix-wrap").evaluate("node => node.scrollTop > 0")

    # Click filter chip directly in compact bar, then hover metric pill to expand full rail
    find("#filter-chips [data-reset=position]").click()
    assert find("#position").input_value() == ""
    assert find(".control-card.compact").is_visible()
    pill_box = find("#compact-metric-pill").bounding_box()
    assert pill_box is not None
    page.mouse.move(pill_box["x"] + pill_box["width"] / 2, pill_box["y"] + pill_box["height"] / 2)
    find("[data-smetric=custom]").wait_for(state="visible")
    find("[data-wtab=overview]").click()

    # Decoupled Shared Metric leaves active table preset unchanged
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
    find("[data-toggle-pick]:not(.is-selected)").first.click()
    assert find("[role=alert]").first.is_visible()
    find("[data-dock-go]").click()
    assert find("[data-dock-go]").inner_text().startswith("Back")
    find("[data-dock-go]").click()

    # Mobile overflow check and single-column sticky fallback below 720px
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    mobile_sticky = find(".overview-table-wrap thead th").evaluate_all(
        "ths => ths.slice(0, 4).map(th => getComputedStyle(th).position)"
    )
    assert mobile_sticky == ["sticky", "static", "static", "static"], mobile_sticky
    assert find("[data-dock-go]").is_visible()
    assert not errors, errors
    browser.close()
