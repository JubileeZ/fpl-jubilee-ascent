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
    browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
    page = browser.new_page(viewport={"width": 1440, "height": 940}, reduced_motion="reduce")
    page.set_default_timeout(12000)
    page.route("**/*", serve)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.goto("http://explorer.test/#explorer")
    find = page.locator
    names = find("#workspace-body [data-player]")
    names.first.wait_for()
    second = names.nth(1).inner_text()
    names.first.click()
    assert find(".compare-dock").is_visible()
    find("#picker-search").fill(second)
    find(".picker-option:not(.is-picked)").first.click()
    assert find("[data-dock-remove]").count() == 2
    find("#picker-search").press("Tab")
    find("[data-layout=table]").click()
    assert not find("#scatter-card").is_visible()
    find("[data-layout=chart]").click()
    assert not names.first.is_visible()
    find("[data-layout=split]").click()
    find("[data-wtab=by-gw]").click()
    find(".matrix-wrap").evaluate("node => node.scrollTop = 160")
    find(".control-card.compact").wait_for()
    find("[data-toggle-pick]:not(.is-selected)").nth(6).click()
    assert find(".matrix-wrap").evaluate("node => node.scrollTop > 0")
    find("[data-wtab=overview]").click()
    for _ in range(4):
        find("[data-toggle-pick]:not(.is-selected)").first.click()
    assert find("[data-dock-remove]").count() == 6
    assert find("[role=alert]").first.is_visible()
    find("[data-dock-go]").click()
    assert find("[data-dock-go]").inner_text().startswith("Back")
    find("[data-dock-go]").click()
    if find("#expand-controls").is_visible():
        find("#expand-controls").click()
    find("[data-smetric=custom]").click()
    find("[data-scomp=xpGoals]").click()
    assert "Custom xP" in find("#workspace-body thead").inner_text()
    find("[data-sort=price]").click()
    assert find("[data-sort=price]").evaluate("b => b.classList.contains('is-sorted')")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert find("[data-dock-go]").is_visible()
    assert not errors, errors
    browser.close()
