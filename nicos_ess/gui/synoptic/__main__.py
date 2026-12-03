"""Show a synoptic drawing outside the NICOS GUI, or check it.

python -m nicos_ess.gui.synoptic drawing.svg
python -m nicos_ess.gui.synoptic drawing.svg --check --setups DIR --setups DIR

``--check`` lists every device of the drawing that the setups do not define
and exits with 1 if there is any.  ``node nicos_ess/gui/synoptic/web/render.mts``
renders a picture of a drawing.
"""

import argparse
import fnmatch
import logging
import os
import sys

from nicos.core.sessions.setups import readSetups
from nicos.guisupport.qt import QApplication
from nicos_ess.gui.synoptic import document


def check(svg, setup_dirs):
    """Return the problems of the drawing with these setups, one per line.

    These are the warnings of the drawing, devices that no setup defines,
    and keys that an EpicsPvMonitor does not have.  No display is needed.
    """
    # The panel module loads QtWebEngine, which the check does not need.
    from nicos_ess.gui.panels.synoptic import _BINDABLE, moves_without_values

    try:
        with open(svg, "rb") as f:
            drawing = document.load(f.read())
    except (OSError, SyntaxError, ValueError) as err:
        return [f"cannot read the drawing ({err})"]
    problems = list(drawing.warnings)
    setups = readSetups(setup_dirs, logging.getLogger("synoptic-check"))
    for region, patterns in drawing.setup_regions():
        for pattern in patterns:
            if not any(fnmatch.fnmatch(name, pattern) for name in setups):
                problems.append(f"{region}: setups={pattern} matches no setup")
    devices = {}
    for info in setups.values():
        for name, (cls, params) in ((info or {}).get("devices") or {}).items():
            devices[name.lower()] = (cls, params)
    problems += moves_without_values(drawing)
    for model in drawing.models:
        if not _BINDABLE.match(model):
            problems.append(f"model={model} is not a NICOS device or key")
            continue
        name, _, key = model.partition("/")
        found = devices.get(name.lower())
        if found is None:
            problems.append(f"model={model} names no device of the setups")
            continue
        cls, params = found
        plain = ("", "value", "status", "name", "target")
        pvs = params.get("pvs") or {}
        if cls.endswith("EpicsPvMonitor") and key not in plain and key not in pvs:
            problems.append(f"model={model} names no PV alias of {name}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("svg")
    parser.add_argument(
        "--check",
        action="store_true",
        help="check the drawing against the setups given with --setups and exit",
    )
    parser.add_argument(
        "--setups",
        action="append",
        default=[],
        metavar="DIR",
        help="setup directory for --check, can be given several times",
    )
    args = parser.parse_args(argv)

    if args.check:
        if not args.setups:
            parser.error("--check needs --setups DIR")
        problems = check(args.svg, args.setups)
        for problem in problems:
            print(f"{args.svg}: {problem}")
        print(f"{args.svg}: {len(problems)} problem(s)", file=sys.stderr)
        return 1 if problems else 0
    from nicos_ess.gui.synoptic.webview import SynopticWebView

    app = QApplication(sys.argv[:1])
    view = SynopticWebView()

    def warn(warnings):
        for warning in warnings:
            print(f"{args.svg}: {warning}", file=sys.stderr)

    warn(view.load(args.svg).warnings)
    view.warned.connect(warn)
    view.setWindowTitle(f"Synoptic: {os.path.basename(args.svg)}")
    view.resize(1400, 700)
    view.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
