// Tests of SynopticPage in headless Chrome. They are skipped without Chrome.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

import { Chrome, chromePath } from "./chrome.mts";

const here = dirname(fileURLToPath(import.meta.url));
const LOKI = readFileSync(join(here, "../../../loki/gui/synoptic.svg"), "utf8");
const skip = chromePath() === null ? "no Chrome" : false;

const LAYERED = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100"
  xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">
 <g inkscape:groupmode="layer" inkscape:label="main" id="main">
  <g id="cave"><desc>section=cave Sample cave</desc>
   <rect id="pump" x="10" y="10" width="40" height="40"><desc>model=pump</desc></rect>
   <g id="outer"><desc>model=stand</desc>
    <rect id="inner" x="60" y="10" width="20" height="20"><desc>model=valve</desc></rect>
   </g>
  </g>
  <g inkscape:groupmode="layer" inkscape:label="cryo" id="cryo">
   <text id="cryostat" x="200" y="40"><tspan>-</tspan><desc>model=cryo_t/value</desc></text>
  </g>
 </g>
</svg>`;

let chrome: Chrome;

before(async () => {
  if (skip) return;
  chrome = await Chrome.open(1200, 700);
});

after(async () => {
  if (chrome) await chrome.close();
});

/** Load `svg` in a new window.page that collects its events in window.sent. */
async function open(svg: string): Promise<void> {
  await chrome.eval(`(() => {
    const root = document.getElementById("view");
    root.replaceChildren();
    window.sent = [];
    window.page = new SynopticPage(root, (e) => window.sent.push(e));
    page.receive({ load: { svg: ${JSON.stringify(svg)}, animationMs: 0, palette: { warn: "#e65100" } } });
    return true;
  })()`);
}

test("messages from the host", { skip }, async () => {
  await open(LAYERED);
  const r = await chrome.eval(`(() => {
    const errors = [];
    const log = console.error;
    console.error = (m) => errors.push(m);
    page.receive({ run: [
      ["setState", "pump", "error"],
      ["destroy"], // not in CALLS
      ["setText", "cryo_t/value", "4.2 K"],
    ] });
    console.error = log;
    const s = page.synoptic;
    return {
      pump: s.core.states.get("pump"),
      palette: [s.core.palette.warn, s.core.palette.error],
      cryo: s.core.look("cryostat").text,
      errors,
      tiles: [...page.root.querySelectorAll("[data-area]")].map((t) => t.textContent),
    };
  })()`);
  assert.equal(r.pump, "error");
  assert.deepEqual(r.palette, ["#e65100", "#d32f2f"], "the host colour and the default colour");
  assert.equal(r.cryo, "4.2 K", "the call after a bad one still ran");
  assert.deepEqual(r.errors, ["synoptic: destroy: Error: not a call"]);
  assert.match(r.tiles[0], /^Sample cave/);
});

test("user events go to the host", { skip }, async () => {
  await open(LAYERED);
  const sent = await chrome.eval(`(() => {
    const s = page.synoptic;
    const [x, y, w, h] = s.core.byId.get("pump").bounds;
    const [px, py] = s.toScreen([x + w / 2, y + h / 2]);
    const r = s.svg.getBoundingClientRect();
    const at = { clientX: r.left + px, clientY: r.top + py, bubbles: true, pointerId: 1 };
    const fire = (type, button) => s.svg.dispatchEvent(new PointerEvent(type, { ...at, button, buttons: type === "pointerup" ? 0 : 1 << button }));
    fire("pointermove", 0);
    fire("pointerdown", 0); fire("pointerup", 0);
    fire("pointerdown", 2); fire("pointerup", 2);
    return window.sent.filter((e) => e.event !== "warnings");
  })()`);
  assert.deepEqual(sent.map((e: any) => [e.event, e.model]), [
    ["hover", "pump"],
    ["activate", "pump"],
    ["menu", "pump"],
  ]);
  assert.ok(sent[2].x > 0 && sent[2].y > 0);
});

test("an annotated element inside another is ignored", { skip }, async () => {
  await open(LAYERED);
  const models = await chrome.eval(`page.synoptic.core.models`);
  assert.deepEqual(models, ["cryo_t/value", "pump", "stand"]);
});

test("the find box", { skip }, async () => {
  await open(LOKI);
  const r = await chrome.eval(`(() => {
    const find = (text) => {
      const box = page.root.querySelector("input[type=search]");
      box.value = text;
      box.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      return { value: box.value, note: box.title, fitted: page.synoptic.fitted };
    };
    return { found: find("carriage"), missing: find("nosuchthing") };
  })()`);
  assert.equal(r.found.value, "detector_carriage");
  assert.equal(r.found.fitted, false, "it zoomed");
  assert.equal(r.missing.note, "No device called or containing “nosuchthing” here");
});

test("the layers menu", { skip }, async () => {
  await open(LAYERED);
  const r = await chrome.eval(`(() => {
    const button = [...page.root.querySelectorAll("button")].find((b) => b.textContent.startsWith("Layers"));
    button.click();
    const box = page.root.querySelector("input[data-layer=cryo]");
    box.checked = false;
    box.dispatchEvent(new Event("change"));
    const box2 = page.root.querySelector("input[type=search]");
    box2.value = "cryo_t";
    box2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    return {
      label: button.textContent,
      shown: getComputedStyle(document.getElementById("cryo")).display,
      note: box2.title,
    };
  })()`);
  assert.equal(r.label, "Layers (1 hidden)");
  assert.equal(r.shown, "none");
  assert.equal(r.note, "“cryo_t” is in a hidden layer: show it with Layers");
});

test("no layers button without layers", { skip }, async () => {
  await open(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">
    <rect id="r" width="5" height="5"><desc>model=r</desc></rect></svg>`);
  const shown = await chrome.eval(`(() => {
    const button = [...page.root.querySelectorAll("button")].find((b) => b.textContent.startsWith("Layers"));
    return button.parentElement.style.display;
  })()`);
  assert.equal(shown, "none");
});

test("a new drawing replaces the old one", { skip }, async () => {
  await open(LAYERED);
  const r = await chrome.eval(`(() => {
    page.receive({ load: { svg: ${JSON.stringify(LOKI)}, animationMs: 0 } });
    return page.synoptic.core.models.includes("pump");
  })()`);
  assert.equal(r, false);
});

// By the conventions of svgsynoptic, a "symbols" layer holds clone originals
// and is never drawn. A layer hidden in the drawing starts hidden.
const SYMBOLS = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100"
  xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" xmlns:xlink="http://www.w3.org/1999/xlink">
 <g inkscape:groupmode="layer" inkscape:label="symbols" id="symbols">
  <rect id="pump_master" width="20" height="20"><desc>model=master</desc></rect>
 </g>
 <g inkscape:groupmode="layer" inkscape:label="main" id="main">
  <use id="pump" xlink:href="#pump_master" x="10" y="10"><desc>model=pump</desc></use>
  <g inkscape:groupmode="layer" inkscape:label="notes" id="notes" style="display:none">
   <rect id="memo" x="100" y="10" width="20" height="20"><desc>model=memo</desc></rect>
  </g>
  <g inkscape:groupmode="layer" inkscape:label="vacuum" id="vacuum">
   <rect id="gauge" x="200" y="10" width="20" height="20"><desc>model=gauge</desc></rect>
  </g>
 </g>
</svg>`;

test("the symbols layer and hidden layers", { skip }, async () => {
  await open(SYMBOLS);
  const r = await chrome.eval(`(() => {
    const s = page.synoptic;
    const shown = (id) => getComputedStyle(document.getElementById(id)).display !== "none";
    return {
      models: s.core.models,
      symbols: shown("symbols"),
      notes: shown("notes"),
      vacuum: shown("vacuum"),
      menu: s.layers.toggleable().map(([id]) => id),
      button: [...page.root.querySelectorAll("button")].find((b) => b.textContent.startsWith("Layers")).textContent,
      pump: s.core.byId.get("pump").bounds[2] > 0,
    };
  })()`);
  assert.deepEqual(r.models, ["gauge", "memo", "pump"]);
  assert.equal(r.symbols, false);
  assert.equal(r.notes, false, "hidden as drawn");
  assert.equal(r.vacuum, true);
  assert.deepEqual(r.menu, ["notes", "vacuum"]);
  assert.equal(r.button, "Layers (1 hidden)");
  assert.ok(r.pump, "a clone of a symbol is drawn");
});

test("a shown tooltip follows changes", { skip }, async () => {
  await open(LAYERED);
  const r = await chrome.eval(`(() => {
    const s = page.synoptic;
    page.receive({ run: [["setTooltip", "pump", "<b>OK</b>"]] });
    const [x, y, w, h] = s.core.byId.get("pump").bounds;
    const [px, py] = s.toScreen([x + w / 2, y + h / 2]);
    const box = s.svg.getBoundingClientRect();
    s.svg.dispatchEvent(new PointerEvent("pointermove", { clientX: box.left + px, clientY: box.top + py, bubbles: true }));
    const tip = [...page.root.querySelectorAll("div")].find((d) => d.innerHTML === "<b>OK</b>");
    page.receive({ run: [["setTooltip", "pump", "<b>Fault: limit</b>"]] });
    return { found: Boolean(tip), now: tip && tip.innerHTML };
  })()`);
  assert.ok(r.found);
  assert.equal(r.now, "<b>Fault: limit</b>");
});

test("load warnings go to the host", { skip }, async () => {
  await open(LAYERED); // LAYERED draws the cryostat outside the cave
  const sent = await chrome.eval(`window.sent.filter((e) => e.event === "warnings")`);
  assert.deepEqual(sent, [
    { event: "warnings", warnings: ["model=cryo_t/value is drawn in no area (section): its faults are not counted"] },
  ]);
});

test("one layout for a message of many calls", { skip }, async () => {
  await open(LOKI);
  await chrome.send("Performance.enable");
  const layouts = async () => {
    const r = await chrome.send("Performance.getMetrics");
    return (r.result ?? r).metrics.find((m: any) => m.name === "LayoutCount").value as number;
  };
  // Send states, values, positions and a setups listing for every model,
  // like the panel does after it connects.
  await chrome.eval(`(() => {
    page.synoptic.zoomToSection("tank", false);
    window.calls = (n) => {
      const s = page.synoptic, ms = [...s.core.byModel.keys(), ...s.core.byTrack.keys()];
      const region = [...s.regions.keys()][0];
      return [
        ...(region ? [["setSetupBlocks", region, [["J", [["j_t/value", "T"]]]]]] : []),
        ...ms.map((m, k) => ["setState", m, (k + n) % 3 ? "warn" : null]),
        ...ms.map((m, k) => ["setText", m, String(k * n)]),
        ...ms.map((m, k) => ["setPosition", m, k * n]),
        ["setText", "j_t/value", String(n)],
      ];
    };
    page.receive({ run: calls(1) }); // only the second message is counted
    return true;
  })()`);
  const before = await layouts();
  await chrome.eval(`(page.receive({ run: calls(2) }), true)`);
  const forced = (await layouts()) - before;
  // The measuring at the end needs one layout, and a few frames may fall
  // between the two counts.
  assert.ok(forced <= 4, `${forced} layouts for one message`);
});

test("changed texts are measured after the next frame", { skip }, async () => {
  await open(LOKI);
  const r = await chrome.eval(`(async () => {
    const s = page.synoptic, m = "bwc1_speed/value", i = s.core.byModel.get(m).find((j) => s.core.byId.get(j).isText);
    page.receive({ run: [["setText", m, "1"], ["setState", m, "warn"]] });
    await new Promise((ok) => requestAnimationFrame(() => setTimeout(ok, 20)));
    const short = s.bounds.get(i)[2];
    page.receive({ run: [["setText", m, "123456789012345 Hz"]] });
    const before = s.bounds.get(i)[2];
    await new Promise((ok) => requestAnimationFrame(() => setTimeout(ok, 20)));
    return { short, before, after: s.bounds.get(i)[2], measured: s.measure(s.byId.get(i).el)[2] };
  })()`);
  assert.equal(r.before, r.short, "not measured within the message");
  assert.ok(r.after > r.short + 20, `${r.after} after the frame, ${r.short} before`);
  assert.ok(Math.abs(r.after - r.measured) < 1e-6);
});
