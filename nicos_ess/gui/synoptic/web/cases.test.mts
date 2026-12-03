// Runs the rule cases in test/nicos_ess/gui/synoptic/cases against core.mts.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import * as coreModule from "./core.mts";
import { Camera, type Element, Layers, Synoptic } from "./core.mts";

const here = dirname(fileURLToPath(import.meta.url));
const CASES = join(here, "../../../../test/nicos_ess/gui/synoptic/cases");

function elementsFromJson(items: any[]): Element[] {
  return items.map((d) => ({
    id: d.id,
    model: d.model ?? null,
    section: d.section ?? null,
    title: d.title ?? null,
    group: d.group ?? null,
    isText: d.isText ?? false,
    hasText: d.hasText ?? false,
    hollow: d.hollow ?? [],
    show: d.show ?? [],
    optional: d.optional ?? false,
    track: d.track
      ? {
          rail: d.track.rail ?? "",
          low: d.track.low ?? 0,
          high: d.track.high ?? 1,
          states: d.track.states ?? {},
          model: d.track.model ?? null,
          turn: d.track.turn ?? null,
        }
      : null,
    bounds: d.bounds ?? [0, 0, 0, 0],
    rail: d.rail ?? null,
    holder: d.holder ?? null,
    pivot: d.pivot ?? null,
  }));
}

function observe(core: Synoptic, what: string, arg?: string): unknown {
  if (what === "looks") return core.look(arg!);
  if (what === "places") return core.place(arg!);
  if (what === "dynamicText") return Object.fromEntries(core.dynamicText);
  const method = (core as any)[what];
  assert.ok(typeof method === "function", `cannot observe ${what}`);
  return method.call(core, arg);
}

/** Compare like deepEqual, but with numbers equal within 1e-9 and extra
 * object keys allowed in `got`. */
function same(got: unknown, wanted: unknown): boolean {
  if (typeof wanted === "number" && typeof got === "number") {
    return Math.abs(got - wanted) <= 1e-9 * Math.max(1, Math.abs(wanted));
  }
  if (Array.isArray(wanted)) {
    return (
      Array.isArray(got) && got.length === wanted.length && wanted.every((w, k) => same(got[k], w))
    );
  }
  if (wanted !== null && typeof wanted === "object") {
    if (got === null || typeof got !== "object" || Array.isArray(got)) return false;
    const g = got as Record<string, unknown>;
    const w = wanted as Record<string, unknown>;
    const keys = Object.keys(w);
    return keys.every((k) => same(g[k], w[k])) && Object.keys(g).length >= keys.length;
  }
  return got === wanted;
}

function expectSame(got: unknown, wanted: unknown, where: string): void {
  assert.ok(same(got, wanted), `${where}: got ${JSON.stringify(got)}, wanted ${JSON.stringify(wanted)}`);
}

const WHOLE = new Set(["areaCounts", "devices", "dynamicText"]);

function runCalls(file: string, kase: any): void {
  const target: any =
    kase.kind === "layers"
      ? new Layers(kase.layers)
      : kase.kind === "camera"
        ? new Camera(kase.drawing, kase.zoomSteps)
        : null;
  kase.steps.forEach((step: any, n: number) => {
    const [method, ...args] = step.call;
    const fn =
      target && typeof target[method] === "function"
        ? target[method].bind(target)
        : typeof (Camera as any)[method] === "function"
          ? (Camera as any)[method]
          : (coreModule as any)[method];
    assert.ok(fn, `${file} step ${n + 1}: no ${method}`);
    const got = fn(...args);
    if ("is" in step) expectSame(got ?? null, step.is, `${file} step ${n + 1} ${JSON.stringify(step.call)}`);
  });
}

function run(file: string): void {
  const kase = JSON.parse(readFileSync(join(CASES, file), "utf8"));
  if ("kind" in kase) return runCalls(file, kase);
  const palette = kase.palette ? { ...coreModule.DEFAULT_PALETTE, ...kase.palette } : undefined;
  const core = new Synoptic(elementsFromJson(kase.elements), palette);
  if ("warnings" in kase) assert.deepEqual(core.warnings, kase.warnings, `${file}: warnings`);
  kase.steps.forEach((step: any, n: number) => {
    const [method, ...args] = step.do;
    const where = `${file} step ${n + 1} ${JSON.stringify(step.do)}`;
    assert.ok(typeof (core as any)[method] === "function", `${where}: no such call`);
    const returned = (core as any)[method](...args);
    const expect = step.expect ?? {};
    if ("returned" in expect) expectSame(returned ?? null, expect.returned, `${where}: returned`);
    for (const [what, wanted] of Object.entries<any>(expect)) {
      if (what === "returned") continue;
      if (WHOLE.has(what)) {
        const got = observe(core, what);
        assert.deepEqual(got, wanted, `${where}: ${what}`);
        continue;
      }
      for (const [arg, value] of Object.entries<any>(wanted)) {
        expectSame(observe(core, what, arg), value, `${where}: ${what}[${arg}]`);
      }
    }
  });
}

for (const file of readdirSync(CASES).filter((f) => f.endsWith(".json")).sort()) {
  test(file, () => run(file));
}

// JSON cannot carry NaN and infinity.
test("fraction and angle ignore NaN and infinity", () => {
  const track = { rail: "r", low: 0, high: 10, states: {}, model: null, turn: null };
  assert.equal(coreModule.fraction(track, NaN), null);
  assert.equal(coreModule.fraction(track, Infinity), null);
  assert.equal(coreModule.fraction(track, 5), 0.5);
  assert.equal(coreModule.angle({ ...track, turn: -1 }, NaN), null);
});

test("names sort by code point", () => {
  const core = new Synoptic(elementsFromJson([
    { id: "a", model: "dev\u{1F600}" }, { id: "b", model: "dev\uFF01" },
  ]));
  assert.deepEqual(core.devices(), ["dev\uFF01", "dev\u{1F600}"]);
});
