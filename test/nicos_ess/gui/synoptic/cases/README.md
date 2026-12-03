# Synoptic cases

What a synoptic shows, as data: the rules of `web/core.mts`. Each file gives
a drawing's elements (annotations plus the geometry a renderer measured) and
steps (`do`: a call on the core; `expect`: what it must then say). Run by
`node --test nicos_ess/gui/synoptic/web/cases.test.mts` (also by the Python
suite when `node` is installed: `test_page.py`).

Each file is written by hand, one rule each; a deliberate change of a rule
changes its file.

Files with a `kind` (`layers`, `camera`, `pick`) test pure functions: each
step is a `call` (method name and arguments) and what it `is`
(numbers equal within 1e-9).

Expectations of the other files (all optional): `returned`, `looks` {id: {fill, style, text,
mark}}, `places` {id: {offset, rotation, pivot}}, `placeUnknown` {id: bool},
`areaCounts`, `areaThings` {name: [[state, thing]]}, `summary` {section id:
[[[state, n]], outlined]}, `devices`, `matchingDevices` {query: [...]},
`dynamicText` {model: text}; `warnings` at the top level (at load). A
top-level `palette` sets state colours over the defaults.
