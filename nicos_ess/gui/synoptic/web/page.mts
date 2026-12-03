/**
 * SynopticPage shows the drawing (renderer.mts) with its area bar, a find box
 * and a layers menu. A host drives the page with JSON messages, passes the
 * data on and acts on what the user does. The page knows nothing of NICOS or
 * of how the messages travel, which is QWebChannel in the NICOS GUI and could
 * be a WebSocket on a web page.
 *
 *   const page = new SynopticPage(root, (event) => transport.send(event));
 *   transport.onMessage((message) => page.receive(message));
 *   transport.send({ event: "ready" });
 *
 * The host sends these messages (Message):
 *   {load: {svg, palette?, start?, animationMs?}}
 *       Show a drawing. `start` names the area to open on, and an
 *       animationMs of 0 turns animations off.
 *   {run: [[call, ...args], ...]}
 *       Make these calls on the drawing in order. CALLS lists the allowed calls.
 *
 * The page sends these events (PageEvent):
 *   {event: "ready"}               The glue code of the transport sends this one.
 *   {event: "activate", model}     The user left clicked the model.
 *   {event: "menu", model, x, y}   The user right clicked at page pixels x, y.
 *   {event: "hover", model}        The pointer moved onto the model, or "" for none.
 *   {event: "warnings", warnings}  Parts of the loaded drawing cannot work as
 *                                  drawn, for example a device in no area.
 *
 * Tooltips are HTML, so the host escapes what it puts in them.
 */
import { DEFAULT_PALETTE } from "./core.mts";
import { AreaBar, BrowserSynoptic } from "./renderer.mts";

/** The methods of BrowserSynoptic that the host may call. */
export const CALLS = [
  "setState", // (model, state or null for all well)
  "setText", // (model, text)
  "setPosition", // (model, value) moves track= and turn= elements
  "setTooltip", // (model, html)
  "setBanner", // (text or null) shows one message over everything, such as a lost connection
  "setSetupBlocks", // (region, [[heading, [[model, label], ...]], ...])
  "fit", // (animate?)
  "zoomToSection", // (name, animate?)
  "showDevice", // (device, animate?)
  "setLayerVisible", // (layer id, visible)
] as const;

export type Call = [(typeof CALLS)[number], ...unknown[]];

export type Message =
  | { load: Load }
  | { run: Call[] };

export interface Load {
  svg: string;
  palette?: Record<string, string | null>;
  start?: string | null;
  animationMs?: number;
}

export type PageEvent =
  | { event: "ready" }
  | { event: "activate"; model: string }
  | { event: "menu"; model: string; x: number; y: number }
  | { event: "hover"; model: string }
  | { event: "warnings"; warnings: string[] };

const CONTROL =
  "height:30px;box-sizing:border-box;border:1px solid #bfc6ce;border-radius:4px;background:#fff;" +
  "color:#1d242b;font:13px sans-serif";

export class SynopticPage {
  readonly root: HTMLElement;
  synoptic: BrowserSynoptic | null = null;
  private send: (event: PageEvent) => void;
  private tiles: HTMLDivElement;
  private find: FindBox;
  private layers: LayerMenu;
  private view: HTMLDivElement;

  constructor(root: HTMLElement, send: (event: PageEvent) => void) {
    this.root = root;
    this.send = send;
    root.style.cssText += ";display:flex;flex-direction:column"; // the host page sets the size
    const bar = div(root, "display:flex;align-items:center;gap:6px;padding:4px 6px 0");
    this.tiles = div(bar, "flex:1;min-width:0");
    this.find = new FindBox(bar);
    this.layers = new LayerMenu(bar);
    this.view = div(root, "flex:1;min-height:0;position:relative");
  }

  receive(message: Message): void {
    if ("load" in message) this.load(message.load);
    else if ("run" in message) this.run(message.run);
  }

  private load({ svg, palette, start, animationMs }: Load): void {
    this.synoptic?.destroy();
    this.view.replaceChildren();
    this.tiles.replaceChildren();
    const s = new BrowserSynoptic(this.view, svg, {
      palette: { ...DEFAULT_PALETTE, ...(palette ?? {}) },
      animationMs,
    });
    this.synoptic = s;
    this.tiles.appendChild(new AreaBar(s).element);
    this.find.attach(s);
    this.layers.attach(s);
    s.addEventListener("activate", (e) => this.send({ event: "activate", model: (e as CustomEvent).detail }));
    s.addEventListener("menu", (e) => {
      const { model, x, y } = (e as CustomEvent).detail;
      this.send({ event: "menu", model, x, y });
    });
    s.addEventListener("hover", (e) => this.send({ event: "hover", model: (e as CustomEvent).detail }));
    if (start) s.startAt(start);
    if (s.core.warnings.length) this.send({ event: "warnings", warnings: [...s.core.warnings] });
  }

  private run(calls: Call[]): void {
    if (this.synoptic) this.synoptic.batch(() => this.each(calls));
    else this.each(calls);
  }

  private each(calls: Call[]): void {
    for (const [name, ...args] of calls) {
      try {
        if (!this.synoptic) throw new Error("no drawing loaded");
        if (!(CALLS as readonly string[]).includes(name)) throw new Error("not a call");
        const call = this.synoptic[name] as (...a: unknown[]) => unknown;
        call.apply(this.synoptic, args);
      } catch (error) {
        // One bad call must not stop the calls after it.
        console.error(`synoptic: ${name}: ${error}`);
      }
    }
  }
}

function div(parent: HTMLElement, style: string): HTMLDivElement {
  const d = document.createElement("div");
  d.style.cssText = style;
  parent.appendChild(d);
  return d;
}

/** FindBox completes the device names of the drawing. Enter zooms to the
 * device and rings it, or says why it cannot. */
export class FindBox {
  readonly input: HTMLInputElement;
  readonly note: HTMLDivElement;
  private list: HTMLDataListElement;
  private synoptic: BrowserSynoptic | null = null;
  private timer: number | null = null;

  constructor(parent: HTMLElement) {
    const holder = div(parent, "position:relative");
    this.input = document.createElement("input");
    this.input.type = "search";
    this.input.placeholder = "Find device…";
    this.input.style.cssText = `${CONTROL};width:220px;padding:0 8px`;
    this.list = document.createElement("datalist");
    this.list.id = `synoptic-devices-${Math.random().toString(36).slice(2)}`;
    this.input.setAttribute("list", this.list.id);
    this.note = div(
      holder,
      "position:absolute;right:0;top:34px;z-index:5;display:none;background:#fff;border:1px solid #b35c00;" +
        "border-radius:4px;padding:4px 8px;font:12px sans-serif;color:#1d242b;white-space:nowrap",
    );
    holder.prepend(this.input, this.list);
    // The devices change with the setups, so the list is filled on focus.
    this.input.addEventListener("focus", () => this.complete());
    this.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") this.search();
      e.stopPropagation(); // keep the drawing's keys away from the typing
    });
  }

  attach(synoptic: BrowserSynoptic): void {
    this.synoptic = synoptic;
    this.complete();
  }

  private complete(): void {
    this.list.replaceChildren(
      ...(this.synoptic?.core.devices() ?? []).map((name) => Object.assign(document.createElement("option"), { value: name })),
    );
  }

  /** Find the device that the box names. Return the note shown, or "" for none. */
  search(): string {
    const s = this.synoptic;
    const name = this.input.value.trim();
    if (!s || !name) return "";
    const found = s.core.matchingDevices(name);
    let note: string;
    if (found.length && s.showDevice(found[0])) {
      this.input.style.borderColor = "";
      if (found[0].toLowerCase() !== name.toLowerCase()) this.input.value = found[0];
      const more = found.length - 1;
      note = more ? `${found[0]}; ${more} more: ${found.slice(1, 6).join(", ")}` : "";
    } else {
      this.input.style.borderColor = "#b35c00";
      note = found.length
        ? `“${found[0]}” is in a hidden layer: show it with Layers`
        : `No device called or containing “${name}” here`;
    }
    this.input.title = note;
    this.note.textContent = note;
    this.note.style.borderColor = this.input.style.borderColor || "#bfc6ce";
    this.note.style.display = note ? "block" : "none";
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = window.setTimeout(() => (this.note.style.display = "none"), 4000);
    return note;
  }
}

/** LayerMenu is a "Layers" button with a menu to show or hide the layers of the drawing. */
export class LayerMenu {
  readonly button: HTMLButtonElement;
  readonly menu: HTMLDivElement;
  private synoptic: BrowserSynoptic | null = null;

  constructor(parent: HTMLElement) {
    const holder = div(parent, "position:relative");
    this.button = document.createElement("button");
    this.button.textContent = "Layers";
    this.button.title = "Show or hide parts of the drawing";
    this.button.style.cssText = `${CONTROL};padding:0 10px;cursor:default`;
    holder.appendChild(this.button);
    this.menu = div(
      holder,
      "position:absolute;right:0;top:34px;z-index:5;display:none;background:#fff;border:1px solid #5f6b76;" +
        "border-radius:4px;padding:4px 0;font:13px sans-serif;color:#1d242b;white-space:nowrap",
    );
    this.button.addEventListener("click", () => this.toggle());
    document.addEventListener("pointerdown", (e) => {
      if (!holder.contains(e.target as Node)) this.menu.style.display = "none";
    });
  }

  attach(synoptic: BrowserSynoptic): void {
    this.synoptic = synoptic;
    this.button.parentElement!.style.display = synoptic.layers.toggleable().length ? "" : "none";
    synoptic.addEventListener("layerschanged", () => this.update());
    this.menu.style.display = "none";
    this.update();
  }

  private toggle(): void {
    this.update();
    this.menu.style.display = this.menu.style.display === "block" ? "none" : "block";
  }

  private update(): void {
    const s = this.synoptic;
    if (!s) return;
    const layers = s.layers.toggleable();
    const hidden = layers.filter(([id]) => !s.layers.visible(id)).length;
    this.button.textContent = hidden ? `Layers (${hidden} hidden)` : "Layers";
    this.menu.replaceChildren(
      ...layers.map(([id, label]) => {
        const row = document.createElement("label");
        row.style.cssText = "display:flex;gap:8px;align-items:center;padding:4px 12px";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = s.layers.visible(id);
        box.dataset.layer = id;
        box.addEventListener("change", () => s.setLayerVisible(id, box.checked));
        row.append(box, label);
        return row;
      }),
    );
  }
}
