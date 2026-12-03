/**
 * Render a drawing to a PNG in headless Chrome:
 *
 *   node render.mts DRAWING.svg SCENARIO.json OUT.png [WIDTH HEIGHT]
 *
 * The scenario is a list of calls on BrowserSynoptic, such as
 * [["setState", model, state], ["setText", model, text], ["zoomBy", 2]].
 * Use it to look at a drawing with made up states or to compare a change.
 */
import { readFileSync, writeFileSync } from "node:fs";

import { Chrome } from "./chrome.mts";

const [svg, scenario, out, w = "1446", h = "800"] = process.argv.slice(2);
const chrome = await Chrome.open(Number(w), Number(h));
try {
  await chrome.eval(`(() => {
    const view = document.getElementById("view");
    window.s = new BrowserSynoptic(view, ${JSON.stringify(readFileSync(svg, "utf8"))}, { animationMs: 0 });
    for (const [name, ...args] of ${readFileSync(scenario, "utf8")}) s[name](...args);
    return true;
  })()`);
  writeFileSync(out, await chrome.screenshot());
} finally {
  await chrome.close();
}
