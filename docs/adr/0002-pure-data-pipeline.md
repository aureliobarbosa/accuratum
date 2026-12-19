# ADR-0002: A pure-data pipeline, with no matplotlib in the core

- **Status:** Accepted (2026-05, merged 2026-09-28; recorded 2026-12-19)
- **Issue:** PLAN Step 0 (core rewrite)

## Context

v0.1 tangled geometry, label heuristics and matplotlib in one module, so
nothing could be tested, saved or rendered apart. Long-term goal 1 asks
for a library that other sundial types can plug into.

## Decision

- The pipeline is `SundialSpec → build_plot → Plot → renderer`. `build_plot`
  returns pure data (`Plot`, `Polyline`, `Label`, title texts).
- **`core/` imports no matplotlib and does no network or I/O**, except file
  reads and writes in `core/project_io.py`. All other I/O (argv, geocoding,
  timezone lookup, the clock, output files) lives in `cli.py` and
  `location.py`.
- **Heuristics run at build time** in `defaults/` (which labels exist,
  placement, hidden labels, default titles). **Renderers draw only what the
  `Plot` says**; no geometry or decision lives in them.
- Other sundial types plug in as `projections/<name>.py`
  (`project(alt, az, plumb_length)`), not a class hierarchy.
- The core takes an explicit `TimeFrame`; callers resolve solstices and
  timezones. Overlays live in `RenderHints`, not in the spec.

## Consequences

- A `Plot` can be saved and redrawn without recomputing
  ([ADR-0003](0003-project-folder-format.md)), and the website calls the
  same public API.
- A fix that touches what is drawn belongs in `core/` or `defaults/`; a
  fix in the renderer is a fix of *how* it is drawn.
- The no-matplotlib rule is enforced by `tests/core/test_no_matplotlib.py`
  (#56): a static scan of `core/` plus a fresh-interpreter import check.

## Alternatives considered

- **Keep v0.1's single module:** untestable and impossible to save.
- **A class hierarchy per sundial type:** heavier than one projection
  function per type.

## References

- Commits c81b9f4 … ad69d87, merged in fbe6857.
- [PROJECT_KNOWLEDGE.md § Core rewrite](../PROJECT_KNOWLEDGE.md#core-rewrite-spec--plot--renderer).
