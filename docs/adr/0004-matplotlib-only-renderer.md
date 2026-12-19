# ADR-0004: matplotlib is the only renderer

- **Status:** Accepted (2026-09-29; recorded 2026-12-19)
- **Amended 2026-12-19:** a page can be a standard sheet (A4, Letter…),
  the drawing scaled to fit inside matplotlib
  ([ADR-0010](0010-paper-sizes-for-printed-pages.md)); other sizes are
  still scaled at print.
- **Issue:** PLAN Step 2 (dropped)

## Context

Panels can be large, e.g. 6 m × 2 m (goal 2). A custom SVG backend gave an
exact-mm canvas and selector ids for nudging labels in Inkscape, but it
re-implemented matplotlib's layout with guesses (margins, font sizes,
`dominant-baseline`), so every drawing change had to be made twice.

## Decision

- **One renderer, `renderers/matplotlib_backend.py`.** The output extension
  picks the format (`.png`, `.pdf`, `.svg`) through `fig.savefig`; every
  format is the same drawing.
- No custom SVG writer, no cairo, no exact-mm canvas: a print shop scales
  the vector file. `--canvas-size-mm` is gone.
- Labels are nudged in `project.json`
  ([ADR-0003](0003-project-folder-format.md)), not in Inkscape.

## Consequences

- Rendered output is checked visually; only structural facts (file type,
  page count) get tests.
- A PDF page is capped at 200 in (5080 mm) per side by Acrobat;
  for a 6 m panel use SVG or scale a smaller PDF.
- Old `project.json` files with canvas settings still load
  (`hints_from_dict` ignores unknown keys).

## Alternatives considered

- **Match the SVG backend to matplotlib:** double maintenance for no
  visible gain.
- **Exact-mm output inside matplotlib:** prototyped (about half a day);
  kept in reserve in case a print shop insists.

## References

- Commit 1543af6.
- [PROJECT_KNOWLEDGE.md § SVG backend dropped](../PROJECT_KNOWLEDGE.md#svg-backend-dropped-step-2).
