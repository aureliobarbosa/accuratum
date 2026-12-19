# ADR-0018: The gallery shows each place in a random style; Brasília's is fixed

- **Status:** Accepted (2026-12-19)
- **Issue:** #75

## Context

Since the redesign (#50) the gallery showed what a visitor gets without
changing a setting: the site's defaults, 19 times. The owner wants it to
show what Accuratum can draw instead: different line counts, colors,
horizon cuts, orientations, some dials without labels. The gallery is
drawn by a maintainer's script (`web/accuratum_web/gallery.py`), not by
a visitor's request, so it may use values the site's form doesn't offer.

## Decision

- **Brasília is fixed** (`BRASILIA_STYLE`): the site's defaults in its
  black and grey design (`DESIGNS["grey"]`) with UnB's black logo,
  `fig/unb_basic_black.jpg`. It still opens the carousel.
- **Every other place gets a `Style` drawn at random on each run:**
  hour-line spacing (15, 20, 30, 60 min), day-line spacing (5, 7, 10,
  14 days), a palette from `PALETTES`, the day lines' dashes, the horizon
  cut (10–30°, capped by `ALTITUDE_CAPS` at high latitudes), north or
  south up with the matching compass, and no labels one time in four.
- **Colors come from a curated list**, never random RGB: the site's
  designs plus ColorBrewer and one-hue pairs, each at least 3:1 on white.
  One run deals the palettes from a shuffled deck; a one-hue palette
  never gets solid day lines.
- **The site's request path still sets** the title, subtitle, footer,
  compass and the half-year in progress.
- **`--seed N` repeats a run's styles**; a run without it draws a fresh
  seed and prints it. `index.json` keeps each image's style (`style`);
  the page reads only `name` and `image`.

## Consequences

- A new site default no longer reaches the gallery by itself; only the
  conventions above do.
- A regeneration changes every image except Brasília's. To redraw the
  same styles (at a solstice, or after a drawing fix), pass the seed of
  the committed run, recorded in PROJECT_KNOWLEDGE.md.
- Hiding labels needs the library's `hide_labels`; a greyscale logo needed
  the renderer to draw one-channel images in grey (both in #75).

## Alternatives considered

- **Random RGB colors:** some would be unreadable on paper.
- **A fixed, hand-picked style per place:** the owner asked for a fresh
  set on every run.
- **A render hint to hide labels:** would grow `project.json`'s render
  section for one script; labels are already data that can be `hidden`.

## References

- Issue #75; commits in [PROJECT_KNOWLEDGE.md § Gallery in random styles](../PROJECT_KNOWLEDGE.md#gallery-in-random-styles-issue-75-2026-12-19).
