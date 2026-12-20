import assert from "node:assert/strict";
import test from "node:test";
import { table } from "../dashboard_site/public/table.js";

test("league standings render both the selected entry and ordinary rivals", () => {
  const html = table(["Entry", "Overlay"], [
    { cls: "highlight-row", cells: ["My entry", "<small>You</small>"] },
    { cls: "", cells: ["Rival entry", "<button>Compare</button>"] },
    ["Another entry", "—"],
  ]);
  assert.match(html, /<tr class="highlight-row"><td>My entry<\/td><td><small>You<\/small>/);
  assert.match(html, /<tr><td>Rival entry<\/td><td><button>Compare<\/button>/);
  assert.match(html, /<tr><td>Another entry<\/td><td>—/);
});
