/**
 * The rules of the synoptic without any DOM. The renderer measures the
 * drawing, builds a Synoptic from the measured elements, passes the data on
 * and draws what `look` and `place` return. The JSON files in
 * test/nicos_ess/gui/synoptic/cases describe the rules.
 *
 * Use only erasable TypeScript syntax (no enums, namespaces or decorators),
 * because node and build.mts strip the types without compiling.
 */

export type State = string | null;
export type Point = [number, number];
export type Style = Array<[string, string]>;
export type Rect = [number, number, number, number];
export type Size = [number, number];

export const DEFAULT_PALETTE: Record<string, string | null> = {
  warn: "#f57c00",
  busy: null,
  error: "#d32f2f",
  notreached: "#d32f2f",
  disabled: "#c4c9ce",
  unknown: "#e3e6e9",
  absent: "none",
};
const TEXT_PALETTE: Record<string, string | null> = {
  warn: "#b35c00",
  busy: null,
  error: "#c62828",
  notreached: "#c62828",
  disabled: "#6b747d",
  unknown: "#6b747d",
  absent: "#a3abb3",
};
const QUIET: Record<string, Style> = {
  busy: [["stroke-dasharray", "5,3"]],
  absent: [
    ["stroke-opacity", "0.35"],
    ["stroke-dasharray", "2,3"],
  ],
};
const NOWHERE: Style = [["stroke-dasharray", "2,2"]];
// Each state that needs attention has a marker of [shape, fill, glyph colour,
// glyph]. The shape and the glyph tell the states apart without colour.
export const MARKS: Record<string, [string, string, string, string]> = {
  error: ["diamond", "#d32f2f", "#ffffff", "!"],
  notreached: ["diamond", "#d32f2f", "#ffffff", "!"],
  warn: ["triangle", "#f57c00", "#1a1a1a", "!"],
  unknown: ["square", "#6b747d", "#ffffff", "?"],
};
const MARKED = Object.keys(MARKS);
const SUMMARY_ORDER = ["error", "warn", "unknown"];
const SEVERITY = [...SUMMARY_ORDER, "busy"];
export const OUTLINED = ["error", "warn"];

function severity(state: string): number {
  return SEVERITY.indexOf(state === "notreached" ? "error" : state);
}

/** A track moves an element along a rail or turns it about a pivot. */
export interface Track {
  rail: string;
  low: number;
  high: number;
  states: Record<string, number>;
  model: string | null;
  turn: number | null;
}

function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** Return how far `value` puts the element along its rail, from 0 to 1, or null. */
export function fraction(track: Track, value: unknown): number | null {
  if (typeof value === "string") {
    return Object.prototype.hasOwnProperty.call(track.states, value) ? track.states[value] : null;
  }
  if (!isNumber(value)) return null;
  if (Object.keys(track.states).length || track.high === track.low) return null;
  return Math.min(1, Math.max(0, (value - track.low) / (track.high - track.low)));
}

/** Return the angle in degrees by which `value` turns the element, or null. */
export function angle(track: Track, value: unknown): number | null {
  if (track.turn === null || !isNumber(value)) return null;
  return track.turn * value;
}

export interface Element {
  id: string;
  model: string | null;
  section: string | null;
  title: string | null;
  group: string | null;
  isText: boolean;
  hasText: boolean;
  hollow: string[];
  show: string[];
  optional: boolean;
  track: Track | null;
  bounds: Rect;
  rail: [Point, Point] | null;
  holder: string | null;
  pivot: Point | null;
}

export interface Look {
  fill: string | null;
  style: Style | null;
  text: string | null;
  mark: string | null;
  shown: boolean;
}

export interface Place {
  offset: Point;
  rotation: number;
  pivot: Point | null;
}

function center(b: Rect): Point {
  return [b[0] + b[2] / 2, b[1] + b[3] / 2];
}

export function contains(b: Rect, p: Point): boolean {
  return b[0] <= p[0] && p[0] <= b[0] + b[2] && b[1] <= p[1] && p[1] <= b[1] + b[3];
}

export function intersects(a: Rect, b: Rect): boolean {
  return a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3];
}

function push<K, V>(map: Map<K, V[]>, key: K, value: V): void {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

/** Return the most severe state, or the first of equally severe ones. */
function worstOf(states: string[]): string | null {
  let worst: string | null = null;
  for (const s of states) if (worst === null || severity(s) < severity(worst)) worst = s;
  return worst;
}

// JavaScript compares strings by UTF-16 code unit and Python by code point.
// Sorting by code point gives the same order as the Python side.
function byCodePoint(a: string, b: string): number {
  const x = Array.from(a), y = Array.from(b);
  for (let k = 0; k < Math.min(x.length, y.length); k++) {
    const d = x[k].codePointAt(0)! - y[k].codePointAt(0)!;
    if (d) return d;
  }
  return x.length - y.length;
}

function sorted(items: Iterable<string>): string[] {
  return [...items].sort(byCodePoint);
}

export class Synoptic {
  elements: Element[];
  palette: Record<string, string | null>;
  textPalette: Record<string, string | null>;
  warnings: string[] = [];
  byId = new Map<string, Element>();
  byModel = new Map<string, string[]>();
  groups = new Map<string, string>(); // the group of each model
  groupShapes = new Map<string, string[]>();
  optional = new Set<string>();
  sections: string[] = [];
  states = new Map<string, State>();
  off = new Set<string>();
  texts = new Map<string, string | null>();
  dynamic = new Map<string, string[]>(); // the setups regions that list each model
  dynamicText = new Map<string, string | null>();
  tooltips = new Map<string, string>();
  banner = false;
  byTrack = new Map<string, string[]>();
  carrier = new Map<string, string>();
  carried = new Map<string, string[]>();
  private areas = new Map<string, string[]>();
  private lastSummary: string | null = null;
  private changed = false;
  private offsets = new Map<string, Point>();
  private rotations = new Map<string, number>();
  private worst = new Map<string, Map<string, string>>();
  private counts = new Map<string, Map<string, number>>();
  // The area counts are recounted when they are next read, so that a batch
  // of states counts once.
  private stale = true;

  constructor(elements: Element[], palette = DEFAULT_PALETTE, textPalette = TEXT_PALETTE) {
    this.elements = elements;
    this.palette = { ...palette };
    this.textPalette = { ...textPalette };
    for (const e of elements) {
      this.byId.set(e.id, e);
      if (e.model) push(this.byModel, e.model, e.id);
      if (e.model && e.group) this.groups.set(e.model, e.group);
      if (e.group && !e.isText) push(this.groupShapes, e.group, e.id);
      if (e.optional && e.model) this.optional.add(e.model);
      if (e.section) this.sections.push(e.id);
    }
    this.placeTracks();
    if (this.sections.length) {
      for (const model of sorted(this.byModel.keys())) {
        if (!this.areasOf(model).length) {
          this.warnings.push(
            `model=${model} is drawn in no area (section): its faults are not counted`,
          );
        }
      }
    }
  }

  private el(id: string): Element {
    return this.byId.get(id)!;
  }

  private placeTracks(): void {
    for (const e of this.elements) {
      if (e.track === null) continue;
      const driver = e.track.model ?? e.model;
      if (driver === null) continue;
      push(this.byTrack, driver, e.id);
      const holder = e.holder ? this.byId.get(e.holder) : undefined;
      if (
        e.track.turn === null &&
        holder !== undefined &&
        holder.id !== e.id &&
        holder.track !== null &&
        holder.track.turn === null
      ) {
        this.carrier.set(e.id, holder.id);
        push(this.carried, holder.id, e.id);
      }
    }
    for (const e of this.elements) {
      const seen = new Set([e.id]);
      let holder = this.carrier.get(e.id);
      while (holder !== undefined && !seen.has(holder)) {
        seen.add(holder);
        holder = this.carrier.get(holder);
      }
      if (holder === e.id) {
        this.warnings.push(
          `track=${e.track!.rail}: the rails carry each other in a loop; this one is drawn fixed`,
        );
        const was = this.carrier.get(e.id)!;
        this.carrier.delete(e.id);
        const riders = this.carried.get(was)!;
        riders.splice(riders.indexOf(e.id), 1);
      }
    }
  }

  get models(): string[] {
    return sorted(new Set([...this.byModel.keys(), ...this.byTrack.keys()]));
  }

  setState(model: string, state: State): string[] | null {
    if (!(this.byModel.has(model) || this.dynamic.has(model) || this.byTrack.has(model))) {
      return null;
    }
    if (state !== null && !Object.prototype.hasOwnProperty.call(this.palette, state)) state = "unknown";
    if (this.states.has(model) && this.states.get(model) === state) return null;
    this.states.set(model, state);
    this.stale = true;
    const ids = this.affected(model);
    for (const i of this.markIds(model)) if (!ids.includes(i)) ids.push(i);
    return ids;
  }

  private affected(model: string): string[] {
    const group = this.groups.get(model);
    const ids = [...(this.byModel.get(model) ?? [])];
    for (const i of (group && this.groupShapes.get(group)) || []) {
      if (!ids.includes(i)) ids.push(i);
    }
    const riding = [...(this.byTrack.get(model) ?? [])];
    const seen = new Set<string>();
    while (riding.length) {
      const i = riding.shift()!; // shift keeps the drawing order
      if (seen.has(i)) continue;
      seen.add(i);
      if (!ids.includes(i)) ids.push(i);
      riding.push(...(this.carried.get(i) ?? []));
    }
    return ids;
  }

  setText(model: string, text: string | null): [string[], string[]] {
    const before = this.texts.get(model) ?? null;
    if (this.dynamic.has(model)) this.dynamicText.set(model, text);
    this.texts.set(model, text);
    const own = this.byModel.get(model) ?? [];
    const hollow = own.some((i) => text !== null && this.el(i).hollow.includes(text));
    const was = this.off.has(model);
    if (hollow) this.off.add(model);
    else this.off.delete(model);
    const texts = own.filter((i) => this.el(i).hasText);
    const restyle = hollow !== was ? this.affected(model) : [];
    for (const i of own) {
      const show = this.el(i).show;
      if (show.length && show.includes(text ?? "") !== show.includes(before ?? "") && !restyle.includes(i)) {
        restyle.push(i);
      }
    }
    return [texts, restyle];
  }

  setPosition(model: string, value: unknown): string[] {
    const moved: string[] = [];
    for (const i of this.byTrack.get(model) ?? []) {
      const e = this.el(i);
      if (e.track!.turn !== null) {
        const a = angle(e.track!, value);
        if (a !== null && e.pivot !== null) {
          this.rotations.set(i, a);
          moved.push(i);
        }
        continue;
      }
      if (e.rail === null) continue;
      const f = fraction(e.track!, value);
      if (f !== null) {
        const [[x1, y1], [x2, y2]] = e.rail;
        this.offsets.set(i, [(x2 - x1) * f, (y2 - y1) * f]);
        this.riders(i, moved);
      }
    }
    return moved;
  }

  private riders(i: string, moved: string[]): void {
    if (!moved.includes(i)) moved.push(i);
    for (const rider of this.carried.get(i) ?? []) this.riders(rider, moved);
  }

  setBanner(shown: boolean): void {
    this.banner = shown;
    this.stale = true;
  }

  setListed(region: string, models: string[]): void {
    const listed = new Set(models);
    for (const [model, regions] of [...this.dynamic]) {
      if (!regions.includes(region) || listed.has(model)) continue;
      regions.splice(regions.indexOf(region), 1);
      this.areas.delete(model);
      if (!regions.length) {
        this.dynamic.delete(model);
        this.dynamicText.delete(model);
        if (!this.byModel.has(model)) this.states.delete(model);
      }
    }
    for (const model of sorted(listed)) {
      if (!this.dynamic.has(model)) this.dynamic.set(model, []);
      const regions = this.dynamic.get(model)!;
      if (!regions.includes(region)) {
        regions.push(region);
        this.areas.delete(model);
      }
    }
    this.stale = true;
  }

  setTooltip(model: string, text: string): void {
    this.tooltips.set(model, text);
  }

  tooltip(model: string): string {
    return this.tooltips.get(model) ?? model;
  }

  private groupStates(group: string): State[] {
    return [...this.groups].filter(([, g]) => g === group).map(([m]) => this.states.get(m) ?? null);
  }

  groupState(group: string): State {
    const states = this.groupStates(group);
    const marked = states.filter((s): s is string => s !== null && MARKED.includes(s));
    if (marked.length) return worstOf(marked);
    return states.includes("busy") ? "busy" : null;
  }

  private shapeGroup(i: string): string | null {
    const e = this.el(i);
    return e.group && !e.isText ? e.group : null;
  }

  look(i: string): Look {
    const e = this.el(i);
    const own = e.model !== null ? (this.states.get(e.model) ?? null) : null;
    let state = own;
    const group = this.shapeGroup(i);
    if (group !== null) {
      const worst = this.groupState(group);
      if ((worst !== null && MARKED.includes(worst)) || own === null) state = worst;
    }
    const palette = e.isText ? this.textPalette : this.palette;
    let fill = state !== null ? (palette[state] ?? null) : null;
    if (fill === null && e.hollow.length && e.model !== null && this.off.has(e.model)) {
      fill = "none";
    }
    // An instrument can set palette.ok to colour the shapes of what is OK or
    // moving. Without it these shapes keep the drawing's own colours.
    if (fill === null && !e.isText && e.model !== null && (state === null || state === "busy")) {
      fill = this.palette.ok ?? null;
    }
    let quiet: Style | null = !e.isText && state !== null ? (QUIET[state] ?? null) : null;
    if (this.placeUnknown(i)) {
      if (e.isText) fill = fill || this.textPalette["unknown"];
      else quiet = [...new Map([...(quiet ?? []), ...NOWHERE])];
    }
    const text = e.hasText && e.model !== null ? (this.texts.get(e.model) ?? null) : null;
    return { fill, style: quiet, text, mark: this.mark(i), shown: this.shown(i) };
  }

  /** Return whether the element shows. A show= sign such as "beam blocked"
   * shows only while its model's value is one of its words. */
  shown(i: string): boolean {
    const e = this.el(i);
    if (!e.show.length) return true;
    const text = e.model !== null ? (this.texts.get(e.model) ?? null) : null;
    return text !== null && e.show.includes(text);
  }

  placeUnknown(i: string | undefined): boolean {
    while (i !== undefined) {
      const e = this.el(i);
      const driver = e.track ? (e.track.model ?? e.model) : null;
      if (driver) {
        const s = this.states.get(driver);
        if (s === "unknown" || s === "absent") return true;
      }
      i = this.carrier.get(i);
    }
    return false;
  }

  mark(i: string): string | null {
    const e = this.el(i);
    // The other shapes of the device carry the marker of a show= sign.
    if (e.show.length) return null;
    const group = this.shapeGroup(i);
    if (group !== null) {
      if (this.groupShapes.get(group)![0] !== i) return null;
      return worstOf(
        this.groupStates(group).filter((s): s is string => s !== null && MARKED.includes(s)),
      );
    }
    const state = e.model ? (this.states.get(e.model) ?? null) : null;
    return state !== null && MARKED.includes(state) ? state : null;
  }

  private markIds(model: string): string[] {
    const ids = [...(this.byModel.get(model) ?? [])];
    const group = this.groups.get(model);
    if (group) {
      for (const i of (this.groupShapes.get(group) ?? []).slice(0, 1)) {
        if (!ids.includes(i)) ids.push(i);
      }
    }
    return ids;
  }

  /** Return the other elements that can carry the marker of element i. */
  markSiblings(i: string): string[] {
    const model = this.el(i).model;
    return model ? this.markIds(model).filter((j) => j !== i) : [];
  }

  place(i: string): Place {
    const e = this.el(i);
    if (e.track !== null && e.track.turn !== null) {
      return { offset: [0, 0], rotation: this.rotations.get(i) ?? 0, pivot: e.pivot };
    }
    return { offset: this.offset(i), rotation: 0, pivot: null };
  }

  private offset(i: string): Point {
    let [x, y] = this.offsets.get(i) ?? [0, 0];
    const carrier = this.carrier.get(i);
    if (carrier !== undefined) {
      const [cx, cy] = this.offset(carrier);
      x += cx;
      y += cy;
    }
    return [x, y];
  }

  /** Return the name under which an area counts the model. */
  groupOf(model: string): string {
    const group = this.groups.get(model);
    if (group) return group;
    const lower = model.toLowerCase();
    const at = lower.indexOf("/");
    const [device, key] = at < 0 ? [lower, ""] : [lower.slice(0, at), lower.slice(at + 1)];
    return ["", "value", "name", "status", "target"].includes(key) ? device : model;
  }

  areasOf(model: string): string[] {
    let areas = this.areas.get(model);
    if (areas === undefined) {
      const group = this.groups.get(model);
      const ids = [
        ...(this.byModel.get(model) ?? []),
        ...(this.dynamic.get(model) ?? []),
        ...((group && this.groupShapes.get(group)) || []),
      ];
      areas = this.sections.filter((s) =>
        ids.some((i) => i !== s && contains(this.el(s).bounds, center(this.el(i).bounds))),
      );
      this.areas.set(model, areas);
    }
    return areas;
  }

  areasChanged(): boolean {
    this.summariseIfStale();
    const changed = this.changed;
    this.changed = false;
    return changed;
  }

  private summariseIfStale(): void {
    if (this.stale) this.summarise();
  }

  private summarise(): void {
    this.stale = false;
    const worst = new Map<string, Map<string, string>>(this.sections.map((s) => [s, new Map()]));
    for (const [model, state] of this.states) {
      if (state === null || (!MARKED.includes(state) && state !== "busy")) continue;
      const key = state === "notreached" ? "error" : state;
      const thing = this.groupOf(model);
      for (const s of this.areasOf(model)) {
        const here = worst.get(s)!;
        const before = here.get(thing);
        if (before === undefined || severity(key) < severity(before)) here.set(thing, key);
      }
    }
    this.worst = worst;
    this.counts = new Map(this.sections.map((s) => [s, new Map<string, number>()]));
    for (const [s, things] of worst) {
      const counts = this.counts.get(s)!;
      for (const state of things.values()) counts.set(state, (counts.get(state) ?? 0) + 1);
    }
    const summary = JSON.stringify([
      [...worst].map(([s, t]) => [s, sorted(t.keys()).map((k) => [k, t.get(k)])]),
      this.banner,
    ]);
    if (summary !== this.lastSummary) this.changed = true;
    this.lastSummary = summary;
  }

  summary(section: string): [Array<[string, number]>, string | null] {
    if (this.banner) return [[], null];
    this.summariseIfStale();
    const here = this.counts.get(section)!;
    const counts = SUMMARY_ORDER.filter((s) => here.has(s)).map(
      (s) => [s, here.get(s)!] as [string, number],
    );
    const worst = counts.length ? counts[0][0] : null;
    return [counts, worst !== null && OUTLINED.includes(worst) ? worst : null];
  }

  areaCounts(): Array<[string, string, Record<string, number>]> {
    this.summariseIfStale();
    return this.sections.map((s) => {
      const e = this.el(s);
      return [
        e.section!,
        e.title || e.section!,
        this.banner ? {} : Object.fromEntries(this.counts.get(s) ?? []),
      ];
    });
  }

  areaThings(name: string): Array<[string, string]> {
    this.summariseIfStale();
    for (const [s, things] of this.worst) {
      if (this.el(s).section !== name) continue;
      return [...things]
        .map(([thing, state]) => [state, thing] as [string, string])
        .sort((a, b) => severity(a[0]) - severity(b[0]) || byCodePoint(a[1], b[1]));
    }
    return [];
  }

  devices(): string[] {
    return sorted(
      new Set([...this.byModel.keys(), ...this.dynamic.keys()].map((m) => m.split("/", 1)[0])),
    );
  }

  matchingDevices(query: string): string[] {
    const text = query.trim().toLowerCase();
    const devices = this.devices();
    const exact = devices.filter((d) => d.toLowerCase() === text);
    if (exact.length) return exact;
    const part = devices.filter((d) => text && d.toLowerCase().includes(text));
    if (part.length) return part;
    const words = text.replace(/_/g, " ").split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    const searchText = (device: string): string => {
      const tips = [...this.tooltips]
        .filter(([model]) => model.split("/", 1)[0].toLowerCase() === device.toLowerCase())
        .map(([, tip]) => tip.replace(/<[^>]*>/g, " "))
        .join(" ");
      return `${device} ${tips}`.replace(/_/g, " ").toLowerCase();
    };
    return devices.filter((d) => words.every((w) => searchText(d).includes(w)));
  }
}

export type LayerSpec = [string, string, number | null, string | null]; // id, label, zoom, parent

/** Layers decides which layers of the drawing show. */
export class Layers {
  layers: LayerSpec[];
  byId = new Map<string, LayerSpec>();
  maxZoom = new Map<string | null, number>();
  on = new Map<string, boolean>();

  constructor(layers: LayerSpec[]) {
    this.layers = layers;
    for (const layer of layers) {
      const [id, , zoom, parent] = layer;
      this.byId.set(id, layer);
      if (zoom !== null) this.maxZoom.set(parent, Math.max(this.maxZoom.get(parent) ?? 0, zoom));
      this.on.set(id, true);
    }
  }

  toggleable(): Array<[string, string]> {
    return this.layers
      .filter(([, label, zoom, parent]) => zoom === null && parent !== null && label.toLowerCase() !== "background")
      .map(([id, label]) => [id, label] as [string, string]);
  }

  setVisible(layerId: string, visible: boolean): void {
    this.on.set(layerId, visible);
  }

  visible(layerId: string): boolean {
    return this.on.get(layerId) ?? true;
  }

  hidden(): string[] {
    return this.toggleable()
      .filter(([id]) => !this.visible(id))
      .map(([, label]) => label);
  }

  /** Return whether the user lets this layer show at some zoom. */
  switchedOn(layerId: string | null): boolean {
    while (layerId) {
      const [id, , , parent] = this.byId.get(layerId)!;
      if (!this.visible(id)) return false;
      layerId = parent;
    }
    return true;
  }

  shown(layerId: string | null, level: number): boolean {
    while (layerId) {
      const [id, , zoom, parent] = this.byId.get(layerId)!;
      if (!this.visible(id)) return false;
      if (zoom !== null && zoom !== Math.min(level, this.maxZoom.get(parent) ?? 0)) return false;
      layerId = parent;
    }
    return true;
  }
}

export function zoomLevel(zoomFactor: number, zoomSteps: number[]): number {
  const z = zoomFactor * 0.999;
  return zoomSteps.slice(0, -1).filter((step) => z > step).length;
}

export const MIN_TARGET = 24;

export interface Candidate {
  id: string;
  screen: [number, number, number, number];
  on: boolean;
  distance: number;
  z: number;
  isModel: boolean;
}

/** Return the id of what a click at `pointer` in screen pixels hits. */
export function pick(pointer: Point, candidates: Candidate[]): string | null {
  let best: [boolean, number, string] | null = null;
  for (const c of candidates) {
    const [x, y, w, h] = c.screen;
    const gx = Math.floor(Math.max(0, MIN_TARGET - w) / 2);
    const gy = Math.floor(Math.max(0, MIN_TARGET - h) / 2);
    if (!(x - gx <= pointer[0] && pointer[0] < x + w + gx && y - gy <= pointer[1] && pointer[1] < y + h + gy)) {
      continue;
    }
    const closeness = c.on ? c.z : -1e9 - c.distance;
    // A model beats an area, then the closer element wins.
    if (
      best === null ||
      (c.isModel && !best[0]) ||
      (c.isModel === best[0] && closeness > best[1])
    ) {
      best = [c.isModel, closeness, c.id];
    }
  }
  return best ? best[2] : null;
}

const FIT_MARGIN = 2;
const ZOOM_OUT = 0.1; // the smallest zoom, relative to the whole drawing in view
const ZOOM_IN = 100; // the largest zoom, relative to the deepest zoom step
const KEEP_PX = 40; // pixels of the drawing that stay in sight after a pan

/** Camera computes the view's scale and centre without a DOM. */
export class Camera {
  drawing: Rect;
  zoomSteps: number[];

  constructor(drawing: Rect, zoomSteps: number[] = [1, 10, 100]) {
    this.drawing = drawing;
    this.zoomSteps = zoomSteps;
  }

  scaleFor(rect: Rect, viewport: Size): number {
    if (rect[2] <= 0 || rect[3] <= 0) return 0;
    const width = viewport[0] - 2 * FIT_MARGIN, height = viewport[1] - 2 * FIT_MARGIN;
    return Math.max(0, Math.min(width / rect[2], height / rect[3]));
  }

  fitScale(viewport: Size): number {
    return this.scaleFor(this.drawing, viewport);
  }

  limit(scale: number, viewport: Size): number {
    const fit = this.fitScale(viewport);
    return Math.min(Math.max(scale, fit * ZOOM_OUT), fit * this.zoomSteps[this.zoomSteps.length - 1] * ZOOM_IN);
  }

  zoomFactor(scale: number, viewport: Size): number {
    const fit = this.fitScale(viewport);
    return fit ? scale / fit : 1.0;
  }

  /** Return the view of the whole drawing, centred across and aligned to the top. */
  fit(viewport: Size): [number, Point] | null {
    const scale = this.fitScale(viewport);
    if (!scale) return null;
    const [x, y, w, h] = this.drawing;
    const halfH = viewport[1] / scale / 2;
    return [scale, [x + w / 2, 2 * halfH >= h ? y + halfH : y + h / 2]];
  }

  goTo(rect: Rect, viewport: Size): [number, Point] | null {
    if (!this.fitScale(viewport) || rect[2] <= 0 || rect[3] <= 0) return null;
    return [this.limit(this.scaleFor(rect, viewport), viewport), [rect[0] + rect[2] / 2, rect[1] + rect[3] / 2]];
  }

  isFit(scale: number, viewport: Size): boolean {
    return Math.abs(scale / this.fitScale(viewport) - 1) <= 1e-9;
  }

  /** Return the centre limited so that KEEP_PX of the drawing, or all of it
   * if it is smaller, stays in sight. Otherwise a stray drag could leave an
   * empty view. */
  constrain(scale: number, center: Point, viewport: Size): Point {
    const [x, y, w, h] = this.drawing;
    const halfW = viewport[0] / scale / 2, halfH = viewport[1] / scale / 2;
    const kx = Math.min(KEEP_PX / scale, w, halfW), ky = Math.min(KEEP_PX / scale, h, halfH);
    return [
      Math.min(Math.max(center[0], x + kx - halfW), x + w - kx + halfW),
      Math.min(Math.max(center[1], y + ky - halfH), y + h - ky + halfH),
    ];
  }

  /** Zoom by `factor` and keep the drawing point `anchor` under the screen
   * point `pointer`. */
  zoomAt(factor: number, scale: number, anchor: Point, pointer: Point, viewport: Size): [number, Point] | null {
    if (!this.fitScale(viewport)) return null;
    const target = this.limit(scale * factor, viewport);
    if (target === scale) return null;
    return [target, [anchor[0] + (viewport[0] / 2 - pointer[0]) / target, anchor[1] + (viewport[1] / 2 - pointer[1]) / target]];
  }

  /** Return the drawing point that a zoom at `pointer` keeps under the
   * pointer. While the pointer stays put, this is the point of the first zoom. */
  static anchor(previous: [Point, Point] | null, pointer: Point, here: Point): Point {
    if (previous !== null) {
      const [[px, py], point] = previous;
      if (Math.abs(px - pointer[0]) <= 2 && Math.abs(py - pointer[1]) <= 2) return point;
    }
    return here;
  }

  inSight(scale: number, center: Point, viewport: Size): Rect {
    const w = viewport[0] / scale, h = viewport[1] / scale;
    return [center[0] - w / 2, center[1] - h / 2, w, h];
  }

  /** Return the index of the area that the view shows, or null. */
  areaHere(
    sections: Rect[],
    sight: Rect,
    fit: boolean,
    stepped: [number, number] | null = null,
    endScale: number | null = null,
    moving = false,
    previous: number | null = null,
  ): number | null {
    if (stepped !== null && stepped[0] < sections.length) {
      const [n, scale] = stepped;
      const sameZoom = endScale !== null && Math.abs(endScale - scale) <= 1e-6 * scale;
      if (sameZoom && (intersects(sight, sections[n]) || moving)) return n;
    }
    if (fit) return null;
    const shares = new Map<number, number>();
    sections.forEach(([x, y, w, h], n) => {
      if (w <= 0 || h <= 0 || !intersects(sight, [x, y, w, h])) return;
      const cw = Math.min(x + w, sight[0] + sight[2]) - Math.max(x, sight[0]);
      const ch = Math.min(y + h, sight[1] + sight[3]) - Math.max(y, sight[1]);
      shares.set(n, (cw * ch) / (w * h));
    });
    if (!shares.size) return null;
    const most = Math.max(...shares.values());
    const best = [...shares].filter(([, share]) => share >= most - 1e-9).map(([n]) => n);
    if (previous !== null && best.includes(previous)) return previous;
    const cx = sight[0] + sight[2] / 2, cy = sight[1] + sight[3] / 2;
    let nearest: [number, number] | null = null;
    for (const n of best) {
      const r = sections[n];
      const d = Math.abs(r[0] + r[2] / 2 - cx) + Math.abs(r[1] + r[3] / 2 - cy);
      if (nearest === null || d < nearest[0]) nearest = [d, n];
    }
    return nearest![1];
  }

  static step(count: number, here: number | null, direction: number): number | null {
    if (!count) return null;
    if (here === null) return direction > 0 ? 0 : count - 1;
    return (((here + direction) % count) + count) % count;
  }
}
