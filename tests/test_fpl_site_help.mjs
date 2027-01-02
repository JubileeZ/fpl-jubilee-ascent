import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import {
  HELP_TOPICS,
  helpButton,
  renderHelpDialogHtml,
} from "../dashboard_site/public/help.js";

const EXPECTED_TOPICS = [
  "matchup-matrix",
  "club-xg-scatter",
  "club-details",
  "explorer-projections",
  "explorer-chart",
  "explorer-reality-check",
  "dream-team",
  "my-season-chips",
];

test("HELP_TOPICS covers all 8 contextual sections with complete formulas and no dev jargon", () => {
  assert.deepEqual(Object.keys(HELP_TOPICS).sort(), [...EXPECTED_TOPICS].sort());
  for (const id of EXPECTED_TOPICS) {
    const html = renderHelpDialogHtml(id, {
      model: "glm_def_l10_sup_k8",
      leagueXg: 1.42,
      leagueXgc: 1.38,
    });
    assert.ok(html.length > 300, `Topic ${id} should be detailed`);
    assert.match(html, /help-dialog-title/);
    assert.match(html, /help-summary/);
    assert.match(html, /help-section/);
    assert.doesNotMatch(html, /\bADR\s+\d{4}\b/i, `Topic ${id} should not leak ADR numbers`);
    assert.doesNotMatch(html, /candidate[_ ]ledger|dead lever/i, `Topic ${id} should not leak ledger jargon`);
    assert.doesNotMatch(html, /\bstyle=/i, `Topic ${id} must not use inline styles under CSP`);
    assert.doesNotMatch(html, /\bonclick=/i, `Topic ${id} must not use inline event handlers under CSP`);
  }
});

test("topic content includes key formulas for stats modelers", () => {
  assert.match(renderHelpDialogHtml("matchup-matrix", { leagueXg: 1.41, leagueXgc: 1.39 }), /last k = 10/);
  assert.match(renderHelpDialogHtml("matchup-matrix", { leagueXg: 1.41, leagueXgc: 1.39 }), /min\(0\.50, n_venue \/ 6\)/);
  assert.match(renderHelpDialogHtml("matchup-matrix", { leagueXg: 1.41, leagueXgc: 1.39 }), /1\.41/);
  assert.match(renderHelpDialogHtml("matchup-matrix", { leagueXg: 1.41, leagueXgc: 1.39 }), /1\.39/);
  assert.match(renderHelpDialogHtml("matchup-matrix"), /Modified FDR = Official FPL Difficulty - 0\.25/);
  assert.match(renderHelpDialogHtml("club-xg-scatter"), /0\.4–2\.6/);
  assert.match(renderHelpDialogHtml("club-xg-scatter"), /Shift/i);
  assert.match(renderHelpDialogHtml("club-xg-scatter"), /Last 6/);
  assert.match(renderHelpDialogHtml("club-xg-scatter"), /Better Defence/);
  assert.match(renderHelpDialogHtml("club-xg-scatter"), /&lt; 6/);
  assert.match(renderHelpDialogHtml("club-xg-scatter"), /unshrunk/i);
  assert.match(renderHelpDialogHtml("club-details"), /departed\/transferred-out players/);
  assert.match(renderHelpDialogHtml("club-details"), /≥ 60 minutes/);
  assert.match(renderHelpDialogHtml("explorer-projections", { model: "glm_def_l10_sup_k8" }), /glm_def_l10_sup_k8/);
  assert.match(renderHelpDialogHtml("explorer-projections"), /n_min \/ \(n_min \+ 8\)/);
  assert.match(renderHelpDialogHtml("explorer-projections"), /Total xP/);
  assert.match(renderHelpDialogHtml("explorer-chart"), /Official FPL Ownership/);
  assert.match(renderHelpDialogHtml("explorer-chart"), /independent.*budget/i);
  assert.match(renderHelpDialogHtml("explorer-reality-check"), /10 CBIT/);
  assert.match(renderHelpDialogHtml("explorer-reality-check"), /12 CBIRT/);
  assert.match(renderHelpDialogHtml("dream-team", { model: "glm_def_l10_sup_k8" }), /£100\.0m/);
  assert.match(renderHelpDialogHtml("dream-team", { model: "glm_def_l10_sup_k8" }), /Launch Price/i);
  assert.match(renderHelpDialogHtml("dream-team", { model: "glm_def_l10_sup_k8" }), /£102m.*£104m.*£106m.*Uncapped/);
  assert.match(renderHelpDialogHtml("dream-team", { model: "glm_def_l10_sup_k8" }), /glm_def_l10_sup_k8/);
  assert.match(renderHelpDialogHtml("my-season-chips"), /Chip Swing/);
  assert.match(renderHelpDialogHtml("my-season-chips"), /event_transfers_cost/);
});

test("renderHelpDialogHtml escapes interpolated context values safely", () => {
  const html = renderHelpDialogHtml("explorer-projections", {
    model: "<script>alert(1)</script>",
  });
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.equal(renderHelpDialogHtml("nonexistent-topic"), "");
});

test("helpButton renders accessible trigger markup", () => {
  const html = helpButton("matchup-matrix", 'Matchup "Rating"');
  assert.match(html, /type="button"/);
  assert.match(html, /class="help-btn"/);
  assert.match(html, /data-help="matchup-matrix"/);
  assert.match(html, /aria-label="How Matchup &quot;Rating&quot; is calculated"/);
  assert.match(html, />\?<\/button>/);
});

test("every help topic referenced in app.js exists in HELP_TOPICS", async () => {
  const appJs = await readFile(new URL("../dashboard_site/public/app.js", import.meta.url), "utf8");
  const refs = [
    ...appJs.matchAll(/helpButton\(\s*["']([^"']+)["']/g),
    ...appJs.matchAll(/data-help=["']([^"']+)["']/g),
  ].map((m) => m[1]);
  assert.ok(refs.length >= 8, `Expected at least 8 help references in app.js, found ${refs.length}`);
  for (const id of refs) {
    assert.ok(Object.hasOwn(HELP_TOPICS, id), `app.js references unknown help topic "${id}"`);
  }
  assert.deepEqual([...new Set(refs)].sort(), [...EXPECTED_TOPICS].sort());
});
