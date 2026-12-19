# ADR-0010: A page can be a standard sheet; the site's PDF always is

- **Status:** Accepted (2026-12-19)
- **Amended 2026-12-19:** the site offers `a4`, `a3`, `a2` and `letter`,
  chosen at the download step: every request draws its PDF on each of
  them, and the paper is no longer a request field (#50,
  [ADR-0007](0007-website-workspace-and-trust-boundary.md)).
- **Issue:** #37

## Context

Every output was saved with `bbox_inches="tight"`, so a page was the
drawing's own extent. It changes with the place and the half-year: the
site's two PDF pages differed (Brasília: 537.8 × 303.2 pt and
542.7 × 299.8 pt), and neither was a paper size. The owner wants the user
to choose the PDF's size. Label placement estimates text size from
`RenderHints.figsize`, so the figure can't simply be drawn at the sheet's
size.

## Decision

- **`matplotlib_backend.save(fig, fname, paper=None, dpi=200, format=None)`**
  is how a figure is written. `paper=None` keeps the tight crop. A paper,
  one of `PAPER_SIZES_MM` (`a0`–`a4`, `letter`, `legal`, `tabloid`), makes
  the page exactly that sheet, **always landscape**, with the drawing
  centred and scaled to fill it within `PAPER_MARGIN_MM` (10 mm).
- **Scaling is done after drawing** (`fit_to_paper`): the figure and
  everything sized in points (fonts, strokes, markers) grow by one factor,
  then are put back. The drawing is the same, only larger.
- **Paper is an output choice, not a render hint.** It isn't saved in
  `project.json` ([ADR-0003](0003-project-folder-format.md) unchanged).
- **CLI:** `--paper NAME` (any case), for every format. The default stays
  the tight crop: one run writes one page.
- **Website:** the form's `paper` is an enum, `a4` (default, also for a
  page that sends none), `a3` or `letter`, checked in `SundialRequest`
  ([ADR-0007](0007-website-workspace-and-trust-boundary.md)). Only the PDF
  goes on the sheet; the PNG previews and the SVGs stay cropped.

## Consequences

- Both PDF pages of a site request are the same size, by construction.
- Fonts and strokes on an A4 sheet are 1.3–1.5× their nominal size and
  grow with the sheet: the print looks like the screen, scaled.
- No portrait: the dial and its header are wider than tall everywhere
  within ±75°. A tall drawing gets side margins instead.
- Any new artist type sized in points must be handled in `_scale_points`,
  or it won't grow with the rest.

## Alternatives considered

- **Draw at the sheet's figsize:** fonts in points would shrink relative to
  the drawing and the label placement would no longer match.
- **Rescale the PDF page with pypdf:** exact, but PDF only and a new
  library dependency; the matplotlib route covers every format.
- **Arbitrary mm sizes** (6 m panels): still a print-shop scaling of the
  vector file ([ADR-0004](0004-matplotlib-only-renderer.md)).

## References

- Issue #37; commits 0439e9a, c9dddc7, 5e5488b, 96a2bc6.
- [PROJECT_KNOWLEDGE.md § PDF pages of different sizes](../PROJECT_KNOWLEDGE.md#pdf-pages-of-different-sizes-issue-37-2026-12-19).
