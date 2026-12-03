/**
 * Headless Chrome for the browser tests, without npm packages. Node starts
 * Chrome, talks the DevTools protocol over its built-in WebSocket and serves
 * the sources as JavaScript with the types stripped.
 */
import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { stripTypeScriptTypes } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

export function chromePath(): string | null {
  const candidates = [
    process.env.CHROME,
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  ];
  return candidates.find((c) => c && existsSync(c)) ?? null;
}

/** Write a page that puts BrowserSynoptic, AreaBar, SynopticPage and the core
 * module on window and has a container #view of the given size in pixels. */
function buildPage(dir: string, width: number, height: number): string {
  for (const name of ["core", "renderer", "page"]) {
    const js = stripTypeScriptTypes(readFileSync(join(here, `${name}.mts`), "utf8")).replaceAll(
      /from "\.\/(\w+)\.mts"/g,
      'from "./$1.mjs"',
    );
    writeFileSync(join(dir, `${name}.mjs`), js);
  }
  const page = join(dir, "index.html");
  writeFileSync(
    page,
    `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:#fff;font-family:sans-serif}
#view{width:${width}px;height:${height}px}</style></head><body><div id="view"></div>
<script type="module">
import * as core from "./core.mjs";
import { BrowserSynoptic, AreaBar } from "./renderer.mjs";
import { SynopticPage } from "./page.mjs";
Object.assign(window, { core, BrowserSynoptic, AreaBar, SynopticPage, ready: true });
</script></body></html>`,
  );
  return page;
}

export class Chrome {
  private proc: ChildProcess;
  private socket!: WebSocket;
  private dir: string;
  private next = 0;
  private waiting = new Map<number, (m: any) => void>();
  private events: Array<(m: any) => void> = [];

  private constructor(proc: ChildProcess, dir: string) {
    this.proc = proc;
    this.dir = dir;
  }

  static async open(width = 1446, height = 800): Promise<Chrome> {
    const binary = chromePath();
    if (!binary) throw new Error("no Chrome (set CHROME)");
    const dir = mkdtempSync(join(tmpdir(), "synoptic-chrome-"));
    const page = buildPage(dir, width, height);
    const proc = spawn(
      binary,
      [
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--hide-scrollbars",
        `--user-data-dir=${join(dir, "profile")}`,
        "--remote-debugging-port=0",
        `--window-size=${width},${height}`,
        "--allow-file-access-from-files",
        "about:blank",
      ],
      { stdio: "ignore" },
    );
    const chrome = new Chrome(proc, dir);
    try {
      return await chrome.connect(width, height, page);
    } catch (error) {
      await chrome.close(); // a Chrome left running keeps node from exiting
      throw error;
    }
  }

  private async connect(width: number, height: number, page: string): Promise<Chrome> {
    const portFile = join(this.dir, "profile", "DevToolsActivePort");
    // Chrome starts slowly on a busy machine.
    for (let k = 0; k < 600 && !existsSync(portFile); k++) await sleep(50);
    if (!existsSync(portFile)) throw new Error("Chrome did not start within 30 s");
    const port = readFileSync(portFile, "utf8").split("\n")[0];
    const targets = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()) as any[];
    const target = targets.find((t) => t.type === "page");
    this.socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((ok, fail) => {
      this.socket.onopen = ok;
      this.socket.onerror = fail;
    });
    this.socket.onmessage = (e) => {
      const m = JSON.parse(String(e.data));
      if (m.id !== undefined) this.waiting.get(m.id)?.(m);
      else for (const f of this.events) f(m);
    };
    await this.send("Page.enable");
    await this.send("Emulation.setDeviceMetricsOverride", {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: false,
    });
    const loaded = this.event("Page.loadEventFired");
    await this.send("Page.navigate", { url: `file://${page}` });
    await loaded;
    for (let k = 0; k < 600 && !(await this.eval("window.ready === true")); k++) await sleep(50);
    if (!(await this.eval("window.ready === true"))) throw new Error("the page did not load within 30 s");
    return this;
  }

  send(method: string, params: object = {}): Promise<any> {
    const id = ++this.next;
    this.socket.send(JSON.stringify({ id, method, params }));
    return new Promise((ok, fail) => {
      this.waiting.set(id, (m) => {
        this.waiting.delete(id);
        if (m.error) fail(new Error(`${method}: ${m.error.message}`));
        else ok(m.result);
      });
    });
  }

  private event(name: string): Promise<any> {
    return new Promise((ok) => {
      const f = (m: any) => {
        if (m.method === name) {
          this.events.splice(this.events.indexOf(f), 1);
          ok(m.params);
        }
      };
      this.events.push(f);
    });
  }

  /** Evaluate `expression` in the page, await a promise and return the value. */
  async eval(expression: string): Promise<any> {
    const r = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (r.exceptionDetails) {
      throw new Error(`${expression.slice(0, 120)}: ${r.exceptionDetails.exception?.description ?? r.exceptionDetails.text}`);
    }
    return r.result.value;
  }

  /** Return a PNG of the page. */
  async screenshot(): Promise<Buffer> {
    const r = await this.send("Page.captureScreenshot", { format: "png" });
    return Buffer.from(r.data, "base64");
  }

  async close(): Promise<void> {
    try {
      if (this.socket?.readyState === WebSocket.OPEN) await this.send("Browser.close");
    } catch {
      // Chrome has already exited.
    }
    this.socket?.close();
    this.proc.kill();
    rmSync(this.dir, { recursive: true, force: true });
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((ok) => setTimeout(ok, ms));
}
