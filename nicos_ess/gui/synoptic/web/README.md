# The synoptic page

The browser draws the synoptic, so any SVG that a browser shows works,
whether it comes from Inkscape, Illustrator, a script or `../kit.py`.
The code is TypeScript without npm packages or a bundler.

- `core.mts` holds the rules without any DOM. It decides how each element
  looks, where moving parts are, what the areas count, which layers show at
  which zoom, what a click hits and how the view zooms.
- `renderer.mts` holds `BrowserSynoptic`, which measures the drawing, draws
  what the core decides and handles the pointer and the keys. It also holds
  `AreaBar`.
- `page.mts` holds `SynopticPage`, which adds the area bar, the find box and
  the layers menu to the drawing. A host drives the page with JSON messages.
- `build.mts` builds `dist/`, which is one classic script and the host page
  for QtWebEngine.

## Hosts

A host passes data to the page and acts on what the user does. The messages
are JSON, and `page.mts` defines their types. The host sends these:

    {"load": {"svg": "...", "palette": {...}, "start": "cave"}}
    {"run": [["setState", "valve1", "error"], ["setText", "temp/value", "5.0 K"], ...]}

The page sends these:

    {"event": "ready"}
    {"event": "activate", "model": "valve1"}
    {"event": "menu", "model": "valve1", "x": 120, "y": 80}
    {"event": "hover", "model": "valve1"}

The host owns the state. After each `ready`, which also comes after a
reload, the host sends `load` and the latest of everything it sent before.
Tooltips are HTML, and the host escapes them.

In the NICOS GUI, `../webview.py` is the host. It runs the page in
QtWebEngine, sends the messages over QWebChannel and gets its data from the
panel `nicos_ess.gui.panels.synoptic.SynopticPanel`. A web page creates
`new SynopticPage(element, send)` and passes the messages it receives to
`page.receive(...)`. The web page chooses the transport, for example a
WebSocket.

## Building

`dist/` is committed, because deployments are git checkouts without node.
After a change to `core.mts`, `renderer.mts` or `page.mts`, run

    node nicos_ess/gui/synoptic/web/build.mts

`test_webview.py` fails until `dist/` matches the sources. The JavaScript
must stay within what the WebEngine of Qt 5.15 runs, which is Chromium 87
and about ES2020. The type check below uses `--lib es2020` to check this.

## Tests

Node 22.18 or newer runs the `.mts` files without a build step.

- `node --test nicos_ess/gui/synoptic/web/cases.test.mts` checks the rules
  against the cases in `test/nicos_ess/gui/synoptic/cases/`.
- `node --test nicos_ess/gui/synoptic/web/renderer.test.mts` checks the
  drawing in headless Chrome. `chrome.mts` drives Chrome over the DevTools
  protocol.
- `node --test nicos_ess/gui/synoptic/web/page.test.mts` checks the page and
  its messages.
- `test/nicos_ess/gui/synoptic/test_webview.py` checks the page in
  QtWebEngine and in the NICOS panel. It also runs the node tests when node
  is installed.

The type check is optional and downloads TypeScript. Run it in this
directory:

    npx -p typescript@5.7.2 tsc --noEmit --strict --target es2020 \
      --module esnext --moduleResolution bundler --allowImportingTsExtensions \
      --lib es2020,dom,dom.iterable core.mts renderer.mts page.mts

`node render.mts DRAWING.svg SCENARIO.json OUT.png` renders a picture in
headless Chrome.

## Speed

On the LoKI drawing with 226 models, measured on 2026-11-13, a state or
value update takes 0.45 ms, loading takes 90 ms and a zoom step takes 11 to
24 ms. Markers are updated per element, and the area badges are updated
only when the counts change.
