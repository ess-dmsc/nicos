"""SVG synoptic, an instrument drawing whose elements show NICOS devices.

A browser page in ``web/`` draws the drawing and takes JSON messages from a
host.  ``document`` reads the annotations of a drawing, ``webview`` shows the
page in a QtWebEngine view, and ``kit`` builds instrument drawings from a
description.  ``python -m nicos_ess.gui.synoptic drawing.svg`` shows a
drawing without NICOS.  The panel ``nicos_ess.gui.panels.synoptic`` feeds the
page from NICOS.
"""
