/**
 * BrowserSynoptic shows a synoptic drawing in a web page or a QWebEngineView.
 * The core (core.mts) decides how everything looks, where moving parts are,
 * what the areas count, which layers show, what a click hits and how the
 * view zooms. This file measures the drawing, applies these decisions to the
 * SVG and handles the browser events.
 *
 *   const s = new BrowserSynoptic(container, svgText);
 *   s.addEventListener("activate", (e) => openDialog(e.detail));
 *   s.setState("valve1", "error");
 *   s.setText("temp/value", "5.0 K");
 *
 * The events are CustomEvents. A left click on a device sends "activate"
 * with the model as detail, and a right click sends "menu" with {model, x, y}.
 * "hover" carries the model under the pointer or "". The events
 * "areaschanged", "viewchanged" and "layerschanged" carry no detail.
 */
import {
  Camera,
  type Candidate,
  contains,
  DEFAULT_PALETTE,
  type Element as CoreElement,
  intersects,
  type LayerSpec,
  Layers,
  MARKS,
  MIN_TARGET,
  OUTLINED,
  pick,
  type Place,
  type Point,
  type Rect,
  type Size,
  Synoptic,
  type Track,
  zoomLevel,
} from "./core.mts";

const HELP_STATES: Array<[string | null, string]> = [
  ["error", "Fault: needs action"],
  ["warn", "Warning: check"],
  ["unknown", "No data (or an old value): this screen gets none; ask if it matters"],
  ["nowhere", "A moving part without data: dotted, its place unknown"],
  ["absent", "Not loaded in NICOS (equipment not in use): faint"],
  ["busy", "Moving: dashed outline, value \u2192 target"],
  ["off", "Off: drawn hollow"],
  [null, "All well: the drawing's own colours, no marker"],
];
const HELP_CONTROLS: Array<[string, string]> = [
  ["Click", "open the device; on an area: show it"],
  ["Right-click", "more (history, copy name)"],
  ["Wheel, + / \u2212", "zoom"],
  ["Drag", "move"],
  ["Page Down / Up", "next / previous area"],
  ["0", "show all"],
  ["F1 / Esc", "this key / close it"],
  ["Tiles on top", "each area: how many things need a look"],
];

const SVGNS = "http://www.w3.org/2000/svg";
const INKSCAPE = "http://www.inkscape.org/namespaces/inkscape";
const SODIPODI = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd";
const XLINK = "http://www.w3.org/1999/xlink";
const KEYS = ["model", "section", "track", "turn", "hollow", "show", "format", "group", "optional", "setups"];
const PAD = 4; // the padding around the bounds of an element, in drawing units
const MARK_PX = 16;
const MIN_MARK_PX = 10;
const BUTTONS_PX = 46;
const WHEEL_STEP = 1.2;
const FADE_MS = 300;
const DRAG_PX = 4;
const PAGE_COLOR = "#eeeeee";

/** Parse the key=value lines of a <desc> like document.py does. */
function parseAnnotations(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of text.split(/\r?\n/)) {
    const at = line.indexOf("=");
    if (at < 0) continue;
    const key = line.slice(0, at).trim();
    if (KEYS.includes(key)) out[key] = line.slice(at + 1).trim();
  }
  return out;
}

function ownDesc(el: Element): string | null {
  for (const child of Array.from(el.children)) {
    if (child.localName === "desc") return child.textContent ?? "";
  }
  return null;
}

function railEnds(el: Element): [Point, Point] | null {
  if (el.localName === "line") {
    const n = (a: string) => Number(el.getAttribute(a) ?? 0);
    return [
      [n("x1"), n("y1")],
      [n("x2"), n("y2")],
    ];
  }
  if (el.localName !== "path") return null;
  const m =
    /^\s*([Mm])\s*([-\d.eE]+)[\s,]+([-\d.eE]+)\s*(?:([LlHhVv])?\s*([-\d.eE]+)(?:[\s,]+([-\d.eE]+))?)\s*$/.exec(
      el.getAttribute("d") ?? "",
    );
  if (!m) return null;
  const [, move, xs, ys, cmd, as, bs] = m;
  const x = Number(xs), y = Number(ys);
  const c = cmd ?? (move === "m" ? "l" : "L");
  const rel = c === c.toLowerCase();
  const a = Number(as), b = Number(bs ?? 0);
  if (c === "H" || c === "h") return [[x, y], [rel ? x + a : a, y]];
  if (c === "V" || c === "v") return [[x, y], [x, rel ? y + a : a]];
  return [[x, y], rel ? [x + a, y + b] : [a, b]];
}

/** Split "name The Title" into the name and the title like document.py does. */
function sectionOf(spec: string | undefined): [string | null, string | null] {
  if (!spec) return [null, null];
  const at = spec.indexOf(" ");
  if (at < 0) return [spec || null, null];
  return [spec.slice(0, at) || null, spec.slice(at + 1).trim() || null];
}

/** Read a track= or turn= annotation like document.py does. Return null if a
 * number does not parse or if no model moves the element. */
function trackOf(ann: Record<string, string>): Track | null {
  const track = parseTrack(ann);
  if (track === null) return null;
  const numbers = [track.low, track.high, ...Object.values(track.states)];
  if (track.turn !== null) numbers.push(track.turn);
  if (!numbers.every(Number.isFinite)) return null;
  if (!track.model && !ann.model) return null;
  return track;
}

function parseTrack(ann: Record<string, string>): Track | null {
  if (ann.turn && !ann.track) {
    const t = ann.turn.split(/\s+/);
    return { rail: t[0], low: 0, high: 1, states: {}, model: t[2] ?? null, turn: Number(t[1]) };
  }
  if (!ann.track) return null;
  const spec = ann.track.split(/\s+/);
  if (spec.slice(1).some((t) => t.includes(":"))) {
    const states: Record<string, number> = {};
    let model: string | null = null;
    for (const t of spec.slice(1)) {
      const at = t.lastIndexOf(":");
      if (at < 0) model = t;
      else states[t.slice(0, at)] = Number(t.slice(at + 1));
    }
    return { rail: spec[0], low: 0, high: 1, states, model, turn: null };
  }
  return { rail: spec[0], low: Number(spec[1]), high: Number(spec[2]), states: {}, model: spec[3] ?? null, turn: null };
}

function el<K extends keyof SVGElementTagNameMap>(
  tag: K,
  attrs: Record<string, string | number> = {},
  parent?: Element,
): SVGElementTagNameMap[K] {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  parent?.appendChild(e);
  return e;
}

/** Draw the marker of a state centred on (x, y), `size` pixels wide. */
function markerSvg(state: string, x: number, y: number, size: number): SVGGElement {
  const [shape, fill, ink, glyph] = MARKS[state];
  const r = size / 2;
  const g = el("g");
  const style = `fill:${fill};stroke:#ffffff;stroke-width:1.5`;
  if (shape === "diamond") {
    el("polygon", { points: `${x},${y - r} ${x + r},${y} ${x},${y + r} ${x - r},${y}`, style }, g);
  } else if (shape === "triangle") {
    el("polygon", { points: `${x},${y - r} ${x + r},${y + r * 0.8} ${x - r},${y + r * 0.8}`, style }, g);
  } else {
    el("rect", { x: x - r * 0.85, y: y - r * 0.85, width: r * 1.7, height: r * 1.7, style }, g);
  }
  const t = el(
    "text",
    {
      x,
      y: y + (shape === "triangle" ? r * 0.15 : 0),
      "text-anchor": "middle",
      "dominant-baseline": "central",
      style: `font: bold ${Math.floor(size * 0.7)}px sans-serif; fill:${ink}`,
    },
    g,
  );
  t.textContent = glyph;
  return g;
}

function paddedBounds(corners: number[][]): Rect {
  const xs = corners.map((c) => c[0]), ys = corners.map((c) => c[1]);
  const x = Math.min(...xs), y = Math.min(...ys);
  return [x - PAD, y - PAD, Math.max(...xs) - x + 2 * PAD, Math.max(...ys) - y + 2 * PAD];
}

/** Return the bounds of a moving part at `place`, computed from its bounds
 * where it is drawn. The matrix `m` converts drawing units to parent units
 * and gives the sense of a turn. */
function placed(drawn: Rect, place: Place, m: DOMMatrix): Rect {
  if (place.pivot === null) return [drawn[0] + place.offset[0], drawn[1] + place.offset[1], drawn[2], drawn[3]];
  // Turn the corners without the padding and pad the result, like measure() does.
  const [x, y, w, h] = [drawn[0] + PAD, drawn[1] + PAD, drawn[2] - 2 * PAD, drawn[3] - 2 * PAD];
  const [px, py] = place.pivot;
  const a = ((place.rotation * Math.PI) / 180) * Math.sign(m.a * m.d - m.b * m.c || 1);
  const [cos, sin] = [Math.cos(a), Math.sin(a)];
  return paddedBounds(
    [[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(([cx, cy]) => [
      px + (cx - px) * cos - (cy - py) * sin,
      py + (cx - px) * sin + (cy - py) * cos,
    ]),
  );
}

interface Region {
  blocks: Array<[string, Array<[string, string]>]>;
  filled: boolean;
  cells: Map<string, Rect[]>; // where each model is listed, for clicks
  values: Map<string, SVGTextElement[]>; // the value texts of each model
  g: SVGGElement;
}

interface Shown {
  el: SVGGraphicsElement;
  layer: string | null;
  hidden: boolean;
  index: number;
}

export interface Options {
  animationMs?: number;
  palette?: Record<string, string | null>;
}

export class BrowserSynoptic extends EventTarget {
  readonly container: HTMLElement;
  readonly svg: SVGSVGElement;
  readonly core: Synoptic;
  readonly layers: Layers;
  readonly camera: Camera;
  zoomSteps: number[] = [1, 10, 100];
  animationMs: number;
  scale = 1;
  center: Point = [0, 0];
  fitted = true;
  private stepped: [number, number] | null = null;
  private lastArea: number | null = null;
  private zoomAnchor: [Point, Point] | null = null; // the pointer and the drawing point of the last zoom
  private start: string | null = null;
  private byId = new Map<string, Shown>();
  private base = new Map<string, string>();
  private own = new Map<string, Map<string, [string, string]>>(); // the drawing's own style values
  private bounds = new Map<string, Rect>(); // padded, in drawing units, updated by moves
  private marks = new Map<string, string>(); // the marker state of each element
  private markEls = new Map<string, SVGGElement>();
  private overlay: SVGGElement;
  private outlines: SVGGElement;
  private markLayer: SVGGElement;
  private regions = new Map<string, Region>();
  private layerEls = new Map<string, SVGGElement>();
  private banner: HTMLDivElement;
  private hiddenNote: HTMLDivElement;
  private tip: HTMLDivElement;
  private help: HTMLDivElement | null = null;
  private buttons: HTMLDivElement;
  private press: { x: number; y: number; button: number; center: Point } | null = null;
  private panning = false;
  private dragged = false; // the last press moved the view, so its click follows no link
  private hover: string | null = null;
  private anim: number | null = null;
  private size: Size | null = null;
  private batching = 0; // the depth of nested batch() calls
  private due = { measure: new Set<string>(), marks: new Set<string>(), regions: new Set<string>(), areas: false };
  private parentMatrix = new Map<string, DOMMatrix>(); // drawing to parent units, for moving parts
  private drawn = new Map<string, Rect>(); // the bounds of moving parts where they are drawn
  private unmeasured = new Set<string>(); // changed texts that wait for the next frame
  private measuring: number | null = null; // the frame or timer that measures them
  private layerShown = new Map<SVGElement, boolean>(); // whether each layer or region shows or fades in
  private fades = new Map<SVGElement, Animation>();
  private fading = false; // false while the drawing loads, so that layers appear without a fade
  private animEnd: [number, Point] | null = null;
  // While a zoom animates, the detail level stays at the more detailed of
  // the first and the last view. The layers then change once instead of on
  // the frame where the zoom passes a step.
  private animLevel: number | null = null;
  private ring: SVGRectElement | null = null;
  private ringTimer: number | null = null;
  private cleanup: Array<() => void> = [];
  private symbols: Element[] = []; // layers labelled "symbols", which are never drawn
  private drawnHidden: string[] = []; // layers that the drawing itself hides

  constructor(container: HTMLElement, svgText: string, options: Options = {}) {
    super();
    this.container = container;
    this.animationMs = options.animationMs ?? 200;
    container.style.position = "relative";
    container.style.overflow = "hidden";
    // The keys need focus, but a focus ring around everything helps nobody.
    container.tabIndex = 0;
    container.style.outline = "none";
    const doc = new DOMParser().parseFromString(svgText, "image/svg+xml");
    this.svg = document.importNode(doc.documentElement, true) as unknown as SVGSVGElement;
    const drawing = this.drawingRect();
    this.svg.removeAttribute("width");
    this.svg.removeAttribute("height");
    this.svg.setAttribute("preserveAspectRatio", "none");
    Object.assign(this.svg.style, { position: "absolute", left: "0", top: "0", display: "block" });
    // With text selection a drag selects texts, and the next drag on them
    // starts the browser's drag and drop.
    this.svg.style.userSelect = "none";
    container.style.userSelect = "none";
    // Texts that do not snap to whole font sizes lay out 2 to 3 times faster
    // in a zoom frame and do not jitter.
    this.svg.style.textRendering = "geometricPrecision";
    container.appendChild(this.svg);
    const named = this.svg.getElementsByTagNameNS(SODIPODI, "namedview")[0];
    container.style.background = named?.getAttribute("pagecolor") || PAGE_COLOR;
    const rootDesc = ownDesc(this.svg);
    const zoom = rootDesc && /zoom=([\d.\s]+)/.exec(rootDesc);
    if (zoom) this.zoomSteps = zoom[1].trim().split(/\s+/).map(Number);
    this.camera = new Camera(drawing, this.zoomSteps);
    this.svg.setAttribute("viewBox", drawing.join(" ")); // so that measuring gives drawing units
    this.layers = new Layers(this.findLayers());
    const toggleable = new Set(this.layers.toggleable().map(([id]) => id));
    for (const id of this.drawnHidden) if (toggleable.has(id)) this.layers.setVisible(id, false);
    this.overlay = el("g", { "pointer-events": "none" }, this.svg);
    this.outlines = el("g", {}, this.overlay);
    this.markLayer = el("g", {}, this.overlay);
    this.core = new Synoptic(this.findElements(), options.palette ?? DEFAULT_PALETTE);
    for (const [id] of this.byId) if (this.core.byId.get(id)?.section) this.makeOutline(id);
    for (const [region, r] of this.regions) this.drawRegion(region, r);
    this.banner = this.div(
      "position:absolute;top:10px;left:50%;transform:translateX(-50%);background:#b71c1c;color:white;" +
        "font:bold 18px sans-serif;padding:10px 20px;border-radius:4px;display:none;z-index:3",
    );
    // The note sits bottom left so that it does not cover the titles of the drawing.
    this.hiddenNote = this.div(
      "position:absolute;bottom:10px;left:10px;background:#fff;color:#1d242b;font:bold 13px sans-serif;" +
        "padding:4px 10px;border:1px solid #5f6b76;border-radius:4px;display:none;z-index:2",
    );
    this.noteHidden();
    this.tip = this.div(
      "position:absolute;pointer-events:none;background:#fffbe6;border:1px solid #888;padding:3px 6px;" +
        "font:12px sans-serif;display:none;z-index:4;max-width:400px",
    );
    this.buttons = this.makeButtons();
    this.listen();
    const observer = new ResizeObserver(() => {
      this.size = null;
      this.resized();
    });
    observer.observe(container);
    this.cleanup.push(() => observer.disconnect());
    this.resized();
    // show= signs stay hidden until a value comes.
    this.redraw([...this.byId.keys()].filter((i) => this.core.byId.get(i)!.show.length));
    this.fading = true;
  }


  private div(style: string): HTMLDivElement {
    const d = document.createElement("div");
    d.setAttribute("style", style);
    this.container.appendChild(d);
    return d;
  }

  private drawingRect(): Rect {
    const box = this.svg.getAttribute("viewBox");
    if (box) return box.trim().split(/[\s,]+/).map(Number) as Rect;
    const n = (a: string) => parseFloat(this.svg.getAttribute(a) ?? "0");
    return [0, 0, n("width"), n("height")];
  }

  private layerOf(e: Element): string | null {
    for (let p = e.parentElement; p && p !== (this.svg as unknown as Element); p = p.parentElement) {
      if (p.getAttributeNS(INKSCAPE, "groupmode") === "layer") return p.id || null;
    }
    return null;
  }

  /** Find the Inkscape layers. A layer labelled "symbols" holds clone
   * originals, so it is never drawn and nothing in it counts. */
  private findLayers(): LayerSpec[] {
    const out: LayerSpec[] = [];
    let n = 0;
    for (const g of Array.from(this.svg.querySelectorAll("g"))) {
      if (g.getAttributeNS(INKSCAPE, "groupmode") !== "layer") continue;
      if (this.inSymbols(g)) continue;
      const label = g.getAttributeNS(INKSCAPE, "label") ?? g.id;
      if (label.toLowerCase() === "symbols") {
        g.style.display = "none";
        this.symbols.push(g);
        continue;
      }
      if (!g.id) g.id = `synoptic-layer-${++n}`;
      if (g.style.display === "none") this.drawnHidden.push(g.id);
      const zoom = /^zoom(\d+)$/.exec(label);
      out.push([g.id, label, zoom ? Number(zoom[1]) : null, this.layerOf(g)]);
      this.layerEls.set(g.id, g as SVGGElement);
    }
    return out;
  }

  /** Return the matrix from the coordinates of `e` to drawing units. */
  private toDrawingMatrix(e: SVGGraphicsElement): DOMMatrix {
    return this.svg.getScreenCTM()!.inverse().multiply(e.getScreenCTM()!);
  }

  private toDrawing(e: SVGGraphicsElement, x: number, y: number): Point {
    const p = new DOMPoint(x, y).matrixTransform(this.toDrawingMatrix(e));
    return [p.x, p.y];
  }

  private measure(e: SVGGraphicsElement): Rect {
    let b: DOMRect;
    try {
      b = e.getBBox();
    } catch {
      return [0, 0, 0, 0];
    }
    if (!b.width && !b.height) return [0, 0, 0, 0];
    // getBBox leaves out the stroke. A line without a stroke, such as an
    // invisible rail, gets no bounds.
    const style = getComputedStyle(e);
    const stroked = style.stroke !== "none";
    if (!stroked && (!b.width || !b.height)) return [0, 0, 0, 0];
    const sw = stroked ? parseFloat(style.strokeWidth) || 0 : 0;
    const [bx, by, bw, bh] = [b.x - sw / 2, b.y - sw / 2, b.width + sw, b.height + sw];
    const m = this.toDrawingMatrix(e);
    return paddedBounds(
      [[bx, by], [bx + bw, by], [bx, by + bh], [bx + bw, by + bh]].map(([cx, cy]) => {
        const p = new DOMPoint(cx, cy).matrixTransform(m);
        return [p.x, p.y];
      }),
    );
  }

  private inSymbols(e: Element): boolean {
    return this.symbols.some((g) => g !== e && g.contains(e));
  }

  /** Find the annotated elements and give each one an id. An element
   * without an id gets `_note<k>`, where k counts the annotated elements in
   * document order, including layers and the root's own <desc>. document.py
   * names them the same way. */
  private annotated(): Map<SVGGraphicsElement, Record<string, string>> {
    const notes = new Map<SVGGraphicsElement, Record<string, string>>();
    let noted = Object.keys(parseAnnotations(ownDesc(this.svg) ?? "")).length ? 1 : 0;
    for (const e of Array.from(this.svg.querySelectorAll<SVGGraphicsElement>("*"))) {
      const desc = ownDesc(e);
      if (desc === null) continue;
      const ann = parseAnnotations(desc);
      if (!Object.keys(ann).length) continue;
      if (!e.id) e.id = `_note${noted}`;
      noted++;
      notes.set(e, ann);
    }
    return notes;
  }

  /** Return whether an annotated element counts, by the rule of document.py.
   * Layers and elements inside another annotated element do not count. The
   * exception is a section= group around devices, which is how svgsynoptic
   * draws areas. */
  private isCounted(e: SVGGraphicsElement, notes: Map<SVGGraphicsElement, Record<string, string>>): boolean {
    if (e.getAttributeNS(INKSCAPE, "groupmode") === "layer" || this.inSymbols(e)) return false;
    const areaGroup = (g: SVGGraphicsElement) =>
      ["svg", "g", "a", "switch"].includes(g.localName) &&
      Object.keys(notes.get(g)!).join() === "section" &&
      [...notes.keys()].some((sub) => sub !== g && g.contains(sub));
    for (let p = e.parentElement; p && p !== (this.svg as unknown as Element); p = p.parentElement) {
      const g = p as unknown as SVGGraphicsElement;
      if (notes.has(g) && g.getAttributeNS(INKSCAPE, "groupmode") !== "layer" && !areaGroup(g)) return false;
    }
    return true;
  }

  private findElements(): CoreElement[] {
    const elements: CoreElement[] = [];
    const notes = this.annotated();
    for (const [e, ann] of notes) {
      if (!this.isCounted(e, notes)) continue;
      const index = this.byId.size;
      this.byId.set(e.id, { el: e, layer: this.layerOf(e), hidden: e.style.display === "none", index });
      this.base.set(e.id, e.getAttribute("transform") ?? "");
      const bounds = this.measure(e);
      this.bounds.set(e.id, bounds);
      const track = trackOf(ann);
      const item: CoreElement = {
        id: e.id,
        model: ann.model ?? null,
        section: sectionOf(ann.section)[0],
        title: sectionOf(ann.section)[1],
        group: ann.group ?? null,
        isText: e.localName === "text",
        // A show= sign keeps its own words.
        hasText: !ann.show && (e.localName === "text" || e.querySelector("text") !== null),
        hollow: ann.hollow ? ann.hollow.split(/\s+/) : [],
        show: ann.show ? ann.show.split(/\s+/) : [],
        optional: ["yes", "true", "1"].includes((ann.optional ?? "").toLowerCase()),
        track,
        bounds,
        rail: null,
        holder: null,
        pivot: null,
      };
      if (track) {
        this.measureTrack(item, track);
        // The parent of a moving part never moves, so its matrix is read
        // once. Reading it at each move would lay out the drawing.
        this.parentMatrix.set(e.id, this.toDrawingMatrix(e.parentNode as SVGGraphicsElement).inverse());
        this.drawn.set(e.id, bounds);
      }
      if (ann.setups) {
        this.regions.set(e.id, { blocks: [], filled: false, cells: new Map(), values: new Map(), g: el("g", {}, this.overlay) });
      }
      elements.push(item);
    }
    return elements;
  }

  private measureTrack(e: CoreElement, track: Track): void {
    const rail = this.svg.getElementById(track.rail) as SVGGraphicsElement | null;
    if (!rail) return;
    let holder: Element | null = rail;
    while (holder && holder !== (this.svg as unknown as Element) && ownDesc(holder) === null) {
      holder = holder.parentElement;
    }
    e.holder = holder && holder !== (this.svg as unknown as Element) ? holder.id || null : null;
    if (track.turn !== null) {
      e.pivot = this.toDrawing(rail, Number(rail.getAttribute("cx") ?? 0), Number(rail.getAttribute("cy") ?? 0));
      return;
    }
    const ends = railEnds(rail);
    if (ends) e.rail = [this.toDrawing(rail, ...ends[0]), this.toDrawing(rail, ...ends[1])];
  }


  setState(model: string, state: string | null): void {
    const ids = this.core.setState(model, state);
    if (ids === null) return;
    this.redraw(ids);
    for (const region of this.regionsOf(model)) this.later("regions", region);
    this.later("areas");
  }

  setText(model: string, text: string | null): void {
    const [texts, restyle] = this.core.setText(model, text);
    for (const region of this.regionsOf(model)) {
      const values = this.regions.get(region)!.values.get(model);
      if (values) for (const v of values) v.textContent = text ?? "–";
      else this.later("regions", region);
    }
    for (const i of texts) this.showText(i);
    this.redraw(restyle);
  }

  setPosition(model: string, value: unknown): void {
    for (const i of this.core.setPosition(model, value)) this.move(i);
  }

  /** Run `calls` and do the measuring, markers, setups regions and area
   * counts once at the end instead of after each call. */
  batch(calls: () => void): void {
    this.batching++;
    try {
      calls();
    } finally {
      if (--this.batching === 0) this.flush();
    }
  }

  private flush(): void {
    const { measure, marks, regions } = this.due;
    this.due = { measure: new Set(), marks: new Set(), regions: new Set(), areas: this.due.areas };
    // Measure the changed texts after the next frame. The browser lays out
    // the drawing for that frame anyway, while measuring now would force an
    // extra layout.
    for (const i of measure) this.unmeasured.add(i);
    if ([...measure].some((i) => this.marks.has(i))) this.measureAfterFrame();
    for (const region of regions) this.drawRegion(region, this.regions.get(region)!);
    this.placeMarksOf([...marks]);
    if (this.due.areas) {
      this.due.areas = false;
      this.summarise();
    }
  }

  private measureAfterFrame(): void {
    if (this.measuring !== null) return;
    this.measuring = requestAnimationFrame(() => {
      this.measuring = window.setTimeout(() => {
        this.measuring = null;
        // Only texts with a marker need their bounds now. targetAt measures
        // the others when the pointer comes near.
        const ids = [...this.unmeasured].filter((i) => this.marks.has(i) && this.byId.has(i));
        for (const i of ids) {
          this.unmeasured.delete(i);
          this.remeasure(i);
        }
        this.placeMarksOf(ids);
      }, 0);
    });
  }

  /** Do the work that follows a call now, or at the end of the batch. */
  private later(what: "measure" | "marks" | "regions" | "areas", id = ""): void {
    if (what === "areas") {
      if (this.batching) this.due.areas = true;
      else this.summarise();
    } else if (this.batching) this.due[what].add(id);
    else if (what === "measure") this.remeasure(id);
    else if (what === "marks") this.placeMarksOf([id]);
    else this.drawRegion(id, this.regions.get(id)!);
  }

  private regionsOf(model: string): string[] {
    return (this.core.dynamic.get(model) ?? []).filter((region) => this.regions.has(region));
  }

  setTooltip(model: string, text: string): void {
    this.core.setTooltip(model, text);
    // The tooltip under a resting pointer changes with the values.
    if (model === this.hover && this.tip.style.display === "block") this.tip.innerHTML = this.core.tooltip(model);
  }

  setBanner(text: string | null): void {
    this.core.setBanner(Boolean(text));
    this.banner.textContent = text ?? "";
    this.banner.style.display = text ? "block" : "none";
    this.placeMarks();
    this.summarise();
  }

  bannerShown(): boolean {
    return this.banner.style.display !== "none";
  }

  /** Fill a setups= region with blocks of [heading, [[model, label], ...]]. */
  setSetupBlocks(region: string, blocks: Array<[string, Array<[string, string]>]>): void {
    const r = this.regions.get(region)!;
    this.core.setListed(region, blocks.flatMap(([, devices]) => devices.map(([model]) => model)));
    r.blocks = blocks;
    r.filled = true;
    this.drawRegion(region, r);
    this.summarise();
  }

  private redraw(ids: string[]): void {
    for (const i of ids) {
      const shown = this.byId.get(i);
      if (!shown) continue;
      const e = shown.el;
      const look = this.core.look(i);
      // Restore the drawing's own style values first. Removing a property
      // would leave the browser default, which is black for fill.
      const own = this.own.get(i) ?? new Map<string, [string, string]>();
      this.own.set(i, own);
      for (const [prop, [value, priority]] of own) {
        if (value) e.style.setProperty(prop, value, priority);
        else e.style.removeProperty(prop);
      }
      const set = (prop: string, value: string) => {
        if (!own.has(prop)) own.set(prop, [e.style.getPropertyValue(prop), e.style.getPropertyPriority(prop)]);
        e.style.setProperty(prop, value);
      };
      if (look.fill !== null) set("fill", look.fill);
      for (const [prop, value] of look.style ?? []) set(prop, value);
      if (!look.shown) set("display", "none");
      if (look.mark === null) this.marks.delete(i);
      else this.marks.set(i, look.mark);
    }
    if (this.batching) for (const i of ids) this.due.marks.add(i);
    else this.placeMarksOf(ids);
  }

  private showText(i: string): void {
    const e = this.byId.get(i)?.el;
    const text = e?.localName === "text" ? e : e?.querySelector("text");
    const value = this.core.look(i).text;
    if (!text || value === null) return;
    const spans = Array.from(text.children).filter((c) => c.localName === "tspan");
    for (const extra of spans.slice(1)) extra.remove();
    (spans[0] ?? text).textContent = value;
    this.later("measure", i);
  }

  /** Measure the element again. An element in a hidden layer measures
   * empty, so it keeps its old bounds. */
  private remeasure(i: string): void {
    const b = this.measure(this.byId.get(i)!.el);
    if (!(b[2] || b[3])) return;
    this.bounds.set(i, b);
    const place = this.drawn.has(i) ? this.core.place(i) : null;
    if (place && place.pivot === null) {
      this.drawn.set(i, [b[0] - place.offset[0], b[1] - place.offset[1], b[2], b[3]]);
    }
  }

  private move(i: string): void {
    const e = this.byId.get(i)!.el;
    const place = this.core.place(i);
    const m = this.parentMatrix.get(i)!;
    const own = this.base.get(i) ?? "";
    if (place.pivot !== null) {
      const p = new DOMPoint(...place.pivot).matrixTransform(m);
      e.setAttribute("transform", `rotate(${place.rotation} ${p.x} ${p.y}) ${own}`.trim());
    } else {
      const [dx, dy] = place.offset;
      e.setAttribute("transform", `translate(${dx * m.a} ${dy * m.d}) ${own}`.trim());
    }
    this.bounds.set(i, placed(this.drawn.get(i)!, place, m));
    this.later("marks", i);
  }


  /** Return the size of the view in pixels. The size is read again only
   * after a resize, because a read after a change of the drawing forces a
   * layout, and markers, hover and layers ask for the size per element. */
  private viewport(): Size {
    if (!this.size) {
      this.size = [Math.max(1, this.container.clientWidth - BUTTONS_PX), Math.max(1, this.container.clientHeight)];
    }
    return this.size;
  }

  private apply(scale: number, center: Point, constrain = true): void {
    const size = this.viewport();
    this.scale = scale;
    this.center = constrain ? this.camera.constrain(scale, center, size) : center;
    const [w, h] = [size[0] / scale, size[1] / scale];
    this.svg.style.width = `${size[0]}px`;
    this.svg.style.height = `${size[1]}px`;
    this.svg.setAttribute("viewBox", `${this.center[0] - w / 2} ${this.center[1] - h / 2} ${w} ${h}`);
    this.updateVisibility();
    this.placeOutlines();
    this.placeMarks();
    this.dispatchEvent(new CustomEvent("viewchanged"));
  }

  private stopAnimation(): void {
    if (this.anim !== null) cancelAnimationFrame(this.anim);
    this.anim = null;
    this.animEnd = null;
    this.animLevel = null;
  }

  private moveTo(end: [number, Point], animate: boolean): void {
    this.fitted = false;
    this.stopAnimation();
    if (!animate || this.animationMs <= 0) return this.apply(...end);
    const [s0, c0] = [this.scale, this.center];
    const s1 = end[0];
    // Limit the end to the pan limits, so that no frame on the way gets
    // pushed back.
    const c1 = this.camera.constrain(s1, end[1], this.viewport());
    end = [s1, c1];
    const t0 = performance.now();
    this.animEnd = end;
    const fit = this.camera.fitScale(this.viewport());
    this.animLevel = Math.max(this.levelAt(s0, fit), this.levelAt(s1, fit));
    // A zoom moves about the one drawing point that stays put on the screen,
    // so every frame lies between the first and the last view. A move
    // without a zoom pans in a straight line.
    const zooms = Math.abs(s1 - s0) > 1e-3 * s0;
    const fixed: Point = zooms
      ? [(s1 * c1[0] - s0 * c0[0]) / (s1 - s0), (s1 * c1[1] - s0 * c0[1]) / (s1 - s0)]
      : [0, 0];
    const step = (now: number) => {
      const t = Math.min(1, (now - t0) / this.animationMs);
      const e = 1 - (1 - t) ** 3; // out-cubic easing
      const scale = s0 * (s1 / s0) ** e;
      const k = s0 / scale;
      // The frames on the way need no limits, because the first and the last
      // view are within them.
      if (t < 1) {
        this.apply(
          scale,
          zooms
            ? [fixed[0] + (c0[0] - fixed[0]) * k, fixed[1] + (c0[1] - fixed[1]) * k]
            : [c0[0] + (c1[0] - c0[0]) * e, c0[1] + (c1[1] - c0[1]) * e],
          false,
        );
        this.anim = requestAnimationFrame(step);
      } else {
        this.stopAnimation();
        const size = this.viewport();
        this.apply(this.camera.fitScale(size) ? this.camera.limit(s1, size) : s1, c1);
      }
    };
    this.anim = requestAnimationFrame(step);
  }

  fit(animate = false): void {
    this.zoomAnchor = null;
    const end = this.camera.fit(this.viewport());
    if (end) this.moveTo(end, animate);
    this.fitted = true;
    this.dispatchEvent(new CustomEvent("viewchanged"));
  }

  zoomFactor(): number {
    return this.camera.zoomFactor(this.scale, this.viewport());
  }

  zoomBy(factor: number, at?: Point, animate = false): void {
    const size = this.viewport();
    let end: [number, Point] | null;
    if (at) {
      const anchor = Camera.anchor(this.zoomAnchor, at, this.toPlane(at));
      end = this.camera.zoomAt(factor, this.scale, anchor, at, size);
      this.zoomAnchor = [at, anchor];
    } else {
      end = this.camera.zoomAt(factor, this.scale, this.center, [size[0] / 2, size[1] / 2], size);
      this.zoomAnchor = null;
    }
    if (!end) return;
    this.moveTo(end, animate);
    if (this.camera.isFit(end[0], size)) {
      this.fitted = true;
      this.dispatchEvent(new CustomEvent("viewchanged"));
    }
  }

  private goTo(rect: Rect, animate: boolean): void {
    this.zoomAnchor = null;
    const end = this.camera.goTo(rect, this.viewport());
    if (end) this.moveTo(end, animate);
  }

  private endScale(): number {
    return this.animEnd ? this.animEnd[0] : this.scale;
  }

  zoomToSection(name: string, animate = true): boolean {
    const n = this.core.sections.findIndex((s) => this.core.byId.get(s)!.section === name);
    if (n < 0) return false;
    this.goTo(this.bounds.get(this.core.sections[n])!, animate);
    this.stepped = [n, this.endScale()];
    this.dispatchEvent(new CustomEvent("viewchanged"));
    return true;
  }

  startAt(name: string): boolean {
    this.start = this.zoomToSection(name, false) ? name : null;
    return this.start !== null;
  }

  private sight(): Rect {
    return this.camera.inSight(this.scale, this.center, this.viewport());
  }

  currentArea(): string | null {
    const n = this.areaHere();
    return n === null ? null : this.core.byId.get(this.core.sections[n])!.section;
  }

  private areaHere(): number | null {
    this.lastArea = this.camera.areaHere(
      this.core.sections.map((s) => this.bounds.get(s)!),
      this.sight(),
      this.fitted,
      this.stepped,
      this.endScale(),
      this.anim !== null,
      this.lastArea,
    );
    return this.lastArea;
  }

  stepArea(direction: number): void {
    const n = Camera.step(this.core.sections.length, this.areaHere(), direction);
    if (n !== null) this.zoomToSection(this.core.byId.get(this.core.sections[n])!.section!);
  }

  private pan(dx: number, dy: number): void {
    this.panTo([this.center[0] - dx / this.scale, this.center[1] - dy / this.scale]);
  }

  /** Pan the view by hand. If the view moves, it no longer counts as fitted
   * or as stepped to an area. */
  private panTo(center: Point): void {
    const to = this.camera.constrain(this.scale, center, this.viewport());
    if (Math.abs(to[0] - this.center[0]) + Math.abs(to[1] - this.center[1]) <= 1e-9 * Math.max(1, Math.abs(this.center[0]))) return;
    this.zoomAnchor = null;
    this.fitted = false;
    this.stepped = null;
    this.apply(this.scale, center);
  }

  private resized(): void {
    // A view too small to show anything keeps its zoom for when it grows again.
    if (!this.camera.fitScale(this.viewport())) return;
    if (this.start) this.zoomToSection(this.start, false);
    else if (this.fitted) this.fit();
    else this.apply(this.camera.limit(this.scale, this.viewport()), this.center);
  }

  /** Convert a point in container pixels to drawing units. */
  toPlane(p: Point): Point {
    const [w, h] = this.viewport();
    return [this.center[0] + (p[0] - w / 2) / this.scale, this.center[1] + (p[1] - h / 2) / this.scale];
  }

  /** Convert a drawing point to container pixels. */
  toScreen(p: Point): Point {
    const [w, h] = this.viewport();
    return [(p[0] - this.center[0]) * this.scale + w / 2, (p[1] - this.center[1]) * this.scale + h / 2];
  }


  setLayerVisible(id: string, visible: boolean): void {
    this.layers.setVisible(id, visible);
    this.updateVisibility();
    this.placeMarks();
    this.noteHidden();
    this.dispatchEvent(new CustomEvent("layerschanged"));
  }

  private noteHidden(): void {
    const hidden = this.layers.hidden();
    this.hiddenNote.textContent = "Hidden: " + hidden.join(", ");
    this.hiddenNote.style.display = hidden.length ? "block" : "none";
  }

  private level(): number {
    return this.animLevel ?? zoomLevel(this.zoomFactor(), this.zoomSteps);
  }

  private levelAt(scale: number, fit: number): number {
    return zoomLevel(fit ? scale / fit : 1.0, this.zoomSteps);
  }

  private updateVisibility(): void {
    const level = this.level();
    for (const [id, g] of this.layerEls) {
      // A parent layer hides its children itself, so only the layer's own
      // switch and zoom count here.
      const [, , zoom, parent] = this.layers.byId.get(id)!;
      const own = this.layers.visible(id) &&
        (zoom === null || zoom === Math.min(level, this.layers.maxZoom.get(parent) ?? 0));
      this.showLayer(g, own);
    }
    for (const [region, r] of this.regions) this.showLayer(r.g, this.isShown(region));
  }

  /** Show or hide a layer or a setups region with a fade. A hidden layer
   * gets display:none so that a zoom does not lay out its texts. */
  private showLayer(g: SVGElement, on: boolean): void {
    // Setting the same display again would cost a style recalculation of the
    // whole drawing on every frame of a zoom.
    const now = this.layerShown.get(g) ?? g.style.display !== "none";
    if (now === on) return;
    this.layerShown.set(g, on);
    const running = this.fades.get(g);
    // Start from where a running fade has got to, so that the opacity does not jump.
    let from = on ? 0 : 1;
    if (running) {
      const p = Number(running.effect?.getComputedTiming().progress ?? 1);
      from = on ? 1 - p : p; // the running fade went the other way
      running.cancel();
      this.fades.delete(g);
    }
    if (!this.fading || this.animationMs <= 0 || typeof g.animate !== "function") {
      g.style.display = on ? "" : "none";
      return;
    }
    g.style.display = "";
    const fade = g.animate([{ opacity: from }, { opacity: on ? 1 : 0 }], {
      duration: FADE_MS * Math.abs((on ? 1 : 0) - from),
      easing: "ease-in-out",
    });
    this.fades.set(g, fade);
    fade.onfinish = () => {
      if (this.fades.get(g) !== fade) return;
      this.fades.delete(g);
      if (!on) g.style.display = "none";
    };
  }

  /** Return whether the marker of an element shows. The marker also shows
   * for a detail that this zoom does not draw, unless the user switched its
   * layer off or another element that is drawn carries the marker. */
  private markShown(id: string): boolean {
    if (this.isShown(id)) return true;
    const s = this.byId.get(id)!;
    return (
      !s.hidden &&
      this.layers.switchedOn(s.layer) &&
      !this.core.markSiblings(id).some((j) => this.isShown(j))
    );
  }

  private isShown(id: string): boolean {
    const s = this.byId.get(id)!;
    return !s.hidden && this.core.shown(id) && this.layers.shown(s.layer, this.level());
  }


  /** Place all markers again after the view, the banner or the layers change. */
  private placeMarks(): void {
    for (const i of new Set([...this.marks.keys(), ...this.markEls.keys()])) this.placeMark(i);
  }

  /** Draw, move or remove the marker of one element. */
  private placeMark(i: string): void {
    const state = this.marks.get(i);
    const old = this.markEls.get(i);
    const where = state === undefined || this.bannerShown() || !this.markShown(i) ? null : this.markPlace(i);
    if (where === null) {
      old?.remove();
      this.markEls.delete(i);
      return;
    }
    const [at, size] = where;
    const key = `${state}:${size}`;
    let g = old;
    if (!g || g.dataset.key !== key) {
      old?.remove();
      g = markerSvg(state!, this.core.byId.get(i)!.isText ? size / 2 + 6 : 0, 0, size);
      g.dataset.mark = i;
      g.dataset.key = key;
      this.markLayer.appendChild(g);
      this.markEls.set(i, g);
    }
    g.setAttribute("transform", `translate(${at[0]} ${at[1]}) scale(${1 / this.scale})`);
  }

  /** Return where the marker of element i goes and its size. Return null
   * for a text whose shape is in sight, because the shape carries the marker. */
  private markPlace(i: string): [Point, number] | null {
    const [x, y, w, h] = this.bounds.get(i)!;
    const real: Rect = [x + PAD, y + PAD, w - 2 * PAD, h - 2 * PAD];
    if (this.core.byId.get(i)!.isText) {
      const sight = this.sight();
      const shapeInSight = this.core
        .markSiblings(i)
        .some((j) => !this.core.byId.get(j)!.isText && this.isShown(j) && intersects(sight, this.bounds.get(j)!));
      return shapeInSight ? null : [[real[0] + real[2], real[1] + real[3] / 2], MARK_PX];
    }
    const pixels = this.scale * Math.min(real[2], real[3]);
    if (pixels < MARK_PX) {
      return [[real[0] + real[2] / 2, real[1] + real[3] / 2], Math.max(MIN_MARK_PX, Math.min(MARK_PX, pixels + 6))];
    }
    return [[real[0] + real[2], real[1]], MARK_PX];
  }

  /** Place the markers of these elements and of the other elements of their models. */
  private placeMarksOf(ids: string[]): void {
    const todo = new Set(ids);
    for (const i of ids) {
      const model = this.core.byId.get(i)?.model;
      for (const j of (model && this.core.byModel.get(model)) || []) todo.add(j);
    }
    for (const i of todo) this.placeMark(i);
  }

  /** Add the outline of an area, which shows in the colour of its worst
   * fault or warning. */
  private makeOutline(section: string): void {
    const outline = el("rect", { style: "fill:none;stroke-width:3;display:none", "vector-effect": "non-scaling-stroke" }, this.outlines);
    outline.dataset.section = section;
  }

  private summarise(): void {
    if (!this.core.areasChanged()) return;
    this.placeOutlines();
    this.dispatchEvent(new CustomEvent("areaschanged"));
  }

  private placeOutlines(): void {
    for (const outline of Array.from(this.outlines.children) as SVGRectElement[]) {
      const section = outline.dataset.section!;
      const [, outlined] = this.core.summary(section);
      if (!outlined || this.bannerShown()) {
        outline.style.display = "none";
        continue;
      }
      const [x, y, w, h] = this.bounds.get(section)!;
      Object.entries({ x, y, width: w, height: h }).forEach(([a, v]) => outline.setAttribute(a, String(v)));
      outline.style.stroke = this.core.palette[outlined] ?? "none";
      outline.style.display = "";
    }
  }


  private drawRegion(region: string, r: Region): void {
    r.g.replaceChildren();
    r.cells = new Map();
    r.values = new Map();
    const [bx, by, bw, bh] = this.bounds.get(region)!;
    const [x, y, w, h] = [bx + PAD, by + PAD, bw - 2 * PAD, bh - 2 * PAD];
    const ROW = 17, CELL = 220;
    const text = (tx: number, ty: number, s: string, style: string) => {
      const t = el("text", { x: tx, y: ty, "dominant-baseline": "central", style }, r.g);
      t.textContent = s;
      return t;
    };
    if (!r.blocks.length) {
      text(x, y + ROW / 2, r.filled ? "None of these setups is loaded" : "Not known yet which of these setups NICOS runs", "font:11px sans-serif;fill:#6b747d");
      return;
    }
    const cols = Math.max(1, Math.floor(w / CELL));
    const cw = w / cols;
    let cy = y;
    for (const [title, devices] of r.blocks) {
      if (cy + 2 * ROW > y + h) break;
      text(x, cy + ROW / 2, title, "font:bold 14px sans-serif;fill:#1d242b");
      cy += ROW + 3;
      devices.forEach(([model, name], k) => {
        if (k % cols === 0 && k) cy += ROW;
        if (cy + ROW > y + h) return;
        const cx = x + (k % cols) * cw;
        r.cells.set(model, [...(r.cells.get(model) ?? []), [cx, cy, cw - 8, ROW]]);
        const state = this.core.states.get(model) ?? null;
        let shift = 0;
        if (state !== null && MARKS[state]) {
          r.g.appendChild(markerSvg(state, cx + 6, cy + ROW / 2, 10));
          shift = 14;
        }
        text(cx + shift, cy + ROW / 2, name, "font:11px sans-serif;fill:#4b5661");
        const ink = state !== null ? (this.core.textPalette[state] ?? "#1d242b") : "#1d242b";
        const value = text(cx + cw * 0.55, cy + ROW / 2, this.core.dynamicText.get(model) ?? "–", `font:bold 12px monospace;fill:${ink}`);
        r.values.set(model, [...(r.values.get(model) ?? []), value]);
      });
      cy += ROW + 4;
    }
  }


  /** Zoom to a device and ring it for a moment. Return false if the device
   * is not drawn. */
  showDevice(device: string, animate = true): boolean {
    const name = device.trim().toLowerCase();
    const rects: Rect[] = [];
    for (const [model, ids] of this.core.byModel) {
      if (model.split("/", 1)[0].toLowerCase() !== name) continue;
      for (const i of ids) if (this.isShown(i) || this.layers.visible(this.byId.get(i)!.layer ?? "")) rects.push(this.bounds.get(i)!);
    }
    for (const r of this.regions.values()) {
      for (const [model, cells] of r.cells) if (model.split("/", 1)[0].toLowerCase() === name) rects.push(...cells);
    }
    if (!rects.length) return false;
    let [x1, y1, x2, y2] = [Infinity, Infinity, -Infinity, -Infinity];
    for (const [x, y, w, h] of rects) [x1, y1, x2, y2] = [Math.min(x1, x), Math.min(y1, y), Math.max(x2, x + w), Math.max(y2, y + h)];
    const margin = Math.max(x2 - x1, y2 - y1, this.camera.drawing[3] / 6);
    this.goTo([x1 - margin, y1 - margin, x2 - x1 + 2 * margin, y2 - y1 + 2 * margin], animate);
    const centre: Point = [(x1 + x2) / 2, (y1 + y2) / 2];
    const here = this.core.sections.findIndex((s) => contains(this.bounds.get(s)!, centre));
    if (here >= 0) this.stepped = [here, this.endScale()];
    this.ring?.remove();
    this.ring = el("rect", { x: x1 - 4, y: y1 - 4, width: x2 - x1 + 8, height: y2 - y1 + 8, style: "fill:none;stroke:#1565c0;stroke-width:3", "vector-effect": "non-scaling-stroke" }, this.overlay);
    const ring = this.ring;
    if (this.ringTimer !== null) clearTimeout(this.ringTimer);
    this.ringTimer = window.setTimeout(() => ring.remove(), 2500);
    this.dispatchEvent(new CustomEvent("viewchanged"));
    return true;
  }


  /** Return what a click at `p` in container pixels hits, a model or else an area. */
  targetAt(p: Point): { model: string | null; id: string | null } {
    const at = this.toPlane(p);
    // Measure the changed texts near the pointer now. A text may have grown,
    // so the search extends its old width on both sides plus MIN_TARGET pixels.
    const near = MIN_TARGET / this.scale;
    for (const i of [...this.unmeasured]) {
      const [x, y, w, h] = this.bounds.get(i) ?? [0, 0, 0, 0];
      if (at[0] >= x - w - near && at[0] <= x + 2 * w + near && at[1] >= y - near && at[1] <= y + h + near) {
        this.unmeasured.delete(i);
        this.remeasure(i);
      }
    }
    for (const [region, r] of this.regions) {
      if (!this.isShown(region)) continue;
      for (const [model, cells] of r.cells) if (cells.some((c) => contains(c, at))) return { model, id: null };
    }
    const candidates: Candidate[] = [];
    for (const [i, s] of this.byId) {
      const item = this.core.byId.get(i)!;
      if (!(item.model || item.section) || !this.isShown(i)) continue;
      const [x, y, w, h] = this.bounds.get(i)!;
      if (!w && !h) continue;
      const [sx, sy] = this.toScreen([x, y]);
      const [ex, ey] = this.toScreen([x + w, y + h]);
      const real: Rect = [x + PAD, y + PAD, w - 2 * PAD, h - 2 * PAD];
      const [cx, cy] = this.toScreen([real[0] + real[2] / 2, real[1] + real[3] / 2]);
      candidates.push({
        id: i,
        screen: [Math.floor(sx), Math.floor(sy), Math.ceil(ex) - Math.floor(sx), Math.ceil(ey) - Math.floor(sy)],
        on: contains(real, at),
        distance: Math.abs(cx - p[0]) + Math.abs(cy - p[1]),
        z: s.index,
        isModel: item.model !== null,
      });
    }
    const hit = pick(p, candidates);
    return hit === null ? { model: null, id: null } : { model: this.core.byId.get(hit)!.model, id: hit };
  }

  private local(e: MouseEvent): Point {
    const r = this.container.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  /** Show the tooltip of the model under the pointer. An area has no
   * tooltip, because the areas cover the whole drawing. */
  private setHover(model: string | null, at: Point | null): void {
    this.svg.style.cursor = model !== null ? "pointer" : "";
    const tip = model !== null && at ? this.core.tooltip(model) : "";
    if (tip && at) {
      this.tip.innerHTML = tip;
      this.tip.style.left = `${at[0] + 14}px`;
      this.tip.style.top = `${at[1] + 18}px`;
      this.tip.style.display = "block";
    } else this.tip.style.display = "none";
    if (model !== this.hover) {
      this.hover = model;
      this.dispatchEvent(new CustomEvent("hover", { detail: model ?? "" }));
    }
  }

  /** Remove the listeners, the resize observer and the timers before a new
   * drawing replaces this one in the same container. */
  destroy(): void {
    for (const undo of this.cleanup.splice(0)) undo();
    this.stopAnimation();
    if (this.ringTimer !== null) clearTimeout(this.ringTimer);
    if (this.measuring !== null) {
      cancelAnimationFrame(this.measuring);
      clearTimeout(this.measuring);
    }
  }

  private on(target: EventTarget, type: string, handler: (e: any) => void, options?: AddEventListenerOptions): void {
    target.addEventListener(type, handler, options);
    this.cleanup.push(() => target.removeEventListener(type, handler, options));
  }

  private endPress(): void {
    this.press = null;
    this.panning = false;
    this.svg.style.cursor = "";
  }

  private listen(): void {
    const svg = this.svg as unknown as HTMLElement;
    this.on(svg, "pointerdown", (e) => {
      this.start = null;
      if (this.anim !== null) {
        this.stopAnimation();
        this.fitted = false;
        this.apply(this.scale, this.center);
      }
      const [x, y] = this.local(e);
      this.press = { x, y, button: e.button, center: [...this.center] as Point };
      svg.setPointerCapture(e.pointerId); // so that a drag goes on outside the drawing
      this.container.focus();
    });
    this.on(svg, "pointermove", (e) => {
      const p = this.local(e);
      if (this.press && e.buttons === 0) this.endPress(); // the button was released outside the page
      if (this.press && (this.press.button === 0 || this.press.button === 1)) {
        const [dx, dy] = [p[0] - this.press.x, p[1] - this.press.y];
        if (this.panning || Math.abs(dx) + Math.abs(dy) >= DRAG_PX) {
          if (!this.panning) {
            this.panning = true;
            this.setHover(null, null);
            svg.style.cursor = "grabbing";
          }
          const c = this.press.center;
          this.panTo([c[0] - dx / this.scale, c[1] - dy / this.scale]);
        }
        return;
      }
      this.setHover(this.targetAt(p).model, p);
    });
    this.on(svg, "pointerup", (e) => {
      const p = this.local(e);
      const press = this.press;
      this.dragged = this.panning || (press !== null && Math.abs(p[0] - press.x) + Math.abs(p[1] - press.y) >= DRAG_PX);
      this.endPress();
      if (!press || this.dragged) return;
      const t = this.targetAt(p);
      if (e.button === 0 && (t.model || t.id)) {
        if (t.model) this.dispatchEvent(new CustomEvent("activate", { detail: t.model }));
        else this.zoomToSection(this.core.byId.get(t.id!)!.section!);
      } else if (e.button === 2 && t.model) {
        this.dispatchEvent(new CustomEvent("menu", { detail: { model: t.model, x: e.clientX, y: e.clientY } }));
      }
    });
    this.on(svg, "contextmenu", (e) => e.preventDefault());
    // A link in the drawing never leaves the page, because in the NICOS GUI
    // that would replace the synoptic. A link to "#<area>" shows that area.
    this.on(svg, "click", (e) => {
      const a = (e.target as Element).closest("a");
      if (!a) return;
      e.preventDefault();
      const href = a.getAttribute("href") ?? a.getAttributeNS(XLINK, "href") ?? "";
      if (href.startsWith("#") && !this.dragged) this.zoomToSection(decodeURIComponent(href.slice(1)));
    });
    this.on(svg, "pointercancel", () => this.endPress());
    this.on(svg, "dblclick", (e) => {
      const p = this.local(e);
      const t = this.targetAt(p);
      if (!t.model && !t.id) this.zoomBy(2, p, true);
    });
    this.on(svg, "pointerleave", () => this.setHover(null, null));
    this.on(
      svg,
      "wheel",
      (e) => {
        e.preventDefault();
        const notch = e.deltaMode === 1 ? 3 : e.deltaMode === 2 ? 1 / 120 : 100 / 120; // deltaY units per 120th of a notch
        if (e.shiftKey || (!e.deltaY && e.deltaX)) {
          this.pan(-(e.deltaX || e.deltaY) / 2, 0);
          return;
        }
        this.start = null;
        this.zoomBy(WHEEL_STEP ** (-e.deltaY / (120 * notch)), this.local(e));
      },
      { passive: false },
    );
    this.on(this.container, "keydown", (e) => {
      this.start = null;
      const step = this.viewport()[0] / 10;
      const keys: Record<string, () => void> = {
        "+": () => this.zoomBy(2, undefined, true),
        "=": () => this.zoomBy(2, undefined, true),
        "-": () => this.zoomBy(0.5, undefined, true),
        "0": () => this.fit(true),
        Home: () => this.fit(true),
        ArrowLeft: () => this.pan(step, 0),
        ArrowRight: () => this.pan(-step, 0),
        ArrowUp: () => this.pan(0, step),
        ArrowDown: () => this.pan(0, -step),
        PageDown: () => this.stepArea(1),
        PageUp: () => this.stepArea(-1),
        F1: () => this.toggleHelp(),
        Escape: () => this.help?.style.display === "block" && this.toggleHelp(),
      };
      const action = keys[e.key];
      if (action) {
        e.preventDefault();
        action();
      }
    });
  }


  private makeButtons(): HTMLDivElement {
    const strip = this.div(
      `position:absolute;right:0;bottom:10px;width:${BUTTONS_PX}px;display:flex;flex-direction:column;align-items:center;gap:4px;z-index:2`,
    );
    for (const [text, tip, action] of [
      ["+", "Zoom in (+)", () => this.zoomBy(2, undefined, true)],
      ["−", "Zoom out (−)", () => this.zoomBy(0.5, undefined, true)],
      ["⤢", "Show all (0)", () => this.fit(true)],
      ["?", "What the drawing shows, and how to move around (F1)", () => this.toggleHelp()],
    ] as Array<[string, string, () => void]>) {
      const b = document.createElement("button");
      b.textContent = text;
      b.title = tip;
      b.setAttribute(
        "style",
        "width:28px;height:28px;background:#fff;color:#333;border:1px solid #c8c8c8;border-radius:4px;font-size:16px;padding:0;cursor:default",
      );
      b.addEventListener("click", action);
      strip.appendChild(b);
    }
    return strip;
  }

  toggleHelp(): void {
    if (!this.help) {
      this.help = this.div(
        `position:absolute;right:${BUTTONS_PX + 8}px;bottom:10px;background:#fff;border:1px solid #5f6b76;` +
          "border-radius:6px;padding:10px 14px;font:13px sans-serif;color:#1d242b;display:none;z-index:3",
      );
      const title = (text: string) => {
        const t = document.createElement("div");
        t.style.cssText = "font-weight:bold;margin:2px 0 6px";
        t.textContent = text;
        this.help!.appendChild(t);
      };
      title("States");
      for (const [state, text] of HELP_STATES) {
        const row = document.createElement("div");
        row.style.cssText = "display:flex;align-items:center;gap:10px;margin:4px 0";
        const icon = document.createElementNS(SVGNS, "svg") as SVGSVGElement;
        icon.setAttribute("width", "22");
        icon.setAttribute("height", "20");
        if (state !== null && MARKS[state]) icon.appendChild(markerSvg(state, 11, 10, 16));
        else {
          const sample: Record<string, string> = {
            busy: "fill:#cfd5db;stroke:#46515c;stroke-dasharray:3,2",
            absent: "fill:none;stroke:#b9c0c7;stroke-dasharray:1,2",
            nowhere: "fill:#e3e6e9;stroke:#46515c;stroke-dasharray:1.5,1.5",
            off: "fill:none;stroke:#46515c",
          };
          el("rect", { x: 1, y: 2, width: 20, height: 16, rx: 2, style: `${sample[state ?? ""] ?? "fill:#cfd5db;stroke:#46515c"};stroke-width:1.4` }, icon);
        }
        row.append(icon as unknown as Node, text);
        this.help.appendChild(row);
      }
      title("Controls");
      const table = document.createElement("div");
      table.style.cssText = "display:grid;grid-template-columns:auto auto;gap:4px 12px";
      for (const [key, text] of HELP_CONTROLS) {
        const k = document.createElement("b");
        k.textContent = key;
        const t = document.createElement("span");
        t.textContent = text;
        table.append(k, t);
      }
      this.help.appendChild(table);
    }
    this.help.style.display = this.help.style.display === "block" ? "none" : "block";
  }
}

/** AreaBar shows a tile with the counts of each area. */
export class AreaBar {
  readonly element: HTMLDivElement;
  private synoptic: BrowserSynoptic;
  private names: string | null = null; // the area names that the tiles were built for
  private tiles = new Map<string, { tile: HTMLDivElement; drawn: string }>();

  constructor(synoptic: BrowserSynoptic) {
    this.synoptic = synoptic;
    this.element = document.createElement("div");
    this.element.style.cssText = "display:flex;gap:6px;padding:4px;font:bold 14px sans-serif";
    synoptic.addEventListener("areaschanged", () => this.update());
    synoptic.addEventListener("viewchanged", () => this.update());
    this.update();
  }

  /** Update the tiles in place. A tile replaced between the press and the
   * release of a click would lose the click, and the view changes on every
   * frame of a zoom. */
  update(): void {
    const areas = this.synoptic.core.areaCounts();
    const names = areas.map(([name]) => name).join("\n");
    if (names !== this.names) {
      this.names = names;
      this.tiles = new Map();
      this.element.replaceChildren();
      for (const [name, title] of areas) {
        const tile = document.createElement("div");
        tile.dataset.area = name;
        tile.append(title, document.createElement("span"));
        tile.addEventListener("click", () => this.synoptic.zoomToSection(name));
        // Build the tooltip on hover, because states change far more often.
        tile.addEventListener("pointerenter", () => (tile.title = this.describe(name, title)));
        this.element.appendChild(tile);
        this.tiles.set(name, { tile, drawn: "" });
      }
    }
    const current = this.synoptic.currentArea();
    for (const [name, title, counts] of areas) {
      const t = this.tiles.get(name)!;
      const key = JSON.stringify([counts, name === current]);
      if (key === t.drawn) continue;
      t.drawn = key;
      const tile = t.tile;
      const worst = OUTLINED.find((s) => counts[s]);
      const fill = worst ? (this.synoptic.core.palette[worst] ?? "#e3e6e9") : "#e3e6e9";
      tile.style.cssText =
        `flex:1;display:flex;align-items:center;justify-content:space-between;padding:4px 8px;` +
        `border-radius:4px;cursor:pointer;background:${fill};color:${worst ? "#fff" : "#1d242b"};` +
        `border-bottom:3px solid ${name === current ? "#1d242b" : "transparent"}`;
      if (tile.matches(":hover")) tile.title = this.describe(name, title);
      const badge = tile.lastChild as HTMLSpanElement;
      badge.replaceChildren();
      for (const state of ["error", "warn", "unknown"]) {
        if (!counts[state]) continue;
        const icon = document.createElementNS(SVGNS, "svg") as SVGSVGElement;
        icon.setAttribute("width", "16");
        icon.setAttribute("height", "16");
        icon.style.verticalAlign = "middle";
        icon.appendChild(markerSvg(state, 8, 8, 14));
        badge.append(icon as unknown as Node, ` ${counts[state]} `);
      }
    }
  }

  /** Return the tooltip of an area tile, which lists what needs attention, worst first. */
  private describe(name: string, title: string): string {
    const words: Record<string, string> = { error: "Fault", warn: "Warning", unknown: "No data", busy: "Moving" };
    const things = this.synoptic.core.areaThings(name);
    if (!things.length) return `${title}: all well`;
    return [title, ...things.map(([state, thing]) => `${words[state] ?? state}: ${thing}`)].join("\n");
  }
}
