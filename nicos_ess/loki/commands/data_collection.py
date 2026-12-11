from contextlib import contextmanager
from functools import wraps

from nicos.commands import helparglist, usercommand
from nicos.commands.measure import count as base_count
from nicos.commands.measure import live as base_live
from nicos.commands.scan import scan as base_scan
from nicos.core import Moveable
from nicos.core.spm import Bare, Dev, spmsyntax


@usercommand
def open_fast_shutter():
    """Opens the fast shutter."""


@usercommand
def close_fast_shutter():
    """Closes the fast shutter."""


@contextmanager
def _fast_shutter_context():
    try:
        open_fast_shutter()
        yield
    finally:
        close_fast_shutter()


# Overrides of the count, scan and live commands to automatically
# open and close the fast shutter.


@usercommand
@helparglist("[detectors], [presets]")
@wraps(base_count)
def count(*detlist, **preset):
    with _fast_shutter_context():
        pass


@usercommand
@helparglist("dev, [start, step, numpoints | listofpoints], ...")
@spmsyntax(Dev(Moveable), Bare, Bare, Bare)
@wraps(base_scan)
def scan(dev, *args, **kwargs):
    with _fast_shutter_context():
        pass


@usercommand
@helparglist("[detectors]")
@wraps(base_live)
def live(*detlist):
    with _fast_shutter_context():
        pass
