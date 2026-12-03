// Tests of BrowserSynoptic in headless Chrome. They are skipped without Chrome.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

import { Chrome, chromePath } from "./chrome.mts";

const here = dirname(fileURLToPath(import.meta.url));
const ROOT = join(here, "../../../..");
const LOKI = readFileSync(join(ROOT, "nicos_ess/loki/gui/synoptic.svg"), "utf8");
const skip = chromePath() === null ? "no Chrome" : false;

let chrome: Chrome;

before(async () => {
  if (skip) return;
  chrome = await Chrome.open(1446, 800);
});

after(async () => {
  if (chrome) await chrome.close();
});

async function load(): Promise<void> {
  await chrome.eval(`(() => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    window.s = new BrowserSynoptic(view, ${JSON.stringify(LOKI)}, { animationMs: 0 });
    return true;
  })()`);
}

test("every device lies in an area", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const c = s.core;
    return {
      warnings: c.warnings,
      unplaced: c.models.filter((m) => c.byModel.has(m) && !c.areasOf(m).length),
      shapes: [...c.byId.values()].filter((e) => !e.hasText && e.bounds[2] > 0 && e.bounds[3] > 0).length,
      carriage: c.areasOf("detector_carriage/value").map((i) => c.byId.get(i).section),
    };
  })()`);
  assert.deepEqual(r.warnings, []);
  assert.deepEqual(r.unplaced, []);
  assert.ok(r.shapes > 50, `${r.shapes} shapes with bounds`);
  assert.deepEqual(r.carriage, ["tank"]);
});

test("states colour and mark the drawing", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    s.setState("bwc1_speed/value", "error");
    const disc = document.getElementById(s.core.groupShapes.get("bwc1")[0]);
    const marks = [...document.querySelectorAll("[data-mark]")].map((m) => m.dataset.mark);
    return { fill: getComputedStyle(disc).fill, disc: disc.id, marks, counts: s.core.areaCounts() };
  })()`);
  assert.equal(r.fill, "rgb(211, 47, 47)");
  assert.ok(r.marks.includes(r.disc), "the chopper's disc is marked");
  const bunker = r.counts.find((c: any[]) => c[0] === "bunker");
  assert.deepEqual(bunker[2], { error: 1 });
  const cleared = await chrome.eval(`(() => {
    s.setState("bwc1_speed/value", null);
    return [getComputedStyle(document.getElementById("${r.disc}")).fill, document.querySelectorAll("[data-mark]").length];
  })()`);
  assert.notEqual(cleared[0], "rgb(211, 47, 47)");
  assert.equal(cleared[1], 0);
});

test("values show as text", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    s.setText("bwc1_speed/value", "13.2 Hz");
    const shown = (e) => [...e.childNodes].filter((n) => n.nodeName !== "desc").map((n) => n.textContent).join("").trim();
    return s.core.byModel.get("bwc1_speed/value").map((i) => shown(document.getElementById(i)));
  })()`);
  assert.deepEqual(r, ["13.2 Hz", "13.2 Hz", "13.2 Hz"]);
});

test("zoom limits and zoom layers", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const out = { fit: s.zoomFactor() };
    const zoom = (n) => [...document.querySelectorAll("g")].filter((g) =>
      g.getAttributeNS("http://www.inkscape.org/namespaces/inkscape", "label") === "zoom" + n);
    out.level0 = zoom(0).every((g) => g.style.display === "") && zoom(1).every((g) => g.style.display === "none");
    s.zoomBy(2);
    out.two = s.zoomFactor();
    out.level1 = zoom(1).every((g) => g.style.display === "") && zoom(0).every((g) => g.style.display === "none");
    s.zoomBy(1e6);
    out.deepest = s.zoomFactor();
    s.zoomBy(1e-6);
    out.out = s.zoomFactor();
    out.outFitted = s.fitted;
    s.fit();
    out.back = s.zoomFactor();
    out.fitted = s.fitted;
    return out;
  })()`);
  assert.ok(Math.abs(r.fit - 1) < 1e-9, `fitted: ${r.fit}`);
  assert.ok(r.level0, "zoom0 layers at all of the drawing");
  assert.ok(Math.abs(r.two - 2) < 1e-9);
  assert.ok(r.level1, "zoom1 layers past the first step");
  // The deepest zoom step of LoKI is 60.
  assert.ok(Math.abs(r.deepest - 6000) < 1e-6, `100 x the deepest step: ${r.deepest}`);
  assert.ok(Math.abs(r.out - 0.1) < 1e-9 && !r.outFitted, `zoomed out: ${r.out}`);
  assert.ok(Math.abs(r.back - 1) < 1e-9 && r.fitted);
});

test("a click prefers a model over an area", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const disc = s.core.groupShapes.get("bwc1")[0];
    const [x, y, w, h] = s.core.byId.get(disc).bounds;
    const p = s.toScreen([x + w / 2, y + h / 2]);
    const area = s.core.sections[0];
    const [ax, ay] = s.core.byId.get(area).bounds;
    const q = s.toScreen([ax + 20, ay + 300]);
    const shown = () => s.tip.style.display === "block" ? s.tip.textContent : "";
    s.setHover(s.targetAt(p).model, p);
    const discTip = shown();
    s.setHover(s.targetAt(q).model, q);
    return { disc: s.targetAt(p), area: s.targetAt(q), section: area, discTip, areaTip: shown() };
  })()`);
  assert.equal(r.disc.model, "bwc1");
  assert.equal(r.area.model, null);
  assert.equal(r.area.id, r.section);
  assert.equal(r.discTip, "bwc1", "a device shows its tooltip on hover");
  assert.equal(r.areaTip, "", "an area shows none");
});

test("a moving part moves as far as the core says", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const id = s.core.byTrack.get("detector_carriage/value")[0];
    const el = document.getElementById(id);
    const svg = el.ownerSVGElement;
    const left = () => {
      const b = el.getBBox();
      return new DOMPoint(b.x, b.y).matrixTransform(svg.getScreenCTM().inverse().multiply(el.getScreenCTM())).x;
    };
    const before = left();
    s.setPosition("detector_carriage/value", 2510);
    return { moved: left() - before, offset: s.core.place(id).offset, rail: s.core.byId.get(id).rail };
  })()`);
  const [[x1], [x2]] = r.rail;
  assert.ok(Math.abs(r.offset[0] - (x2 - x1) * 0.5) < 1e-9, "half way along the rail");
  assert.ok(Math.abs(r.moved - r.offset[0]) < 1e-6, `drawn ${r.moved} along, the core says ${r.offset[0]}`);
});

test("a banner hides markers and counts", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    s.setState("bwc1_speed/value", "error");
    s.setBanner("Not connected to NICOS");
    return { marks: document.querySelectorAll("[data-mark]").length, counts: s.core.areaCounts().map((c) => c[2]) };
  })()`);
  assert.equal(r.marks, 0);
  assert.ok(r.counts.every((c: object) => Object.keys(c).length === 0));
});

test("Page Down steps through the areas", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const seen = [];
    for (let k = 0; k < 6; k++) { s.stepArea(1); seen.push(s.currentArea()); }
    return seen;
  })()`);
  assert.deepEqual(r, ["monolith", "bunker", "collimation", "cave", "tank", "monolith"]);
});

test("a hidden layer is noted", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const [id, label] = s.layers.toggleable()[0];
    s.setLayerVisible(id, false);
    const note = [...document.querySelectorAll("#view div")].find((d) => d.textContent.startsWith("Hidden:"));
    return { label, note: note && note.style.display !== "none" ? note.textContent : null };
  })()`);
  assert.equal(r.note, `Hidden: ${r.label}`);
});

test("showing a device zooms to it", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    return { shown: s.showDevice("bwc1", false), area: s.currentArea(), zoomed: s.zoomFactor() > 1 };
  })()`);
  assert.ok(r.shown && r.zoomed);
  assert.equal(r.area, "bunker");
});

// test_document.py reads the same drawing.
const UNNAMED = `<svg xmlns="http://www.w3.org/2000/svg"
 xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" viewBox="0 0 200 100">
 <g inkscape:groupmode="layer" inkscape:label="L"><desc>model=x</desc>
  <line id="r" x1="60" y1="50" x2="90" y2="50" style="stroke:#000"/>
  <rect x="5" y="5" width="190" height="90" style="fill:#eee"><desc>section=a  Spaced Title </desc></rect>
  <rect x="20" y="20" width="10" height="10"><desc>model=v
optional=true</desc></rect>
  <rect id="named" x="40" y="20" width="10" height="10"><desc>model=w</desc></rect>
  <rect x="60" y="45" width="10" height="10"><desc>track=r 0 10</desc></rect>
  <rect x="10" y="60" width="30" height="20" style="fill:#fff"><desc>setups=julabo_*</desc></rect>
 </g></svg>`;

test("unnamed elements get the ids of document.py", { skip }, async () => {
  const r = await chrome.eval(`(() => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    window.s = new BrowserSynoptic(view, ${JSON.stringify(UNNAMED)}, { animationMs: 0 });
    const c = s.core;
    return {
      ids: [...c.byId.keys()].sort(),
      title: c.byId.get("_note1").title,
      optional: [...c.optional],
      tracks: [...c.byTrack.keys()],
    };
  })()`);
  assert.deepEqual(r.ids, ["_note1", "_note2", "_note4", "_note5", "named"]);
  assert.equal(r.title, "Spaced Title");
  assert.deepEqual(r.optional, ["v"]);
  assert.deepEqual(r.tracks, [], "a track nothing moves is dropped");
});

test("destroy removes the listeners", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const old = s, seen = [];
    old.addEventListener("viewchanged", () => seen.push("old"));
    old.destroy();
    document.getElementById("view").replaceChildren();
    window.s = new BrowserSynoptic(document.getElementById("view"), ${JSON.stringify(LOKI)}, { animationMs: 0 });
    s.addEventListener("viewchanged", () => seen.push("new"));
    document.getElementById("view").dispatchEvent(new KeyboardEvent("keydown", { key: "PageDown" }));
    return seen;
  })()`);
  assert.ok(r.includes("new") && !r.includes("old"), JSON.stringify(r));
});

test("a drag released outside the drawing ends", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    s.zoomBy(4);
    const svg = s.svg, at = (x, y, buttons) => ({ clientX: x, clientY: y, buttons, button: 0, pointerId: 1, bubbles: true });
    svg.dispatchEvent(new PointerEvent("pointerdown", at(300, 300, 1)));
    svg.dispatchEvent(new PointerEvent("pointermove", at(340, 300, 1)));
    const dragged = [...s.center];
    svg.dispatchEvent(new PointerEvent("pointermove", at(400, 340, 0)));
    return { dragged, after: [...s.center] };
  })()`);
  assert.deepEqual(r.after, r.dragged, "no more panning once the button is up");
});

test("a cleared state restores the drawing's look", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const disc = document.getElementById(s.core.groupShapes.get("bwc1")[0]);
    const before = [getComputedStyle(disc).fill, getComputedStyle(disc).strokeDasharray];
    for (const state of ["error", "busy", "absent", "unknown", null]) s.setState("bwc1", state);
    return { before, after: [getComputedStyle(disc).fill, getComputedStyle(disc).strokeDasharray] };
  })()`);
  assert.deepEqual(r.after, r.before);
  assert.notEqual(r.before[0], "rgb(0, 0, 0)");
});

test("an empty setups region", { skip }, async () => {
  await load();
  const r = await chrome.eval(`[...document.querySelectorAll("text")].some((t) =>
    t.textContent === "Not known yet which of these setups NICOS runs")`);
  assert.ok(r);
});

test("the help overlay", { skip }, async () => {
  await load();
  const text = await chrome.eval(`(() => {
    s.toggleHelp();
    return [...document.querySelectorAll("#view div")].find((d) => d.textContent.startsWith("States")).textContent;
  })()`);
  for (const t of ["Fault: needs action", "No data", "Moving: dashed outline", "Page Down / Up", "F1 / Esc"]) {
    assert.ok(text.includes(t), t);
  }
});

test("zooming at a point keeps it under the pointer", { skip }, async () => {
  // A drawing lower than the view stays aligned to the top, so the disc
  // slides at first. Once the drawing fills the view, the point first
  // pointed at comes back under the pointer.
  await load();
  const r = await chrome.eval(`(() => {
    const disc = s.core.groupShapes.get("bwc1")[0];
    const [x, y, w, h] = s.core.byId.get(disc).bounds;
    const p = s.toScreen([x + w / 2, y + h / 2]);
    const onScreen = [], seen = [];
    for (let k = 0; k < 10; k++) {
      s.zoomBy(1.2, p);
      const q = s.toScreen([x + w / 2, y + h / 2]);
      onScreen.push(q[1] >= 0 && q[1] <= 800);
      seen.push(s.targetAt(p).model);
    }
    const q = s.toScreen([x + w / 2, y + h / 2]);
    return { onScreen, last: seen.slice(-3), moved: Math.hypot(q[0] - p[0], q[1] - p[1]) };
  })()`);
  assert.ok(r.onScreen.every(Boolean), "it never leaves the view");
  assert.deepEqual(r.last, ["bwc1", "bwc1", "bwc1"]);
  assert.ok(r.moved < 1, `the disc ends ${r.moved} px from the pointer`);
});

test("panning to another area makes it current", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    while (s.currentArea() !== "cave") s.stepArea(1);
    const view = document.getElementById("view");
    for (let k = 0; k < 12; k++) view.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    return s.currentArea();
  })()`);
  assert.equal(r, "tank");
});

test("panning at any zoom", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const view = document.getElementById("view"), svg = s.svg, out = {};
    s.stepArea(1);
    out.first = s.currentArea();
    view.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
    out.afterUp = s.currentArea();
    s.stepArea(1);
    out.next = s.currentArea();
    s.fit();
    const at = (x, y, buttons) => ({ clientX: x, clientY: y, buttons, button: 0, pointerId: 1, bubbles: true });
    svg.dispatchEvent(new PointerEvent("pointerdown", at(700, 200, 1)));
    svg.dispatchEvent(new PointerEvent("pointermove", at(1100, 200, 1)));
    svg.dispatchEvent(new PointerEvent("pointerup", at(1100, 200, 0)));
    out.afterDrag = s.currentArea();
    out.dragFitted = s.fitted;
    s.stepArea(1);
    out.fromAll = s.currentArea();
    out.select = getComputedStyle(svg).userSelect;
    return out;
  })()`);
  assert.deepEqual(
    [r.first, r.afterUp, r.next, r.afterDrag, r.dragFitted, r.fromAll, r.select],
    ["monolith", "monolith", "bunker", "bunker", false, "collimation", "none"],
  );
});

test("a fault on a detail is marked at the overview", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const model = "slit_set_1_left_blade/value";
    s.setState(model, "error");
    const ids = s.core.byModel.get(model);
    const marked = () => ids.filter((i) => document.querySelector('[data-mark="' + i + '"]')).length;
    const atOverview = marked();
    for (const [id] of s.layers.toggleable()) s.setLayerVisible(id, false);
    return [atOverview, marked()];
  })()`);
  assert.ok(r[0] >= 1, "marked at the overview");
  assert.equal(r[1], 0, "no marker with the layers switched off");
});

test("one marker per model at each zoom", { skip }, async () => {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"
   xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">
   <g inkscape:groupmode="layer" inkscape:label="main" id="main">
    <g inkscape:groupmode="layer" inkscape:label="zoom0" id="z0">
     <rect id="tab" x="10" y="10" width="8" height="5"><desc>model=lv/value</desc></rect>
    </g>
    <g inkscape:groupmode="layer" inkscape:label="zoom1" id="z1">
     <text id="t" x="50" y="20"><tspan>-</tspan><desc>model=lv/value</desc></text>
    </g>
   </g></svg>`;
  const r = await chrome.eval(`(() => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    window.s = new BrowserSynoptic(view, ${JSON.stringify(svg)}, { animationMs: 0 });
    const marked = () => [...document.querySelectorAll("[data-mark]")].map((m) => m.dataset.mark).sort();
    s.setState("lv/value", "error");
    const overview = marked();
    s.zoomBy(20);
    return [overview, marked()];
  })()`);
  assert.deepEqual(r, [["tab"], ["t"]]);
});

test("a view shrunk to a pixel keeps its zoom", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(async () => {
    const view = document.getElementById("view");
    const frame = () => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
    s.zoomToSection("cave", false);
    await frame();
    const before = [s.scale, ...s.center];
    view.style.width = "1px";
    view.style.height = "1px";
    await frame();
    const small = [s.scale, ...s.center, ...s.svg.getAttribute("viewBox").split(" ").map(Number)];
    view.style.width = "";
    view.style.height = "";
    await frame();
    return { before, small, after: [s.scale, ...s.center], area: s.currentArea() };
  })()`);
  assert.ok(r.small.every(Number.isFinite), `finite: ${r.small}`);
  assert.deepEqual(r.after, r.before);
  assert.equal(r.area, "cave");
});

test("an area tile takes a click during updates", { skip }, async () => {
  await load();
  const at = await chrome.eval(`(() => {
    const bar = new AreaBar(s);
    bar.element.id = "bar";
    bar.element.style.cssText += ";position:fixed;top:0;left:0;right:0;z-index:9";
    document.body.appendChild(bar.element);
    const r = bar.element.querySelector('[data-area="tank"]').getBoundingClientRect();
    return [r.x + r.width / 2, r.y + r.height / 2];
  })()`);
  const mouse = (type: string) =>
    chrome.send("Input.dispatchMouseEvent", { type, x: at[0], y: at[1], button: "left", clickCount: 1 });
  try {
    await mouse("mousePressed");
    // A zoom frame and a fault redraw the bar between the press and the release.
    await chrome.eval(`(() => { s.zoomBy(1.5); s.setState("bwc1_speed/value", "error"); return true; })()`);
    await mouse("mouseReleased");
    const r = await chrome.eval(`({ here: s.currentArea(), tiles: document.querySelectorAll("#bar [data-area]").length })`);
    assert.equal(r.here, "tank");
    assert.equal(r.tiles, 5);
  } finally {
    await chrome.eval(`(document.getElementById("bar").remove(), true)`);
  }
});

test("a zoom to an area is one smooth move", { skip }, async () => {
  // BIFROST is wider than the view, so the whole drawing leaves room below.
  // The first frames of a zoom to the bunker must not stick to the top edge.
  const BIFROST = readFileSync(join(ROOT, "nicos_ess/bifrost/gui/synoptic.svg"), "utf8");
  const frames = await chrome.eval(`(() => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    // Run the frames by hand at 60 Hz.
    const queue = [];
    let now = 0;
    const raf = window.requestAnimationFrame, cancelFrame = window.cancelAnimationFrame, clock = performance.now;
    window.requestAnimationFrame = (f) => queue.push(f);
    window.cancelAnimationFrame = () => { queue.length = 0; };
    performance.now = () => now;
    try {
      window.s = new BrowserSynoptic(view, ${JSON.stringify(BIFROST)}, { animationMs: 200 });
      const shot = () => ({
        box: s.svg.getAttribute("viewBox").split(" ").map(Number),
        hidden: [...s.svg.querySelectorAll("g")].filter((g) => g.style.display === "none").map((g) => g.id).join(),
      });
      const out = [shot()];
      s.zoomToSection("bunker");
      while (queue.length) {
        now += 1000 / 60;
        for (const f of queue.splice(0)) f(now);
        out.push(shot());
      }
      return out;
    } finally {
      window.requestAnimationFrame = raf;
      window.cancelAnimationFrame = cancelFrame;
      performance.now = clock;
    }
  })()`);
  const boxes = frames.map((f: any) => f.box);
  const last = boxes[boxes.length - 1];
  assert.ok(boxes.length > 5, `${boxes.length} frames`);
  assert.ok(last[1] - boxes[0][1] > 1, "the view ends lower than it starts");
  // Every frame on the way moves the top of the view towards the end.
  for (let i = 1; i < boxes.length - 1; i++) {
    assert.ok(boxes[i][1] > boxes[i - 1][1] + 1e-6, `frame ${i}: top ${boxes[i][1]} after ${boxes[i - 1][1]}`);
    assert.ok(boxes[i][1] <= last[1] + 1e-6, `frame ${i}: past the end`);
  }
  const changes = frames.map((f: any, i: number) => i > 0 && f.hidden !== frames[i - 1].hidden).flatMap((c: boolean, i: number) => (c ? [i] : []));
  assert.deepEqual(changes, [1], "the details change with the first frame only");
});

test("computed bounds of moving parts", { skip }, async () => {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200">
    <g transform="translate(20 10) scale(2)">
      <line id="rail" x1="10" y1="50" x2="110" y2="50" style="stroke:#999"/>
      <rect id="cart" x="5" y="40" width="10" height="20" style="fill:#ccc;stroke:#333;stroke-width:2"><desc>model=cart
track=rail 0 100</desc></rect>
      <circle id="pivot" cx="150" cy="50" r="2" style="fill:none"/>
      <rect id="arm" x="148" y="10" width="4" height="40" style="fill:#ccc"><desc>model=arm
turn=pivot 1</desc></rect>
    </g>
  </svg>`;
  const r = await chrome.eval(`(() => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    window.s = new BrowserSynoptic(view, ${JSON.stringify(svg)}, { animationMs: 0 });
    const out = [];
    for (const [cart, arm] of [[0, 0], [37, 30], [100, -75]]) {
      s.batch(() => { s.setPosition("cart", cart); s.setPosition("arm", arm); });
      for (const id of ["cart", "arm"]) out.push([id, s.bounds.get(id), s.measure(s.byId.get(id).el)]);
    }
    return out;
  })()`);
  for (const [id, got, measured] of r) {
    for (let k = 0; k < 4; k++) assert.ok(Math.abs(got[k] - measured[k]) <= 0.01, `${id}: ${got} vs measured ${measured}`);
  }
});

test("panning keeps 40 px of the drawing in sight", { skip }, async () => {
  await load();
  const r = await chrome.eval(`(() => {
    const out = [];
    for (const zoomed of [false, true]) {
      if (zoomed) s.zoomToSection("monolith", false); else s.fit();
      const [x, y, w, h] = s.camera.drawing, [vw, vh] = s.viewport();
      s.pan(1e6, 1e6); // this leaves only the top left corner in sight
      const tl = s.toScreen([x, y]);
      s.pan(-1e7, -1e7);
      const br = s.toScreen([x + w, y + h]);
      out.push([vw - tl[0], vh - tl[1], br[0], br[1]]);
    }
    return out;
  })()`);
  for (const sides of r) for (const px of sides) assert.ok(Math.abs(px - 40) < 1e-6, `${sides}`);
});

test("details fade with the zoom", { skip }, async () => {
  const r = await chrome.eval(`(async () => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    window.s = new BrowserSynoptic(view, ${JSON.stringify(LOKI)}, { animationMs: 200 });
    const zoom0 = document.getElementById("devices_zoom0");
    const at = { start: zoom0.style.display, fades: zoom0.getAnimations().length };
    s.zoomBy(20); // this passes the first zoom step without animating the view
    at.zooming = zoom0.style.display;
    at.fading = zoom0.getAnimations().length;
    for (const a of document.getAnimations()) a.finish();
    await new Promise((ok) => setTimeout(ok, 50));
    at.after = zoom0.style.display;
    return at;
  })()`);
  assert.deepEqual(r, { start: "", fades: 0, zooming: "", fading: 1, after: "none" });
});

const SIGNS = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 400 200">
  <g id="a"><desc>section=bunker Bunker</desc><rect x="0" y="0" width="190" height="200" fill="#ddd"/></g>
  <g id="b"><desc>section=cave Cave</desc><rect x="210" y="0" width="190" height="200" fill="#ccc"/></g>
  <rect id="valve" x="20" y="20" width="40" height="40" fill="#888"><desc>model=valve/value</desc></rect>
  <g id="blocked"><desc>model=valve/value
show=CLOSED TRIPPED</desc><rect x="20" y="100" width="120" height="30" fill="#fff"/><text x="25" y="120">Beam blocked</text></g>
  <a id="to_cave" xlink:href="#cave"><rect x="20" y="150" width="60" height="20" fill="#bbb"/></a>
  <a id="away" href="https://example.org/"><rect x="100" y="150" width="60" height="20" fill="#bbb"/></a>
</svg>`;

async function loadSigns(): Promise<void> {
  await chrome.eval(`(() => {
    const view = document.getElementById("view");
    if (window.s) window.s.destroy();
    view.replaceChildren();
    window.s = new BrowserSynoptic(view, ${JSON.stringify(SIGNS)}, { animationMs: 0 });
    return true;
  })()`);
}

test("show= signs", { skip }, async () => {
  await loadSigns();
  const r = await chrome.eval(`(() => {
    const sign = document.getElementById("blocked");
    const shown = () => getComputedStyle(sign).display !== "none";
    const [x, y, w, h] = s.core.byId.get("blocked").bounds;
    const p = s.toScreen([x + w / 2, y + h / 2]);
    const out = { start: shown(), hitAway: s.targetAt(p).id };
    s.setText("valve/value", "OPEN");
    out.open = shown();
    s.setText("valve/value", "CLOSED");
    out.closed = shown();
    out.words = sign.querySelector("text").textContent;
    out.hitShown = s.targetAt(p).id;
    s.setState("valve/value", "error");
    out.marks = [...document.querySelectorAll("[data-mark]")].map((m) => m.dataset.mark);
    s.setText("valve/value", null);
    out.gone = shown();
    return out;
  })()`);
  assert.equal(r.start, false, "no value: no sign");
  assert.notEqual(r.hitAway, "blocked");
  assert.equal(r.open, false);
  assert.equal(r.closed, true);
  assert.equal(r.words, "Beam blocked");
  assert.equal(r.hitShown, "blocked");
  assert.deepEqual(r.marks, ["valve"], "the valve carries the marker, not the sign");
  assert.equal(r.gone, false);
});

test("links in the drawing", { skip }, async () => {
  await loadSigns();
  const r = await chrome.eval(`(() => {
    const click = (id) => {
      const e = new MouseEvent("click", { bubbles: true, cancelable: true, button: 0 });
      document.querySelector("#" + id + " rect").dispatchEvent(e);
      return e.defaultPrevented;
    };
    const away = click("away");
    const before = s.currentArea();
    const toCave = click("to_cave");
    return { away, toCave, before, after: s.currentArea(), href: location.href };
  })()`);
  assert.equal(r.away, true, "the browser does not follow it");
  assert.equal(r.toCave, true);
  assert.equal(r.before, null);
  assert.equal(r.after, "cave");
});
