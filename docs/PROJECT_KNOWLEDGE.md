# Accuratum — project knowledge

A log of what was found while building the project: findings,
measurements, traps and lessons, one dated section per step or issue,
tagged with the commits that carried them out, so `git show <hash>` gives
the detail. The chronology itself is in `git log`.

**Since 2026-12-19 this file takes no new decisions.** Decisions and
contracts are ADRs in [adr/](adr/README.md)
([ADR-0001](adr/0001-record-decisions-as-adrs.md)). The decisions recorded
below before that date still hold unless an ADR supersedes them; the most
load-bearing ones were extracted as ADRs 0002–0009, which link back here.
New findings, traps and lessons are still appended here, one section per
issue, in the commit that closes it.

Don't read it whole: grep for the area you are touching. What is still to be
done is in [PLAN.md](PLAN.md) and the GitHub issues; how to work is in
[CLAUDE.md](../CLAUDE.md).

---

## Domain

- **The sundial.** A vertical plumb (gnomon) of length `plumb_length` casts a
  shadow on a horizontal surface. Day lines trace the shadow tip over one day;
  hour lines trace it at a fixed clock time across many days. A year needs two
  solstice-to-solstice frames: Dec(prev)→Jun and Jun→Dec (`--period 0|1`).
- **Time is computed in UTC**; astropy/astroplan data are in UTC and
  astronomical units, not local time. The local timezone comes from
  `timezonefinder` (or `--timezone`) and is used only for labels and hour
  selection.
- **Hour lines are labelled in standard time** (see § DST hour labels).
- **Days are local days**, starting at local mean midnight, not 00 UTC
  (see § Latitude range).
- **Leap years need no special handling**; astropy takes care of them.
- **Resolution agreed with Paulo (the creator):** day lines every 7 days
  (`--dayline-spacing` default), hour lines every 20 minutes
  (`--hourline-spacing` default).

## Day/hour-line grids (v0.1, superseded)

Work from the `smart_hour_lines` branch (May 2026). The v0.1 modules were
replaced by the rewrite, but the grid logic carried over into
`core/astronomy.py` and `core/timegrid.py`, and so did these decisions.

- **Grids are bounded by real sunrise/sunset**, taken from
  `astroplan.Observer.sun_rise_time/sun_set_time` with `horizon=10°`. The
  sun below 10° gives shadows so long they wreck the drawing's scale. That
  dependency on astroplan is why the grid builders live in `astronomy.py` and
  not in `datetime_utils.py`.
- **`hourline_grid` masks sub-horizon samples as `NaT`**, so rows are ragged.
  `grid_to_shadow_xy` therefore always returns a list of 1-D rows, with NaT
  dropped per row, never a 2-D array (3ee10da, 0ae9294).
- **Rename and cleanup:** `smart_dayline_grid/smart_hourline_grid` became
  `dayline_grid/hourline_grid` (31343fa), the CLI switched to them (5db960d),
  and the old `build_*_grid` helpers were deleted (b78fed2).
- **Tests run faster** through CLI flags for grid resolution (`--line-points`,
  `--time-step`, `--*-day-step`, renamed in #48) and coarser fixtures
  (172c6b1, e3a568c).
- **Logo overlay:** `--logo` / `--logo-rect`, with the default logo resolved
  through `importlib.resources` so it works from an installed wheel (06db857,
  9de9d52).

## Core rewrite: Spec → Plot → Renderer

Commits c81b9f4 … ad69d87 (May 2026), merged into `main` in **fbe6857**
(2026-09-28, PLAN Step 0). The only conflict was in `.gitignore`. 104 tests
pass after the merge (66 before). Motivation: v0.1 tangled geometry, label
heuristics and matplotlib in one module. The original step-by-step plan was
`docs/REWRITE_PLAN.md`; read it with `git show ad69d87:docs/REWRITE_PLAN.md`.
Afterwards `smart_hour_lines`, `rewrite-core` and `labels` were deleted,
locally and on origin. `labels` was never merged, so its code is gone; its
lessons are below. Both machines are set up for the synced Claude sessions.

### Architecture

```
accuratum/core/        spec.py (SundialSpec + JSON), plot.py (Plot/Polyline/Label),
                       hints.py (Overlay, RenderHints), metadata.py (metadata TypedDicts),
                       astronomy.py, timegrid.py, builder.py (build_plot),
                       project.py + project_io.py (project folders, since PLAN Step 1)
accuratum/projections/ accuratum.py — project(alt, az, plumb_length) -> (xs, ys)
accuratum/defaults/    labels.py (which labels), placement.py (collision heuristic; suppressed → hidden)
accuratum/renderers/   matplotlib_backend.py — render(plot, hints)
```

Public API: `build_plot(SundialSpec) -> Plot`, which is pure data. No
matplotlib, no I/O and no network inside `core/`.

### Decisions kept

- **Plugin point for other sundial types:** `projections/<name>.py`, chosen
  over a class hierarchy (long-term goal 1).
- **`SundialSpec` round-trips through JSON** (`spec_to_dict/spec_from_dict`;
  ISO datetimes; frozen sub-objects rebuilt on load). JSON rather than
  YAML/TOML because the future web app consumes it natively. Versioning
  moved to the project file (`version: 2`) in Step 1.
- **The core takes an explicit `TimeFrame(start, end)`.** Its callers
  resolve the solstices (`core.spec.solstice_timeframe` since Step 6.1) and
  look up the timezone.
- **Overlays live in `RenderHints`, not in the spec.** Since Step 1 the
  project saves them next to the spec, outside `spec_hash`; see
  [Project folders](#project-folders-and-editable-labels).
- **Labels carry a `selector` dict**, which is the line's identity plus the
  endpoint (`{"kind": "hourline", "hour": 6, "end": "start"}`). The
  `LabelOverride` mechanism it once served was removed in Step 1.
- **Heuristics run at plot-build time** in `defaults/`. Renderers only draw
  what the `Plot` says.
- **One renderer: matplotlib.** The output extension picks the format
  (`.png`, `.pdf`, `.svg`, ...) through `fig.savefig`. A custom SVG backend
  existed until PLAN Step 2 and was dropped; see
  [SVG backend dropped](#svg-backend-dropped-step-2).
- **The CLI saves project folders** (Step 1), which replaced the
  `--spec`/`--save-spec` file mode from ad69d87.
- **Old modules were deleted** after the user approved the visual comparison
  with v0.1 (4d4d48e). The README library example was rewritten for
  `build_plot` after the merge.
- **Solstices were approximated as the 21st** of June and December
  (`SOLSTICE_DAY`, the same as v0.1's `get_solstices`) until issue #21; see
  [Exact solstices](#exact-solstices-issue-21-2026-12-04).

### The mid-plan reversal (Step 3)

After Step 2 the plan was simplified to "use matplotlib's own SVG output".
Then an untracked, working `svg_backend.py` with its tests turned up on disk.
A subagent had written it earlier, and the tests had never been run in the
main thread. It was kept: it gives mm units and clean selector ids for
Inkscape, which matplotlib's SVG doesn't. See the workflow lessons below.
It was dropped for good in PLAN Step 2 (1543af6).

### Open when the branch stopped

Resolved by Step 1: the hand-edit round trip, and whether `dx/dy` moves both
endpoints (each endpoint is now its own label). The Inkscape check moved to
PLAN Step 2 (dropped with the SVG backend), and the matplotlib guard test is issue #56.

**The guard test (#56, 2026-12-19):** `tests/core/test_no_matplotlib.py`
enforces the rule two ways. A static AST scan of `accuratum/core/**/*.py`
catches a direct `import matplotlib` even inside a function the import
never runs; a fresh interpreter (`subprocess`, so pytest's own imports
don't leak in) imports every module found by `pkgutil.walk_packages` and
checks `sys.modules`, which catches indirect imports. New modules are
covered without editing the test. Both passed on the first run; a planted
import made both fail. A ruff `TID251` ban was not added: the scan does
the same and the subprocess check covers what lint can't.

**The notebooks deleted (#57, 2026-12-19):** `notebooks/accuratum.ipynb`
still imported the v0.1 modules the rewrite deleted, so it no longer ran.
The owner chose to delete `notebooks/` rather than port it; an example
notebook may come back later on the current API. The `ipykernel` dev
dependency, the ruff `*.ipynb` exclude and `notebooks/**` exemption, the
`.ipynb_checkpoints` ignore and the dev container's Jupyter kernel, port
and extension went with it.

## Project folders and editable labels

PLAN Step 1, 2026-09-28. Commits: 3c1cfa3 (labels), f6effd8 (project I/O),
adb38de (CLI).

**Why.** Before, the spec kept only parameters plus `overrides`, and
`build_plot` recomputed the labels on every render. An override ran after
the heuristic's suppression checks, so it couldn't restore a dropped label
or add one. It also moved both endpoint labels at once, because both shared
one selector (the same shared selector later meant duplicate SVG ids). The
user proposed treating a run like a simulation instead: save the parameters
together with the computed result, and render from the saved result. Labels
then become plain data to edit, and overrides disappear.

**Layout.** One folder per project, `<location-slug>_<year>_p<period>` by
default (`--project-dir` sets it):

- `project.json` is short (about 90 lines for a full year) and holds
  `format`, `version: 2` (3 since the #60 follow-up, ADR-0017),
  `provenance` (accuratum and astropy versions,
  creation time), `spec`, `spec_hash`, `render`, and `labels` one per line.
- `polylines.npz` holds flat `x`/`y`/`offsets` arrays plus per-line
  `kind`/`date`/`hour`/`minute_offset`, with `""`/`-1` where a key is absent,
  and the `spec_hash`. It loads with `allow_pickle=False`.

The Planaltina example lived in `example-projects/fup_planaltina_2026_p0/`.
**Since deleted:** the owner took `example-projects/` out of git on
2026-12-19 (c5b591a), and its load test went too (6628a0e). Later
sections that mention the example projects are history.

**Format choices.**

- A single JSON file holding the geometry was rejected by the user, because
  0.5 MB of numbers is a mess to check by hand.
- Parquet would need pyarrow (about 40 MB, and neither pandas nor pyarrow was
  installed).
- CSV was offered. The user chose `.npz`: no new dependency, compact,
  numpy-native. Only the reader and writer in `core/project.py` would change
  for another format.

**Rules.**

- **`spec_hash`** is a SHA-256 of the canonical spec JSON, **excluding
  `location.name`**, so renaming a place doesn't invalidate the geometry.
  `render` is outside it too, since render settings never change geometry.
- **Loading a project:**
  - an edited spec raises `StaleProjectError`; the CLI then asks for
    `--regenerate`;
  - an npz computed from another spec is rejected;
  - a missing npz is recomputed, and the labels are kept.
- **`--regenerate`** derives the timeframe from `year` and `period` when both
  are set, so switching halves of the year is a one-field edit. A timeframe
  edited by hand is overwritten in that case. It backs up `project.json.bak`
  and resets the labels (keeping label edits is issue #59).
- **Overwrite protection.** Generating into a folder that already holds a
  `project.json` needs `--force`.
- **Render settings.** CLI render flags override the saved `render` settings
  for that run only; they are not written back. Exception since the #60
  follow-up: a `--logo`/`--compass` image is saved (ADR-0017). `Overlay` gained a `name`
  (`logo`, `compass`), so a flag replaces the right one.
- **Image paths.** Package images are stored as `accuratum:fig/...` and
  resolved at render time. User images were stored as absolute paths, which
  isn't portable; since #60 they are copied into the folder, see
  [§ Portable project folders](#portable-project-folders-issue-60-2026-12-19).
- **Precision.** Label `x`/`y` are rounded to 4 decimals on save. The data
  extent is about 11 units, so that is invisible.

**Findings.**

- In the Planaltina example, 25 of 36 candidate labels come out hidden:
  every right-side date (the Step 3 bug) and 09h–14h plus some ends (the
  plumb exclusion). Flipping `hidden` on three right-side dates, moving 07h
  and adding a free "PLANALTINA" label all rendered as expected.
- A full-year generation takes about 14 s. `--project` skips it.

**Traps.**

- **Generating writes a folder into the current directory.** CLI tests
  therefore `monkeypatch.chdir(tmp_path)` (an autouse fixture in
  `tests/test_cli.py`), and `.gitignore` has `/*_p[01]/` for runs at the
  repo root.

## Label sides (Step 3)

PLAN Step 3, 2026-09-29. Commit bd3bc8d.

- **The bug.** `place_labels` checked each label against every placed label
  on one axis. A day line's endpoints differ in y by under 0.02 (Planaltina)
  against a 0.5 tolerance, so each right-side date was hidden behind its own
  left twin. Hour lines had the same bug on x (16h, 17h lost their bottom
  label).
- **The fix.** A label collides only with labels of the same kind and end
  (left/right dates, below/above hours). Hour labels still yield to every
  day label on `|Δx|`.
- **No latitude rule for the side.** Rendered at 0°, 10.5°, −15.6°, −30°,
  −54.8°, 51.5° and 56°: dates show on both sides everywhere, so the
  planned rule was dropped. The Planaltina example went from 25 to 16
  hidden labels of 36.
- **Seen but not fixed here:** at high latitudes the hour labels are
  sparse and some sit mid-drawing (Ushuaia 09h), the logo overlaps the
  top-left date when the drawing fills the axes (Edinburgh), and Edinburgh
  gets a duplicate `12h`. Fixed since: the duplicate by Step 4, the logo
  by Step 5.1, sparse labels by issue #13; labels mid-drawing are #64.

## SVG backend dropped (Step 2)

PLAN Step 2, 2026-09-29. Commit 1543af6. The user decided to simplify and
ship instead of matching the custom SVG output to matplotlib's.

- **Why not match them.** `svg_backend.py` re-implemented matplotlib's
  layout with guesses: fixed margins (0.4·h top, 0.15·w sides), font size
  `pt × 0.005 × data_extent`, stroke `0.003 × extent`, and `ha`/`va` mapped
  to `dominant-baseline`, which Inkscape renders inconsistently. Every
  renderer change would have had to be made twice.
- **What it was for, and what replaces it.** The exact-mm canvas: any
  vector file (PDF/SVG) scales to a panel at print time, with labels and
  strokes growing with the drawing. Selector ids for nudging labels in
  Inkscape: labels are hand-editable in `project.json` since Step 1.
- **Now.** `.svg` falls through to `fig.savefig`, so it is the same drawing
  as the PNG. `--canvas-size-mm` and `RenderHints.canvas_size_mm`/`units`
  are gone. `hints_from_dict` ignores unknown keys, so old `project.json`
  files still load.
- **PDF page-size limit.** Acrobat caps a page at 14,400 units per side
  (200 in = 5080 mm) unless the file sets `UserUnit` (PDF 1.6+), and
  matplotlib doesn't set it. A 6000 mm side is ~17,008 pt, over the cap.
  For a 6 m panel, prefer SVG (no limit), or a smaller PDF scaled up at print.
- **If exact-mm files are ever needed** (a print shop insists), it's about
  half a day in the matplotlib backend, prototyped and working:
  `figsize = mm / 25.4` (SVG width comes out exact, in pt), scale font and
  line width by `canvas_w / 297` (or define them in mm), no
  `bbox_inches="tight"` for that path, `rcParams["svg.fonttype"] = "none"`
  to keep labels as `<text>`, and `artist.set_gid("label-" + selector_slug)`.
  matplotlib puts the gid on a `<g>` wrapping the element. Importing
  Inkscape nudges back would then need the inverse of `ax.transData`
  (figure pt, not data units), e.g. stored in the SVG `<metadata>`.

## DST hour labels (Step 4)

PLAN Step 4, 2026-09-29. Commit 5e58d54.

- **The bug.** Edinburgh, period 0: two hour lines labelled `12h` (sharing a
  selector), none `14h`.
- **Cause.** An hour line is one fixed UTC time of day across the half-year
  (`hourline_grid` anchors rows at UTC offsets). It was labelled with the
  local clock at its middle *valid* sample. Rows have different numbers of
  valid samples (the horizon cut masks winter mornings and evenings), so
  their middle samples fall on different dates, on both sides of the
  29 March switch to BST. Neighbouring rows then read different clocks.
- **Fix.** `_utc_dt64_to_standard_time` in `core/builder.py` removes
  `dst()` from the local time, so each line carries the zone's standard
  hour. Lines don't move. Sundials conventionally read standard time; a
  line can't carry both clocks, because the DST shift happens partway along
  the same curve. Splitting each line at the switch was rejected: two clocks
  on one dial.
- **Checked.** Edinburgh now runs 05h–19h GMT. `12h` sits just before the
  centre line, matching solar noon ≈ 12:13 GMT at 3.19° W. Planaltina (no
  DST) regenerates with identical labels.
- **Test.** `test_hour_lines_are_unique_and_consecutive_across_dst` needs a
  fine hourline grid (7-day step, 20-min time step) to reproduce the
  duplicate; the module's coarse `FAST_GRID` doesn't.

## Latitude range (Step 5)

PLAN Step 5, 2026-09-29. Commits 77831fd, b113142, 1ce757f.

- **Sweep.** Dials at 0°, ±15°, ±30°, ±45°, ±55°, ±62° and Ferraz
  (62.08° S, 58.39° W), both periods, then 64°–80° and lon −170°…+170°.
  Up to ±55° nothing broke.
- **Polar-winter days (77831fd).** Past |lat| ≈ 56.5° (90° − 23.44° − 10°)
  the winter noon sun stays below the 10° horizon cut. astroplan then
  returns *masked* rise times (with a `TargetNeverUpWarning`), and
  `sun_set_time(masked)` crashed with a `numpy.einsum` TypeError.
  `get_sunrises_and_sunsets` now returns NaT for those days (and silences
  the warning), `hourline_grid` ignores them when sizing its window, and
  `build_plot` drops empty polylines. The dial simply ends before the
  winter solstice: at ±62° about May–July (south) or Nov–Jan (north) is
  missing. That's the cut, not a bug.
- **The 10° cut stays; no latitude-dependent cut (user decision).** A
  lower cut would keep the winter solstice, but shadow length is
  `plumb / tan(alt)`: 5.7× the plumb at 10°, 12.7× at 4.5°. The panel's
  size is set by its longest shadow, so a few winter weeks would more than
  double its north–south extent and shrink the part used all year. Long
  shadows also have blurry tips (the sun is ~0.5° wide), and a low sun is
  the first to be blocked by terrain and buildings. A panel you can build
  beats a full year. Don't add features in that direction. *(Issue #40
  later made the cut a parameter, but only upward: 10° to 30°, ADR-0015,
  § Horizon cut from 10° to 30°.)*
- **Longitude wrap (b113142), found by the sweep.** `hourline_grid`
  measured each sunset from *its own* UTC date. Wherever the local day
  straddles 00 UTC (lon ±120°…±170°: US west coast, East Asia, Australia,
  New Zealand), a sunset after 00 UTC wrapped to a few minutes and the dial
  had **no hour lines at all**, at any latitude. Days are now local days:
  rise/set are searched from *local mean midnight* (00 UTC − 4 min per
  degree of longitude, rounded to the minute, `local_mean_midnights` in
  `core/astronomy.py`) and measured from it. The frame's days are its
  local dates (`_frame_days`): 21 Jun 00:00 in Sydney is 20 Jun in UTC.
  Hour lines where nothing wrapped are identical; day-line ends move by
  <0.003 plumb lengths (astroplan's solver starting elsewhere).
- **MAX_LATITUDE = 75° (1ce757f).** With no further code changes, dials are
  clean at ±75° at every longitude tried. At ±75.5° label selectors repeat.
  The summer sun then stays above the 10° cut nearly all day, the hour window
  nears 24 h, and two lines round to the same hour (the selector carries the
  hour, not `minute_offset`). The theoretical wall is 76.56°
  (90° − 23.44° + 10°): there the summer sun never drops below 10°, and
  summer days drop out as well. `Location.__post_init__` rejects |lat| > 75; the CLI
  exits before the timezone lookup.
- **Not bugs.** Hooks on early/late hour lines near the cut (e.g. −55° p1,
  Sydney) are the analemma turning at the solstice. A p0 dial's top line
  is labelled with June's *first* day line (e.g. `06/07`), not `06/21`:
  the month-transition label rule.
- **Tests.** Edge builds at ±62° and ±75° (`test_builder.py`), never-up
  days (`test_astronomy.py`, `test_timegrid.py`), the wrap at four
  longitudes, and local frame dates in Sydney.

## Header band (Step 5.1)

PLAN Step 5.1, 2026-09-29. Commit 2c2ef86.

- **The bug.** Overlays (logo, compass) are figure-coordinate rects, drawn
  on top of the axes. The drawing's shape changes with latitude *and*
  period: Edinburgh p0's logo hid `06/07`, +62° p1's compass covered
  `06/21` and `08/02`, −62° p0 was just clear, and at ±75° the horseshoe
  fills both top corners. So "check the southern hemisphere, then pick the
  emptier corner" had no single answer, and the horseshoe has no empty
  corner.
- **Fix.** `RenderHints.axes_rect` (default `(0.07, 0.05, 0.9, 0.75)`) holds
  the drawing, with `ax.set_anchor("N")` so it hugs the top of that rect
  whether it is wide (tropics) or tall (high latitudes). The default overlays
  moved to `y = 0.82`, in the header band above. `bbox_inches="tight"`
  crops the unused margins.
- **Old projects keep their saved overlay rects** (`y = 0.75`), which still
  dip into the new axes area. There is no migration; re-render them with
  `--logo-rect`/`--compass-rect`, or edit `project.json`. The two example
  projects were edited.
- **Cosmetic, left as is.** Overlays are placed relative to the figure, not
  to the drawn axes, so on a tall (narrower) drawing the logo sits a little
  left of the frame.
- **No frame around the drawing** (user request). The axes spines were
  matplotlib's default, not a feature; the axis numbers (plumb lengths)
  stayed until issue #12 replaced them with scale bars.
- **Tests.** The renderer keeps wide, square and tall drawings inside
  `axes_rect` and pinned to its top; the CLI's default overlays lie above
  it.

## Title and subtitle (Steps 5.2–5.3)

PLAN Steps 5.2 and 5.3, 2026-09-29. Commits a6f7cf3 (first version),
6e9ec89 (moved into the `Plot`).

- **Defaults.** Title: the location name, or `15.60° S, 47.65° W` without
  one (`--lat-long`). Subtitle: the spec's timeframe as
  `yyyy-mm-dd / yyyy-mm-dd`, even past 56.5° where the dial ends before the
  winter solstice. Both in `defaults/titles.py`.
- **They are `Plot` data, like labels** (5.3). `build_plot` fills the
  defaults, `project.json` saves the exact text as top-level `title` and
  `subtitle` next to `labels`, and the renderer draws `plot.title` and
  `plot.subtitle` when non-empty. `""` leaves one out. Placement
  (`title_xy`, `subtitle_xy`, figure coords) and font sizes stay in
  `RenderHints`, like the overlay rects. A `project.json` without the keys
  gets the defaults on load.
- **Why 5.2's version was replaced.** 5.2 kept the texts in
  `RenderHints.title`, `null` meaning "default", resolved by the CLI's
  `_resolved(hints, spec)` because the renderer never sees the spec. So
  `render(build_plot(spec))` from Python drew no title, the website would
  have had to copy CLI code, and `"title": null` didn't show what was
  drawn. It never left the machine, so there is no migration.
- **Flags.** `--title`/`--subtitle` are saved when generating. With
  `--project` they apply to that run only, like every render flag but
  the images.
- **`--regenerate`** keeps a text edited by hand and recomputes one still
  equal to the old default, so a new `period` updates the subtitle.
  **Trap:** "old default" comes from the spec as it is in `project.json`,
  i.e. after hand edits (only the timeframe is recomputed later). After
  editing `location` (the name, or lat/lon without a name) and
  regenerating, the old location's default title counts as edited and is
  kept. Rewrite `title` by hand then.
- **Renaming `location.name` no longer renames the title** (5.2 did). Edit
  `title` instead; the name still sets the default folder name.
- **Fit.** At 14 pt, a 38-character title fits between the default logo and
  compass; longer ones reach the overlays. No shrink-to-fit: edit
  `title_fontsize` in `project.json`.
- **Example projects** got `location.name` (`FUP Planaltina`,
  `Edinburgh`) and were re-saved, so their `project.json` shows the texts
  and every render hint. Their PNGs didn't change between 5.2 and 5.3.

## Line colors (Step 5.4)

PLAN Step 5.4, 2026-09-30.

- **Why two colors.** Every line was `green`, so the date grid and the hour
  grid were told apart only by direction, which is hard where they cross
  at shallow angles (the dial's edges, high latitudes).
- **Why vermillion and blue.** They come from the Okabe–Ito palette, which
  was made for color-blind readers. A simulation (Machado et al. 2009,
  full severity, CIELAB distance) kept them far apart for every type:
  ΔE ≈ 115 normal, 92 protan, 108 deutan, 102 tritan. Red/green drops to
  ΔE ≈ 7 for deutans. Okabe–Ito orange `#e69f00` scores higher for
  protans but drops to 79 for tritans, and it is too light (L\* 71) for
  0.5 pt lines on white. Vermillion (L\* 54) and blue (L\* 46) both read
  well as thin lines. In deutan and protan vision they look olive and
  grey-blue; in tritan vision, pink and teal.
- **Which is which.** Hourlines are blue and daylines vermillion. There is
  no strong reason for this choice; swap them by flag if the collaborators
  prefer.
- **Labels stayed black** until issue #20, when the owner asked for them in
  their line's color. Superseded by
  [§ Label colors follow the lines](#label-colors-follow-the-lines-issue-20-2026-12-04).
- **Storage.** `RenderHints.dayline_color` and `hourline_color` replace
  `line_color`. They are render hints, so changing them never invalidates
  the geometry. The renderer picks the color by `Polyline.kind`. An old
  `project.json` with `line_color` loads with the new defaults (the old key
  is dropped like the SVG canvas keys), since no flag ever set it.
- **CLI.** `--dayline-color`/`--hourline-color` accept any matplotlib color
  (`orange`, `C1`, `#123ABC`) and `parse_color` saves it as lowercase
  `#rrggbb` through `matplotlib.colors.to_hex`, which drops any alpha. So
  `project.json` always holds the format that `<input type="color">`
  reads and writes. The website should accept that format only (see
  PLAN's security list).

## PyPI publishing (Step 5.5)

PLAN Step 5.5, 2026-10-01. Commits 24e6381 (plan, README), 6551fcc
(`publish.yml`), 0094653 (0.2.1), 5a197e8 (approval gate to the backlog),
0d5765b (moved into `ci.yml`). First upload: `v0.2.1`, about 3.5 minutes
after the tag; https://pypi.org/p/accuratum. 0.2.1 was deleted on
2026-10-04 with the old repo; the fresh repo's first upload is 0.2.2
(70fe0f4), about 3 minutes after the tag. The publisher matched
unchanged (same owner, repo name, workflow and environment), and
GitHub created the `pypi` environment on first use.

- **Why now.** PyPI was to wait for the paper. The user moved it ahead to
  secure the name: a PyPI *pending* publisher does not reserve it, and if
  someone else registers it first the pending publisher is invalidated.
  Accepted at the time: the wheel made the library's source public while
  the repo was still private, so the PyPI page's GitHub links didn't
  resolve yet.
- **Trusted Publishing, no token.** The `pypi` job (`id-token: write`, on
  that job only) gets a GitHub OIDC token. PyPI trades it for a short-lived
  upload token because it matches the registered publisher: owner
  `aureliobarbosa`, repo `accuratum`, workflow **`ci.yml`**, environment
  `pypi`. Renaming `ci.yml` or the environment breaks publishing until the
  publisher on PyPI is edited to match. The PEP 740 attestation on PyPI names
  these same four values.
- **Why in `ci.yml`, not `publish.yml`.** The first version was a separate
  `publish.yml` on the same `v*` tag. It ran in parallel with the tests,
  and `needs:` can't wait on a job in another workflow. A PyPI version can
  never be reused, only yanked, so the upload must follow the tests. In
  `ci.yml` the `pypi` job follows `build`, which waits for `test` and
  `lint`, and uploads the same wheel as the GitHub Release. Rejected:
  `workflow_run` (artifacts from another run, a trigger zizmor flags) and
  a reusable workflow (PyPI matches the caller's workflow, not the
  reusable one).
- **Wheel only.** `build` still makes the sdist for the GitHub Release; the
  `pypi` job deletes `dist/*.tar.gz` before uploading. The wheel is pure
  Python (`py3-none-any`), so no platform needs the sdist.
- **Tag = version.** `build` fails unless the tag is `v` + `uv version
  --short`, so a mistyped tag stops before PyPI.
- **No approval gate.** The GitHub environment `pypi` allows only `v*`
  tags. Required reviewers need a public repo on the owner's plan (the
  checkbox doesn't show on a private repo), so a tag whose tests pass
  uploads without a click. Now that the repo is public: issue #61.
  Creating a `v*` tag stays an ask-first action in CLAUDE.md.
- **Hardening.** `ci.yml` got a read-only default token
  (`permissions: contents: read`); `release` and `pypi` widen it for
  themselves. The publish action is pinned by SHA.
- **README is the PyPI description,** so its relative links became full
  GitHub URLs.

## Website groundwork (Step 6)

Prepared 2026-09-30, before Step 6 starts. Nothing is built yet.

**Reference: Bingo** ([github.com/aureliobarbosa/bingo](https://github.com/aureliobarbosa/bingo),
live at bingo410.web.app), the same author's earlier web service:

- A stateless FastAPI service: each request carries the whole config and
  gets a PDF back. The page is Bootstrap and plain JavaScript, with no
  build step.
- The user saves and opens a JSON config file; `localStorage` keeps the
  last one. An uploaded logo travels as a data URI inside the JSON.
- A multi-stage Dockerfile, with every stage on one base image.
- Cloud Run in `southamerica-east1`, behind Firebase Hosting for a free
  HTTPS address.
- `deploy.yml` logs in to Google without keys (WIF) and deploys the image
  by digest. It is kept apart from `ci.yml` so it never runs on pull
  requests.
- A CI job starts the container and runs a smoke test.
- Security headers (CSP), request size limits and a per-IP rate limit.

**Measurements** (this dev container; Brasília, one half-year, default
grid):

| | |
|---|---|
| `build_plot` | 10.2–10.5 s |
| Render (SVG, PNG or PDF) | 0.13–0.18 s |
| Output size | SVG 82 kB, PDF 31 kB, PNG 334 kB (200 dpi) |
| Geometry | 62 lines, 19,276 points; 321 kB as JSON with 4 decimals |
| Project folder | `project.json` 8 kB, `polylines.npz` 296 kB |
| Peak memory | 260 MB (Bingo: 47 MB) |
| Imports | 0.9 s |

**Where the time goes.** About 85% of `build_plot` is astropy's
high-precision ICRS→AltAz transform, mostly erfa `epv00` (Earth position)
and `pnm06a` (precession-nutation). astroplan's sunrise and sunset take
6.2 s of the 10, through the same transform. astropy's
`ErfaAstromInterpolator(300 s)` made it slower (13.0 s against 10.5 s),
with the same result to 1e-6 plumb lengths. Getting to about 1 s would
take grouping the 66 transform calls into a few, or a simpler
sun-position formula. The website doesn't need that.

**What must differ from Bingo:**

- **Two routes, not one.** Bingo regenerates everything on each edit
  (0.25 s, 400 ms debounce). Here, `/api/plot` (spec → geometry, labels,
  title) takes about 10 s and runs from a button. `/api/render` (project →
  SVG) is fast enough to update live. This is the CLI's own split between
  generating a project and `--project`. The browser keeps the geometry and
  sends it back with each preview (321 kB, under Bingo's 4 MB request
  cap), so the service stays stateless.
- **No astropy downloads at run time.** On first use astropy fetched
  `finals2000A.all` and `Leap_Second.dat` (they are in
  `~/.astropy/cache`). On Cloud Run every new instance would download them
  again, need a writable home folder, and fail when the server is down.
  `iers.conf.auto_download = False` uses the tables bundled in
  `astropy-iers-data`. The error is under 0.9 s of time (UT1−UTC), which
  doesn't matter for a sundial.
- **Renderer without pyplot.** `render` calls `plt.figure()`, whose global
  state isn't safe when FastAPI runs requests in parallel threads. Use
  `matplotlib.figure.Figure()`.
- **Resources.** At least 512 MiB of memory, few requests at a time per
  instance, and a much stricter rate limit on `/api/plot` than Bingo's 120
  per minute. Cap the grid settings or keep them off the page: small steps
  would pass the 60 s timeout of Cloud Run and of Firebase Hosting.
- **Place search.** Nominatim allows 1 request per second, forbids
  search-as-you-type, and would see every visitor's search from the
  server's IP. The alternatives are coordinates, a map click (Leaflet and
  OpenStreetMap tiles, allowed in the CSP), or a search from the visitor's
  browser.
- **Preview as an SVG image**, not a PDF in an `<iframe>`. That avoids
  Bingo's `blob:`/CSP/Firefox pdf.js traps.

**Repo layout: monorepo, with `web/` as its own project** (user's
decision, 2026-09-30). `web/` has its own `pyproject.toml` and joins the
library through a uv workspace. The library stays at the repo root.

- *Two repos* were rejected, though they have real advantages: a library
  repo that shows only the library (for the paper, PyPI and a DOI archive),
  independent release timing, no cloud deploy setup in the library repo,
  and a site that can only use the public API. Against them: most early
  changes touch both parts, which means two commits plus a tag or pin each
  time; a local-path override to try unreleased library code; and two sets
  of docs and CI to maintain.
- *The website inside the package* (`accuratum/web/`, an `accuratum[web]`
  extra) was rejected because the PyPI wheel would carry a web server,
  HTML and JavaScript, and every website change would become a library
  version.
- *Why this layout:* one developer, early changes touch both parts, one
  set of docs drives the sessions, and the wheel stays library + CLI only.
  Splitting later is one `git filter-repo --subdirectory-filter web`.

**Wheel and PyPI.** The wheel goes out through the existing `v*` GitHub
Releases (`ci.yml` runs `uv build`). PyPI was to wait until the first
version of the paper was submitted. The user reversed that on 2026-10-01:
the wheel goes to PyPI from 0.2.2 on (Step 5.5).

**Traps to carry into Step 6:**

- `v*` tags are library releases. Website deploys need another trigger: a
  `site-v*` tag, or a push that touches `web/`.
- `deploy.yml` must never run on pull requests; the library repo will take
  outside pull requests after publication.
- The workspace shares one `uv.lock`, so the website's dependencies must
  install on the library's Python floor (3.12 since 2026-12-08; see
  § Python versions).
- The website imports only the library's public API. What it needed from
  `cli.py` became public in Step 6.1 (next section).

## Library prep for the website (Step 6.1)

2026-09-30. Commits a65dccd (solstice_timeframe), 0f3e232 and c2ea342
(overlays, path confinement), e04ef01 (Figure), 2a10cf0 (IERS), c898fa0
(validation), 0bebd86 (wheel smoke test).

- **Public API for the site.** `core.spec.solstice_timeframe(year,
  period, tz)` (it now rejects periods other than 0/1).
  `defaults.overlays`: `DEFAULT_OVERLAYS`, `default_render_hints()` (fresh
  overlay list per call), `resolve_image_path()`. The CLI keeps only
  argv, file checks and output.
- **`accuratum:` paths are confined to the package.** The resolved path
  must stay under the package root; `accuratum:../..` raises
  `ValueError`, which the CLI prints as an error.
- **Bare `Figure`, no pyplot.** pyplot's global figure list isn't
  thread-safe. A bare `Figure` saves PNG/PDF/SVG without a backend, so
  the CLI dropped `matplotlib.use("Agg")` and `plt.close`. The PNG came
  out identical pixel for pixel.
- **IERS: bundled tables, no downloads** (option *a* of three; the
  others were fresh tables baked into the Docker image, or fetched from
  Cloud Storage at startup). `core/astronomy.py` sets
  `iers.conf.auto_download = False` **and** `auto_max_age = None`.
  Without the second, every computation raised, because the bundled
  predictions (astropy-iers-data 0.2026.4.13) are older than 30 days.
  Geometry vs. the downloaded tables: at most 6.3e-5 plumb lengths
  (0.06 mm with a 1 m plumb). Past the table's end (about April 2027)
  astropy warns and falls back to mean polar motion, as it did with
  downloads on. The tables refresh when `uv lock --upgrade` bumps
  astropy-iers-data. The test runs a subprocess with `HOME` at an empty
  folder and sockets blocked; astropy ignores `XDG_*` when
  `~/.astropy` exists, so `HOME` is what works.
- **Spec validation** (in `__post_init__`, so `spec_from_dict` gets it
  too; it also turns `KeyError`/`TypeError` into `ValueError`, so callers
  catch one error): finite lat/lon, lon within ±180°, a known IANA zone
  (also blocks `../` names), timeframe 0 < span ≤ 366 days,
  `line_points` 2–10,000, `time_step_minutes` 1–240 (since #47 one of
  `TIME_STEP_MINUTES_CHOICES`, ADR-0012), day steps 1–183,
  `horizon_degrees` 0–45, `plumb_length` finite and > 0, `year`
  1901–2100 (ERFA's `epv00` warns outside 1900–2100; period 0 starts in
  December of the year before), `period` 0/1. Integers reject bools and
  floats. `sundial_type` stays checked in `build_plot`, the plug-in point.
  The bounds stop absurd values, not slow ones, so the site must not
  expose the grid. A `SundialSpec` is mutable, so assignment after
  construction skips the checks.
- **The wheel from a clean install works offline**: `fig/` is in it, the
  PDF has both overlays, and astropy writes nothing to an empty home.
  matplotlib and fontconfig do write their font caches to `~/.cache`,
  so the site's Docker image should build them at build time or set
  `MPLCONFIGDIR` to a writable folder. CI's tag-only `build` job
  repeats this check.

## Website first version (Step 6.1)

2026-09-30. Commits 0a7c182 (workspace), 67c4f8e (service), 244676d
(route), f5f250e (headers, rate limit), a89b43b (page). The flow is in
[web/docs/UX.md](../web/docs/UX.md).

- **Workspace.** `web/pyproject.toml` is `accuratum-web`, a uv workspace
  member with `accuratum = { workspace = true }`; one `uv.lock`. Sync
  with `uv sync --all-packages --extra dev --group dev`: a plain
  `uv sync --extra dev` removes the website's packages (`uv run` is
  inexact and leaves them). ruff needs `known-first-party` for
  `accuratum_web`, or isort sorts it as third-party. CI has a
  `test-web` job.
- **One route, `POST /api/sundial`.** Multipart form in, JSON out (two
  base64 PNGs at 150 dpi, one base64 two-page PDF via `PdfPages`; about
  690 kB). No label editing, so no live render route. The grid is fixed
  server-side (`GridConfig()` defaults).
- **Trust boundary in `sundial.py`:** colors `#rrggbb` only; titles and
  subtitles ≤ 80 characters with `$` escaped (matplotlib parses `$…$`
  as mathtext; `\$` shows a dollar); uploads PNG/JPEG ≤ 2 MB and ≤ 2000
  px a side (checked before decoding pixels), re-encoded as PNG into a
  per-request temp folder. The spec's own validation covers the rest.
- **Limits in `app.py`:** request ≤ 4.1 MB (413), POST without
  Content-Length is a 411, ≤ 2 files and 20 fields; 6 sundials per client
  per 10 min (in memory, per instance; client = first X-Forwarded-For
  entry, forgeable, revisit in Step 7); one computation per instance,
  held by a thread semaphore **inside** the worker thread until the
  computation really ends, so a 504 can't lift the cap; 50 s timeout.
- **Parallel half-years:** a 2-process `ProcessPoolExecutor` with the
  *spawn* context (forking a threaded server can copy held locks):
  13–15 s instead of 23 s. `create_app(workers=0)` runs them in the
  thread, which the tests use with a fast grid.
- **CSP:** `default-src 'self'`, plus `img-src data:
  https://tile.openstreetmap.org` and `connect-src
  https://nominatim.openstreetmap.org`; no inline script or style (a test
  checks the markup). Leaflet 1.9.4 is vendored (hashes match its
  published SRI). Leaflet sets styles through the CSSOM, which the CSP
  allows. Upload thumbnails use FileReader data: URIs, since `blob:`
  images aren't allowed; the PDF download uses a `blob:` link, which
  isn't a CSP-governed load. `Referrer-Policy:
  strict-origin-when-cross-origin`, since OSM's tile policy needs a
  Referer.
- **Nominatim from the browser**, only on a search submit or a map click
  (reverse geocoding for the default title), spaced ≥ 1.1 s. Nothing
  geocodes on the server.
- **i18n:** markup carries only `data-i18n*` keys; `locales/pt-BR.json`
  (default), `en.json`, `es.json` and `fr.json`; the choice is kept in
  `localStorage` when allowed. Tests check that the tables match, cover
  every key used, and that each language is in the selector and in
  `i18n.js`'s `LANGUAGES`. Only the page is translated; the drawing and
  PDF are not. Nominatim gets the same code as `accept-language`.
- **Checked in a browser** with Playwright (`uv run --with playwright`,
  Chromium headless, not a project dependency): the whole flow, no
  console errors, CSP violations or failed requests, no horizontal
  scroll at 360 px. `pt-BR.json` and `site.css` were written by a Sonnet
  subagent and reviewed here.
- **Found:** a long title (e.g. "Universidade de Brasília - Campus UnB
  Ceilândia") runs under the logo. The renderer centers the title in the
  header without fitting it between the overlays; the CLI has the same
  issue.
- **No "Home" link in the top bar** (issue #3, owner's choice): the
  clickable "Accuratum" brand already goes to `#/`, so the nav holds only
  About and Contact. `test_the_brand_is_the_only_home_link_in_the_top_bar`
  keeps it that way; `nav.home` is gone from every locale.

## Generate button and timing (issue #6, 2026-11-25)

- **The Details button says "Generate"** (`details.generate`: Gerar /
  Generate / Generar / Générer), since it is the last step. Renamed to
  "Draw" by issue #62. The Location
  page keeps `common.next`.
- **No fixed time in the wait message.** The old "about 15 seconds" was
  the 13–15 s measured on the dev machine; the deployed site takes about
  a minute (owner, 2026-11-25), and an old Threadripper 10–20 s.
  `details.computing` now says "can take up to a minute" with a live
  `{seconds}` count; a test bans digits in it.
- **"Sundial generated in X seconds."** ends the result page
  (`result.elapsed`, `#elapsed`). The owner asked for it to check future
  speed-ups (cache, numerics) on the real site. It is timed in the
  browser, request to response, so it includes the network and any Cloud
  Run cold start: what the visitor waits for, not the computation alone.
- **Workers start with the server.** `ProcessPoolExecutor` starts its
  processes on the first job, and each spawned worker imports astropy,
  astroplan and matplotlib before computing. The lifespan submits one
  `_warm_up` job per worker (`app.state.warm_up`), so this happens at
  startup. It doesn't help a Cloud Run cold start (uvicorn runs the
  lifespan before it listens, so that request still waits) or a slow CPU.
  Why the site takes about a minute isn't measured yet: profile
  `make_sundial` on Cloud Run before optimizing.
- Commits: 9b0fe36 (button), 6a1155f (counter), 2bd46b4 (elapsed), 5bb9205
  (warm-up).

## Hosting (Step 7)

Live at https://accuratum.web.app since `site-v0.1.0` (2026-10-06); the
current deploy is `site-v0.1.6` (issue #9: gallery images regenerated; 0.1.5 was the issue #4 label fixes). Bingo's Docker, Cloud Run,
Firebase Hosting and WIF setup carried over.

- **Client IP behind the CDN** (1b2b1e3): Firebase Hosting's Fastly CDN
  calls Cloud Run, so the rate limit reads `Fastly-Client-Ip` first.
- **Image** (6ebda9b): two stages on `python:3.11-slim-bookworm` (3.15 since
  2026-12-08, § Python versions), both
  packages installed as wheels, non-root, matplotlib's font cache built at
  image build time. `scripts/smoke.sh URL` posts one sundial and checks the
  PNGs, the PDF and the headers. No Docker in the dev container: the image
  is built and smoke-tested only in GitHub Actions.
- **`deploy.yml`** (f987a34): tests → build → smoke test under 2 CPUs/2 GB
  (prints peak memory) → push → deploy by digest → smoke test on the public
  URL. The Google steps run only on `site-v*` tags with the repo variables
  set; a manual run on `main` is a dry run of the image. Cloud Run: 2 vCPU,
  2 GiB, 0–3 instances, 60 s timeout, a runtime service account without
  roles, region `southamerica-east1` (in `deploy.yml`, `firebase.json` and
  `setup-gcp.sh`).
- **Google side** (854140b): `scripts/setup-gcp.sh` (idempotent; rerun it
  to re-apply the WIF condition, see § Agents on GitHub issues) and
  `firebase.json` (empty `hosting/public`, everything rewritten to Cloud
  Run).
- **Memory:** the dry run peaked at 1159 MiB, so `--memory=2Gi` stays
  (92e10b8). CPU, not memory, uses up the free tier first.
- **Speed:** the owner sees about a minute per sundial on the site, against
  10–20 s on their machine (2026-11-25); the result page now shows the
  time (§ Generate button and timing). A newer Python didn't close the
  gap; interpolating erfa's terms might (§ Speed: where the time goes).
- **First-deploy traps:** create the project from the Firebase console's
  *Add project* (it shows the terms; skipping them gives Bingo's misleading
  403 on `addfirebase`). `firebase hosting:sites:create` is the only command
  that says whether a site name is free. Analytics off, Blaze on the
  existing billing account, a budget alert of a few dollars. Use is
  counted without it since #54 (§ Usage counters).
- **Deploy traps:** see § Traps (`RepoDigests`, and how to check a deploy
  when the page looks unchanged).

## Version footer (2026-11-26)

- **`/api/health` returns `{"status", "site", "library"}`**, the installed
  versions of `accuratum-web` and `accuratum` (`importlib.metadata`). The
  page's footer fetches it and shows both (`footer.version`, worded by the
  owner, redrawn on a language change); `scripts/smoke.sh` prints it, so the deploy
  log names what went out.
- **Why the health route and not a new one:** it was already public and
  already polled by the smoke test; one route answers both "is it up" and
  "which build is it". Only our own two packages are exposed, not astropy &c.
- **Bump `web/pyproject.toml` (and run `uv lock`) before each `site-v*`
  tag**, or the footer still shows the old number and the deploy looks
  like it didn't happen, which is the confusion this footer removes.
- Not checked in a browser here: Chromium needs system libraries the dev
  container lacks, and installing them with sudo was refused. Checked:
  structural tests, the route through uvicorn, and smoke.sh's output.
- **First deploy it confirms: `site-v0.1.3`** (1a4811b, 2026-11-26), green
  in Actions; `https://accuratum.web.app/api/health` answered site 0.1.3,
  library 0.2.3.

## About page (2026-11-27)

- **Long texts are one HTML fragment per language**,
  `static/locales/<name>/<lang>.html`, put by `i18n.js` into any element with
  `data-i18n-html="<name>"` (re-fetched on a language change; a missing
  language falls back to pt-BR). Short UI strings stay in the JSON tables.
- **Why not the other options** (owner chose, 2026-11-27): JSON keys per
  paragraph cut the prose into escaped one-line pieces and need HTML in
  strings for the links; Markdown rendered in the browser ships ~50 KB of JS
  for five paragraphs; Markdown rendered on the server adds a dependency
  and a route; every language inside `index.html` grows the main page. If
  long texts multiply (FAQ, method), rendering Markdown on the server
  (Python `markdown`) is the next step: it changes how fragments are
  made, not how the page loads them.
- **`web/docs/about.md` is the owner's original**, written by hand in
  Portuguese (only spelling, grammar and punctuation were corrected). A test
  checks the pt-BR fragment matches it word for word, so edit both. en, es
  and fr were translated by Claude straight from Portuguese, each linking
  the Tower of the Winds in its own Wikipedia.
- **Fragments go in with `innerHTML`**, so tests allow only `p`, `a`,
  `em`, `strong`, `href="https://…"` links, and no `src`/`style`/`on*`.
  They also check every translation has the original's paragraphs and tags.
- **Fact fixed in the text:** the Earth's orientation comes from the IERS
  tables bundled in `astropy-iers-data` (Bulletin A from the USNO, B from
  the Paris Observatory), not "NASA data"; the Sun's position is Astropy's
  own model (ERFA). The IERS gives the Earth's orientation only.
- Not checked in a browser (no Chromium here, see § Version footer):
  checked the structural tests and that uvicorn serves each fragment under
  the CSP.
- **Deployed as `site-v0.1.4`** (4c13ddc): live about 5 min after the tag
  push; `/api/health` answered site 0.1.4, library 0.2.3, and the four
  fragments return 200 on accuratum.web.app.

## Contact page (issue #2, 2026-12-09)

- **Same mechanism as About:** `static/locales/contact/pt-BR.html`, loaded
  by `data-i18n-html="contact"`. `web/docs/contact.md` is the owner's
  original, and a test checks the fragment against it word for word (its
  title, rules, images and list bullets are skipped as layout), so edit both.
- **Every language has it** (`TEXTS` lists `contact`). en, es and fr were
  translated by Claude from Portuguese. The degree names are rendered
  loosely (the Licenciatura as a "teacher-training degree"), "Escola nas
  Estrelas" keeps its name with a translation in brackets, and the
  suggested issue title is translated too, so visitors can read it. The
  `common.wip` string is gone: nothing shows it any more.
- **How to reach the authors** came from the README's Authors section
  (Lattes, LinkedIn, GitHub, ORCID; the owner added LinkedIn and ORCID the
  same day). Each biography ends with its links; collaboration goes through
  LinkedIn, gallery photos through LinkedIn or a GitHub issue.
- **Fragments may now hold `img` and `hr`,** and links to a view of the
  page (`href="#/gallery"`). The markup test runs on every fragment file
  and allows an image only as `src="img/<name>.jpeg|png" alt="…"`, a file
  that exists in `static/img/`: same-origin, so the CSP's `img-src 'self'`
  is untouched.
- **The authors' photos live in `web/accuratum_web/static/img/`,** moved
  out of `accuratum/fig/` where they were first committed (bd401e4):
  everything in `fig/` ships in the wheel to PyPI, and only the website
  shows them. They are shown uncropped (one is portrait, one landscape),
  floated left of each biography; an `hr` clears the float.
- **Corrections to the owner's text** (grammar and spelling only): "tendo
  atuado *como* coordenador", "coorientou", "Python". The last line read
  "Nos mande uma foto pelo com o nome da cidade", with the channel
  missing; the owner then rewrote that line.
- **The gallery repeats the invitation** (owner, 2026-12-09):
  `locales/gallery-invite/<lang>.html`, above the grid, is the Contact
  page's last paragraph without its link to the gallery. A test keeps the
  two equal in every language, so change both together.
- Not checked in a browser (no Chromium here): the structural tests pass
  and the app serves the fragment and both photos.

## Speed: where the time goes (2026-11-26)

Measured on the dev container, one core (`taskset`), Brasília, the website's
default grid, both half-years run one after the other.

- **A newer Python doesn't make it faster** (the site stayed on 3.11 for
  this until 2026-12-08; § Python versions moved it to 3.15 for other
  reasons, and re-measured the import time below). The frozen
  `uv.lock` installs on 3.14 from wheels alone (every compiled dependency
  has cp314 wheels; none has cp315 yet), but 3.11.16 and 3.14.10 time the
  same: compute 19.5 vs 19.9 s, render 2.7 vs 2.6 s. 3.14 imports slower
  (2.6 vs 0.8 s). This dropped the backlog's "newest Python" item before
  any Dockerfile change.
- **Why:** cProfile of one half-year (11.0 s): `erfa.epv00` 4.4 s (Earth
  position and velocity) and `erfa.pnm06a` 3.7 s (precession–nutation),
  plus `dtdb` 0.8 s, all C code under `SkyCoord.transform_to` → `apco`.
  They run for every sample, in `get_sun_altaz` (4.6 s) and in astroplan's
  sunrise/sunset search (6.4 s).
- **`ErfaAstromInterpolator`** (`astropy.coordinates.erfa_astrom`, a
  `ScienceState` used as `with erfa_astrom.set(...)`) computes those terms
  on a coarse grid and interpolates. Time and largest polyline
  difference from the exact run, in plumb lengths (span 5.7):

  | step | Brasília | 60°N 10°E | 0° 170°E | 75°N 10°E | max diff |
  |---|---|---|---|---|---|
  | exact | 19.8 s | 18.0 s | 19.5 s | 17.7 s | — |
  | 300 s | 25.8 s | 24.2 s | 25.6 s | | 1.3×10⁻⁶ |
  | 3600 s | 8.2 s | 7.4 s | 8.4 s | | 4.1×10⁻⁶ |
  | 6 h | 7.0 s | | | 5.7 s | 2.2×10⁻³ |
  | 1 day | 5.2 s | | | 4.4 s | 2.2×10⁻³ |

  Finer than the dial's own sampling is slower, not faster. The polylines
  kept the same shapes (same NaT cut) in every case.
- **Rendering** (PNG at 150 dpi + PDF, both pages) is about 2.7 s: not
  the bottleneck.
- The site's "about a minute" is these 20 s spread over 2 vCPUs, on
  slower cores, plus any cold start; not profiled on Cloud Run yet.
- **Superseded by § Speed: issue #34**, which acted on these findings.

## Hour labels on the drawing (issue #4, 2026-11-27)

- **The bug.** Hour labels went below the *first* sample and above the
  *last*. That assumes every hour line runs bottom→top, true for the
  Dec→Jun frame only. In Jun→Dec (`--period 1`) the samples start at the
  June solstice, which is the upper curve at every latitude, so both labels
  pointed inward and sat on the solstice daylines (Caracas, Toronto,
  Santiago in the issue). `test_hourline_label_above_first_below_last`
  pinned the bug: its line ran downward.
- **The fix.** The side comes from geometry: the lower endpoint's label
  hangs below it (`va="top"`), the upper one's sits above it. Collisions
  are grouped by side (`va` for hours, `ha` for days) instead of by
  `selector["end"]`, since the bottom label is the `"start"` one in one
  frame and the `"end"` one in the other. Selectors keep `end`: it is the
  label's identity, not its side.
- **Unchanged:** Dec→Jun drawings, including both example projects
  (period 0). Hour lines that start or end mid-drawing (sun under the 10°
  cut, e.g. Toronto 07h/18h) still put their label inside the dial; that
  needs more than a side rule (#64).

**Follow-up: text boxes** (owner's review on the same branch). Most hour
labels still touched a line with one corner ("0" or "h"), and a few hit a
date label (Edinburgh 11h under 12/21). The checks compared anchor points
only, and the text box started exactly at the endpoint while the solstice
curve under it is slanted.

- **Placement now knows the text size.** `font_size_in_data_units`
  rebuilds matplotlib's scale from the default `RenderHints` (axes size,
  equal aspect, 5 % autoscale margins) without importing matplotlib;
  `text_box` uses DejaVu Sans widths (0.64 em per digit or "h", 0.34 for
  "/"). A renderer test checks both against the drawn text, wide and tall.
- **Height is hinted to whole pixels:** 0.86 em at 72 dpi, 1.03 at 100 and
  150 dpi (the site), 0.98 at 200 (the CLI). `TEXT_HEIGHT_EM` takes the
  tallest.
- **Each label moves outward until its box (+0.1 em) clears every line,**
  starting 0.2 em from the endpoint, up to 2 em. If that fails it tries
  the direction its own line would continue past the endpoint. At high
  latitude, lines meet the steep solstice curve almost flat, with
  neighbours just above and below and empty dial straight ahead
  (Reykjavik 06h/07h/20h/21h would be lost without it).
- **A label still blocked, or whose box overlaps a placed one, is
  hidden.** The anchor rules (per-axis tolerance, plumb disk) stay
  unchanged and run first.
- **Measured** with a script that renders each dial and intersects every
  drawn text box with the lines and the other boxes, in pixels: 26 dials
  (0° to 64°, both hemispheres, both frames) went from 4–12 labels
  touching a line per dial to none, with no overlapping pairs. Four
  hours lost their only label, all of which sat on crossing lines
  (Santiago 07h, Sydney 06h, Edinburgh 19h) or on a date (Edinburgh 11h).
- **Known limit:** the boxes assume the default figure size and label font.
  `--label-fontsize` and custom hints don't re-place labels.
- Both example projects were regenerated (they dated from 0.1.0: green
  lines, pre-Step-5 geometry) in a separate commit.
- **Released** as accuratum 0.2.4 and `site-v0.1.5` (57943c0), the branch
  fast-forwarded into `main`. CI passed and uploaded 0.2.4 to PyPI; the
  deploy went live with `/api/health` reporting site 0.1.5, library 0.2.4.
- **Issue #9: the landing-page gallery was stale after that release.** The
  carousel PNGs in `web/accuratum_web/static/gallery/` are committed
  output of `cd web && uv run python -m accuratum_web.gallery`, not built in
  CI or at deploy, so a placement change in the library does not reach them
  until someone reruns it. They were regenerated with 0.2.4 (hour and date
  labels now clear of the lines) and released as `site-v0.1.6`. **Trap:**
  after any change that moves labels or lines, rerun that module and commit
  the PNGs together with the site version bump. The frame shown depends on
  the run date (`half_year(today)`), so the subtitles change at each
  solstice too.

## README for a non-technical audience (issue #10, 2026-11-27)

- **The README is an entry point for spreading the project,** not a
  manual. In order: the website's logo (`accuratum/fig/logo.png`), badges,
  a short description based on the About page, how to use the website
  (with `web/accuratum_web/static/gallery/brasilia.png`), installing with
  `pipx` / `uv tool install` / `uvx`, a "For developers" pointer, authors
  (Lattes CVs; GitHub only for Marco, Paulo has none) and the license last.
- **Two languages:** `README.md` in English and `README_pt-BR.md` in
  Portuguese, each linking to the other. The rule (update pt-BR whenever the
  README is rewritten) is in CLAUDE.md.
- **Technical content moved to `docs/DEVELOPERS.md`,** for now a verbatim
  copy of the old Install, CLI, Project folders, Library and Development
  sections, with relative links (it is not on PyPI). Improving it is
  issue #52 (done 2026-12-19, see § DEVELOPERS.md rewrite).
- **Absolute URLs everywhere in both READMEs** (`raw.githubusercontent.com`
  for images, `github.com/.../blob/main/` for links), because `README.md`
  is the PyPI description (see § PyPI). Images on `main` only show once the
  files are on `main`.
- **Badges, option (b) chosen by the owner:** one `ci.yml` badge (lint +
  library tests + website tests in one workflow) and one `deploy.yml` badge
  as the website signal. GitHub badges are per workflow, not per job, so
  separate library/website test badges would need `ci.yml` split in two
  (agents can't edit workflows). CI runs only on PRs and `v*` tags, so the
  `ci.yml` badge shows the latest PR or tag run, not `main`.
- **No outside pull requests for now.** Both READMEs carry the owner's
  wording: bug reports and suggestions as issues; would-be contributors
  contact prof. Marco Barbosa by LinkedIn or e-mail.
- **From now on, changes come in through GitHub issues** (owner,
  2026-11-27), so this task added nothing to PLAN.md.

## Scale bars instead of ticks (issue #12, 2026-12-02)

- **No axis ticks.** Two bars, one horizontal and one vertical, each one
  plumb (gnomon) long, with perpendicular end caps (markers `|` and `_`,
  so the caps keep a fixed size in points). A printed dial is scaled at
  print time (Step 2), so the bars say how tall to make the gnomon.
  The numbers they replaced were in plumb lengths and meant nothing on paper.
- **`Plot.plumb_length`** carries the length (renderers draw only what the
  Plot says). `build_plot` copies it from the spec; `load_project` takes it
  from the saved spec, so `project.json` does not store it twice.
- **Placement:** just outside the lower-left corner of everything drawn
  (polylines, plumb and label boxes measured by matplotlib, hand-moved labels
  included), with a gap of 3 % of the data extent. The bars carry
  `gid="scale-bar-x"`/`"scale-bar-y"`, which SVG output keeps as ids.
- **Trap: the bars must not widen the axes limits.** Drawing them as
  ordinary lines grew the limits by the label overhang plus the gap, so
  the drawing shrank and the labels came out ~7 % larger in data units than
  `defaults/placement.font_size_in_data_units` assumes, so placement would
  miss collisions. The renderer freezes the autoscaled limits and draws the bars
  with `clip_on=False` outside them; every `savefig` (CLI, website, gallery)
  uses `bbox_inches="tight"`, which takes them in. Measured on five real
  dials (−15.8°, 45°, 65°, 0°): the drawn/estimated em ratio is 1.000 again.
- **No text on the bars,** so there is nothing to translate on the website;
  both READMEs explain them.
- The gallery PNGs were regenerated (the #9 trap); they reach the site
  with the next `site-v*` release.

## Dashed daylines (issue #14, 2026-12-02)

- **Daylines are dashed by default; hourlines stay solid.** Two solid
  families crossing in the narrow middle of the dial read as noise. The
  hourlines are the ones a reader follows to tell the time, so they keep
  the solid stroke and the daylines step back. Compared on Brasília,
  Tokyo and Estação Comandante Ferraz (2026, period 0) and approved by the
  owner. The comparison images lived only on review branches; the owner
  asked that no image enter the PR.
- **`RenderHints.dayline_style`**, one of `LINE_STYLES` (matplotlib's
  named styles `solid`, `dashed`, `dotted`, `dashdot`), checked in
  `__post_init__`. It is a render hint, outside `spec_hash`, so changing it
  never invalidates the geometry. CLI: `--dayline-style`, saved in
  `project.json` and overridable with `--project` like the colors.
- **Old projects render dashed:** a `project.json` saved before this has
  no `dayline_style` key and takes the new default. Pass
  `--dayline-style solid` to get the old look.
- No hourline style option: nobody asked for one. Add it the same way if
  needed.
- The website takes the default through `default_render_hints()`, with no
  form field. The gallery PNGs are committed output (the #9 trap) and still
  show solid daylines. **Not regenerated on purpose:** several open issues
  touch the gallery, and the owner will regenerate it once after all of
  them (`cd web && uv run python -m accuratum_web.gallery`). Done with
  issue #22 (00c9cea, § Gallery page).

## No caption under the carousel (issue #16, 2026-12-04)

- **The landing carousel shows the image only.** Its `<figcaption>` repeated
  the city name that is already in each PNG's title, so the element, the
  line in `app.js` that filled it and its CSS rule were removed.
- **No optional `caption` field in `gallery/index.json`:** the owner chose to
  remove the caption now and design it later, when photos of real Accuratum
  sundials join the gallery and each needs its own caption.
- **`alt` keeps the city name.** Screen readers can't read the title inside
  the PNG, so it is the only way they learn which place is shown.
- No gallery PNG changed, so this doesn't run into the "regenerate the
  gallery once at the end" note of § Dashed daylines.

## No leading zeros on the labels (issue #17, 2026-12-04)

- **Hours read `7h`, dates `6/8`** (`f"{hour}h"`, `f"{month}/{day}"` in
  `defaults/labels.py`). The format stays inline, with no helper: a later
  issue will regionalize the date format and decide its shape then
  (it did: § Localized date labels, where `6/8` became `8/6` in pt-BR).
- **Placement isn't affected.** Labels are found by `selector`, never by
  text, and each one is anchored at its line end (hours centred, dates
  right/left aligned). The only effect is the narrower box from
  `text_box`. A label pushed out until its box clears the lines may now
  stop a little nearer its endpoint (Edinburgh p0 `7h`: 0.04 nearer), so
  it keeps the same `GAP_EM` from the line. On Brasília and Edinburgh
  2026 p0 the same labels are shown and hidden as before.
- **Saved projects keep their old texts** until `--regenerate`, because
  labels live in `project.json`. `example-projects/` and the web gallery
  were left as they were. The owner regenerates the gallery once, after
  the other gallery issues (see § Dashed daylines).
## Localized subtitle dates (issue #19, 2026-12-04)

- **The website's default subtitle is `21/06/2026 → 21/12/2026`,** written
  the visitor's way. Each locale table has a `details.dateFormat` pattern
  (`dd`, `mm`, `yyyy`) that `formatDate` in `app.js` fills in: pt-BR, es and
  fr `dd/mm/yyyy` (the usual numeric date in Brazil, Spain/Latin America
  and France), en `mm/dd/yyyy` (the owner asked for the US order).
- **A pattern in the locale table, not `Intl.DateTimeFormat`:** the output
  then doesn't depend on the browser's locale data ("en" vs "en-GB"), and a
  test can pin it (`web/tests/test_static.py`).
- **The connector is ` → ` (U+2192).** The DejaVu Sans font that matplotlib
  uses has the glyph, so it shows in the PNG and PDF. Checked by rendering.
- **Switching language rewrites the subtitles the visitor hasn't edited**
  (`resetTitles()` on `languagechange`). Edited ones stay as typed.
- **Only the website changed.** The library's `default_subtitle`
  (`yyyy-mm-dd / yyyy-mm-dd`) has no language, so the CLI, the example
  projects and the gallery keep the ISO form. The gallery PNGs show the ISO
  form until the gallery is regenerated with website-style subtitles, if the
  owner wants that.
- Since issues #21 and #5 the dates are the exact solstices' local dates,
  sent by `GET /api/half-years`, not the 21st (see § Half-year in progress
  by default).

## Label colors follow the lines (issue #20, 2026-12-04)

- **Date labels take the dayline color, hour labels the hourline color.**
  Far from the equator the two families run close together and black
  labels don't say which family they belong to (Estação Antártica
  Comandante Ferraz, −62.08, −58.39, is the extreme case the owner gave).
  This supersedes "Labels stay black" of § Line colors. The worry there,
  thin colored text being hard to read, didn't hold up on Ferraz and
  Brasília at the default 7 pt: vermillion (L\* 54) and blue (L\* 46) are
  dark enough on white.
- **`RenderHints.label_color_from_line: bool = True`.** The renderer picks
  a label's color by `label.kind` from the same `colors` dict as the lines.
  Kinds outside it fall back to `label_color`: a hand-added label is
  `"custom"` (`label_from_dict`'s default), so it stays black. The title,
  the subtitle and the scale bars always use `label_color`.
- **CLI:** `--label-line-color` / `--no-label-line-color`
  (`argparse.BooleanOptionalAction`, `default=None` so "not given" keeps the
  saved value). Saved in `project.json` and overridable with `--project`,
  like `--dayline-style`.
- **Old projects take the new default:** a `project.json` saved before this
  has no `label_color_from_line` key, and `hints_from_dict` fills it from
  the dataclass, same as the dashed daylines (§ Dashed daylines). Pass
  `--no-label-line-color` for the old look.
- **The website** takes the default through `default_render_hints()`, with
  no form field (`web/tests/test_sundial.py` pins it).
- **Placement isn't affected:** color is a render hint and never moves a
  label. Ferraz 2026 p0 shows and hides the same labels as before.
- The gallery PNGs still show black labels: not regenerated on purpose
  (see § Dashed daylines).
- Commit: 4dd9e06.

## Localized date labels (issue #18, 2026-12-04)

- **December 21 reads `21/12` in pt-BR, es and fr, and `Dec 21` in en**
  (a teacher's feedback in the issue; formats chosen by the owner). Day
  and month have no leading zeros (`6/8`, `Aug 6`, see § No leading
  zeros). Hour labels (`7h`) are the same in every language.
  `date_label(month, day, lang)` in `defaults/labels.py` is the one place
  the format lives.
- **English month names are hard-coded** (`ENGLISH_MONTHS`), with no
  babel, `locale` or gettext: the system locale would make the output
  depend on the machine, and four languages need one table.
- **The language is a label-generation parameter, not part of
  `SundialSpec`:** `build_plot(spec, label_lang="pt-BR")`. It changes the
  labels only, so it stays out of `spec_hash` and no saved project goes
  stale. `build_plot` checks it before the slow part
  (`check_label_lang`), so a bad hand-edited value fails at once.
- **Saved as `Project.label_lang`**, a top-level `label_lang` key in
  `project.json` next to `labels`. `--regenerate` reads it, so new labels
  keep the project's language. A `project.json` saved before this has no
  key and loads as pt-BR; its saved texts (`12/21`) stay as they are until
  `--regenerate`, as in § No leading zeros.
- **CLI: `--label-lang {pt-BR,en,es,fr}`, default pt-BR** (owner's choice),
  which turns the CLI's default date text from `12/21` into `21/12`.
  **With `--project` it needs `--regenerate`** (a parser error otherwise).
  Relabelling a saved project from its selectors was considered and
  dropped. Swapping the texts in place keeps positions and collision
  checks made for the other text's width (`Dec 21` is wider than
  `21/12`). Re-running placement on the saved polylines would drop label
  edits just as `--regenerate` does, and would save only the ~10 s of
  geometry.
- **Text widths:** `CHAR_WIDTH_EM` in `defaults/placement.py` knew only
  digits, `h` and `/`. It now has DejaVu Sans advances (measured with
  `FT2Font`, `linearHoriAdvance`) for the space and every letter of the
  English months that is not ~0.64 em. Unlisted characters stay 0.64. The
  renderer test checks `text_box` against the drawn text for `Dec 21`,
  `Jul 4` and `May 30`. With the old table `Dec 21` came out 9 % too wide.
  The widths were measured on matplotlib 3.10. matplotlib 3.11 (locked
  since Python 3.15 support, af07d06) draws digits and `/` ~4 % narrower
  (`12/21` 4.24 %), so the test tolerance went from 2 % to 4.5 % (cd63535).
  A too-wide estimate only makes placement more cautious. Re-measure the
  table if the error ever grows.
- **Website:** the page sends `lang` (`I18N.lang`) with the request.
  `SundialRequest.lang` must be one of `LABEL_LANGUAGES` (a 422
  otherwise); a request without it, from a page cached before the change,
  gets pt-BR. `build_pages` passes it through
  `functools.partial(build_plot, label_lang=...)`, which pickles for the
  process pool. A test keeps the page's language list equal to the
  library's. Switching language after generating doesn't redraw the
  result, the same as the subtitles of § Localized subtitle dates.
- **Placement checked by rendering** (2026 p0): Brasília and Ferraz in
  pt-BR show and hide the same labels at the same spots as before
  (day/month uses the same characters as month/day). New York p1 shows the
  same 27 labels in en as in pt-BR.
- `example-projects/` and the gallery PNGs still show `12/21`: not
  regenerated on purpose (see § Dashed daylines). The library's subtitle
  (`defaults/titles.py`, ISO dates) was out of scope and is unchanged.
- Commits: 80a4257 (library and CLI), 61a974e (website).

## Hour lines on exact hours (issue #13, 2026-12-04)

Commits ed8d1f0, d9feb4b, 26c1f30. The report: no hour label between 9h
and 15h at Brasília and Caracas; 9h and 15h drawn twice at New York and
Beijing. The owner suspected DST. It wasn't DST.

- **Twins: rows weren't on the hours.** `hourline_grid` put rows at local
  mean midnight + the frame's earliest sunrise + 1 min + k·step, so each
  labelled line sat up to ±10 min off its hour (New York Dec→Jun +9 min,
  Brasília +7/−1, Caracas −8/−4). Where rows fell at hh:50 and hh:10 (New
  York and Beijing Jun→Dec), both passed the closed
  `|minute_offset| <= step/2` test and took the same text and selector.
  Most twins lost the collision check; 9h and 15h survived where the lines
  fan out. `test_hourline_within_half_step_tolerance` pinned the bug.
- **Fix (ed8d1f0).** Rows sit at whole multiples of the step after
  *standard-time* midnight (`utcoffset − dst` at mid-frame,
  `_standard_utc_offset` in `core/timegrid.py`, the clock the labels
  already read). The sun-up window is still measured from local mean
  midnight, so lon ±170 keeps its hour lines (tested with Pacific/Auckland
  and Pacific/Pago_Pago). Labelled lines are exactly on the hour
  (`minute_offset` 0), half-hour zones included (Kolkata tested).
- **Half-open selection (d9feb4b).** `[-step/2, step/2)` holds exactly one
  row of an evenly spaced grid, so a step that doesn't divide 60 can't twin
  either (40 min: 0:40 and 1:20 both read 1h).
- **"Selectors carry `hour` but not `minute_offset`" left the backlog.**
  Rows a step apart inside a sun-up window shorter than 24 h have distinct
  standard times of day, so `hour` alone is unique. It could repeat only
  if the window passed 24 h, which needs |lat| > 75°, already rejected.
- **Missing mid-day labels: the plumb exclusion (26c1f30).** Its radius
  was 12 % of the data extent, which the 10° cut fixes at 2·cot 10° ≈
  11.34 plumb lengths on every dial: 1.36 plumb lengths everywhere.
  Tropical noon shadows end much closer (Brasília 12h: 0.14 and 0.82;
  Caracas: 0.26 and 0.69), so every end from 10h to 14h was dropped. The
  radius is now `0.5 × plumb_length` (`PLUMB_EXCLUSION`): the hour lines
  crowd the plumb on the plumb's scale, not the drawing's.
- **Tried.** 0.06 × extent gives the same labels as 0.5 plumb lengths at
  the default cut (they differ only with another `horizon_degrees`). 0.25
  plumb lengths or no disk add 11h/13h or a 12h huddled against the plumb
  mark (New York p1 top, Brasília bottom). Exempting only the far 12h end
  would give one label where 0.5 gives 10h, 12h and 14h.
- **The plumb mark counts as a placed text box** (`PLUMB_MARK_EM = 0.25`,
  the renderer's 10 pt² circle beside 7 pt text), so a label over it is
  hidden. The smaller disk alone doesn't guarantee that: a label can face
  the plumb (New York's June curve) or be pushed out.
- **Renders (2026, both periods, six places).** Brasília and Caracas show
  10h, 12h and 14h. New York and Beijing have one 9h and one 15h line.
  Edinburgh and Ferraz gain mid-day labels (Edinburgh p1: 4 hours to 8).
  Lines moving up to 10 min change a few collisions: Edinburgh p0 and New
  York p1 lose `6h`, Caracas loses `18h`. All three are short lines ending
  beside a date label or mid-drawing (the known limits, § Hour labels on
  the drawing).
- **Traps.**
  - The longitude-wrap test compared lit samples with Greenwich within
    5 %. Snapping shifts each dial's rows against the sun, so it now
    allows one sample per day.
  - The standard offset is read once, at mid-frame. A zone that changed
    its *standard* offset mid-frame would leave half its lines off the
    hour, and unlabelled.
  - `zoneinfo` gives Europe/Dublin a negative winter DST, so its
    "standard" time is IST (UTC+1) all year, for the grid and the labels
    alike. Not changed here.
  - Saved projects, `example-projects/` and the gallery keep their old
    rows until regenerated (the owner regenerates the gallery).

## Exact solstices (issue #21, 2026-12-04)

Commits 366e162 (`solstice_instant`), b06ac4e (frames on the solstices'
local dates), dbe889e (last dayline on the frame end).

- **No library finds the solstices.** astropy 7.2, astroplan 0.10 and ERFA
  have no seasons function. `core/astronomy.py` `solstice_instant(year,
  month)` root-finds the sun's apparent geocentric ecliptic longitude
  (`get_sun(t).transform_to(GeocentricTrueEcliptic(equinox=t))`) at 90° or
  270°, the almanac definition. Newton's method from the 21st with the
  sun's mean motion as the slope: about 5 `get_sun` calls of ~10 ms each
  reach 0.1 s, and `lru_cache` makes repeats free (the website asks on every
  request). It lives in `astronomy.py` so it runs under the bundled-IERS
  config (no downloads; the no-network test calls it). `core/spec.py`
  imports it; a spec still holds no astropy object.
- **Checked against USNO** (`aa.usno.navy.mil/api/seasons`, UT rounded to
  the minute; `tests/core/test_astronomy.py`): 1901, 2000, 2026, 2027 and
  2100 agree within 46 s, except 2100 at about 1 min, where UT depends on a
  predicted ΔT (astropy keeps today's leap seconds). Before 1960 and past
  the leap-second table ERFA warns "dubious year", as the rest of the
  pipeline already did for those years.
- **Each frame end is the solstice's local date** in the location's zone,
  at local midnight (`solstice_date`; the grids use only the dates).
  **Trap: one UTC instant falls on two dates.** 21 Dec 2026 20:50 UTC is
  the 22nd in Tokyo; 22 Dec 2027 02:42 UTC is still the 21st in Brasília.
  So one `(year, period)` has different frames in different zones.
- **A solstice's own date starts the new half-year** (`half_year_on(day,
  tz)`), as the gallery already did: on that day the dial to print is the
  one that begins. `next_half_year` gives the one after. The gallery's
  `half_year(today)` uses the solstices' UTC dates, one frame for every
  city (the cities' dates differ by a day at most, only on a solstice).
- **Trap: the last dayline missed the frame end.** `np.arange(first,
  last + 1, 7)` reaches the end only for whole weeks; 21 Jun → 21 Dec 2026
  is 183 days and its last line was 20 Dec. The end is a solstice, whose
  curve bounds the dial. `_dayline_days` (`core/timegrid.py`) always ends
  on it: a leftover under half a step moves the line before it there
  instead of adding one, because lines a day apart overlap near a solstice
  (two dashed curves out of phase). Gaps stay within ½–1½ steps (6–9 days).
  Brasília 2026 p1 keeps 27 daylines, the last now on 21 Dec; the drawing
  looks the same, since the declination barely moves in a day there.
- **Saved projects keep their frames.** `load_project` hashes the stored
  timeframe and never recomputes it (test in `tests/core/test_project.py`);
  `--regenerate` recomputes it from `year`/`period`, now on the exact dates.
- `example-projects/` and the gallery PNGs were not regenerated; the owner
  does it once after the open gallery issues (see § Dashed daylines).

## Half-year in progress by default (issue #5, 2026-12-04)

Commits c5e9738 (CLI), d4c2a04 (request and `GET /api/half-years`),
9b404af (the page's dropdown). Built on § Exact solstices.

- **Why.** The website's year field always gave December → June and June →
  December of that year, and the CLI defaulted to period 0: in December
  both started with a half-year already over. The owner's call: "show
  possible semesters to print and allow the user to select them".
- **CLI.** With neither `--year` nor `--period`, the half-year in progress
  today at the location (`half_year_on(_now(tz).date(), tz)`, in its
  timezone). `--year` alone keeps period 0, so old scripts draw the same
  frame; `--period` alone takes the current year. The default folder name
  follows. Tests patch `accuratum.cli._now`, never the real clock.
- **Website request.** The form sends the first page's `year` and
  `period`; `SundialRequest.half_years` is that one and `next_half_year`
  of it (after Jun → Dec of Y comes Dec → Jun of Y+1). Both must be within
  1901–2100, so `(2100, 1)` is a 422. **A form without `period`** (a page
  cached from before) gets 0: the two halves of its year, as it showed.
- **`GET /api/half-years?lat=&lon=`** returns `{"half_years": [{year,
  period, start, end}, ...]}`: the half-year in progress at the place and
  the two after it, with ISO local dates (`upcoming_half_years` in
  `sundial.py`). Three, not two: the page offers each one that has its
  successor in the list, because the second page's subtitle needs the
  successor's dates; this also keeps Jun → Dec 2100 out without a special
  case. The server answers because it has the timezone lookup and the
  solstices; the browser has neither. Not rate-limited: cached solstices
  and one `timezone_at` call. A bad place is a 422 (FastAPI's own 422 for
  a missing or non-numeric parameter).
- **The page** fetches it as soon as a place is chosen (again on reaching
  the details if that failed). The dropdown (`first_half_year`) defaults to
  the half-year in progress. The fieldset legends and the result captions
  name each page's half-year ("June 2026 → December 2026",
  `details.halfYear0/1` with `{from}`/`{to}` years) in the pages' order;
  `details.year` and `details.period0/1` were replaced in place in all four
  tables. Default subtitles come from the server's dates; changing the
  first half-year rewrites the ones not edited, like the year field did.
  The PDF is named from the first page's start to the second's end
  (`accuratum-brasilia-2026-06-2027-06.pdf`).
- **Not checked in a browser.** The dev container has no JS engine; the
  endpoint and a POST starting with Jun → Dec 2026 were checked with curl
  against a local server, and the JS structure by `web/tests/test_static.py`.

## Gallery page (issue #22, 2026-12-04)

Commits 122f454 (page), 96f80d6 (random carousel), e649858 (19 places),
00c9cea (regenerated images). The open choices were made by the lead
session for the owner, who approved the plan; all are reversible.
**Since #75** every place but Brasília is drawn in a random style, and
Brasília in black and grey with UnB's black logo (§ Gallery in random
styles below).

- **A Gallery page between About and Contact** (`#/gallery`,
  `nav.gallery`: Galeria, Gallery, Galería, Galerie, right after
  `nav.about` in all four tables). It lists every image of
  `gallery/index.json` in the manifest's order, in a grid
  (`repeat(auto-fill, minmax(min(100%, 280px), 1fr))`: one column at
  400 px, two around 720 px, three in the 1000 px view). Each image is a
  plain same-origin link to its PNG, to open it full size, with
  `loading="lazy"`: the section is `hidden` until visited, so the landing
  page doesn't download 19 images. One fetch of the manifest fills both the
  page and the carousel.
- **No captions or descriptions** (owner: they would need translating).
  The `alt` is the place's name, the only way screen readers learn it.
- **No invitation text or LinkedIn link yet** (added later with the
  Contact page, issue #2). The "send a photo of your
  sundial to the developer via LinkedIn" line waits for the owner to review
  a Portuguese draft. **Trap:** `test_no_scripts_or_styles_from_other_sites`
  allows only `https://github.com/` links in `index.html`, so a LinkedIn
  link there must widen that test (a link in a locale HTML fragment, like
  About's, already passes its own checks).
- **The carousel shows six images picked at random on each page load**
  (`CAROUSEL_SIZE = 6`; `pickRandom` is a Fisher–Yates shuffle of a copy,
  stopped after six swaps: no repeats, and the page keeps the manifest's
  order). Autoplay, arrows and reduced motion are unchanged and cycle
  through the six only. Its element ids became `carousel`/`carousel-img`,
  so "gallery" names only the page. No JS engine here: the test pins the
  constant and the shuffle as text.
- **Brasília always opens the carousel** (owner, 2026-12-10). `pickCarousel`
  puts the entry whose image is `CAROUSEL_FIRST = "brasilia.png"` first and
  adds five picked at random from the rest. It finds Brasília by its file
  name, not by being the manifest's first entry, so reordering `PLACES`
  can't change the carousel. If the file ever leaves the manifest, all six
  are random again instead of the carousel breaking.
- **19 places replace the 10 university campuses**, in the issue's order
  (`Place`/`PLACES` in `gallery.py`). Brasília, Toronto, New York,
  Santiago, Caracas, Lisbon, Paris, Tokyo and Beijing keep their old campus
  coordinates (Brasília is UnB's); the others are city centres to about
  0.01°. Ciudad de México left; "Lisboa" is now "Lisbon" (`lisbon.png`).
  `test_each_place_lies_in_its_own_time_zone` checks every place's
  `timezone_at` zone, to catch a flipped sign. The Ferraz station
  (−62.08, −58.39) gets `America/Argentina/Ushuaia`, since King George
  Island has no zone of its own; the website would pick the same.
- **What each image shows:** the half-year in progress (the solstices' UTC
  dates), titled with the place's name, with date labels in pt-BR
  (`LABEL_LANG`) and the subtitle the website writes for a pt-BR visitor,
  `21/06/2026 → 21/12/2026` (issue #19's form, `subtitle_for(frame)`), on
  each place's own solstice dates: New Delhi, Tokyo, Beijing and Sydney end
  on 22/12/2026. Done in `gallery.py`, not the library, whose
  `default_subtitle` stays ISO for the CLI. To go back to ISO, drop the
  `replace(..., subtitle=...)` in `generate`.
- **Logo:** Accuratum's everywhere except Brasília, which keeps UnB's
  (the package default); `logo_for` now keys on the place's name.
- **The manifest's `city` key is now `name`** (`{name, image, subtitle}`):
  the Antarctic station isn't a city. `app.js` reads `entry.name`.
- **`brasilia.png` keeps its name:** both READMEs link it by absolute URL
  (the slug test says why).
- **Regenerated once, after the code** (00c9cea): June → December 2026
  with every drawing change on `main` until then, namely dashed daylines
  (#14), no leading zeros (#17), hour lines on exact hours (#13), localized
  date labels (#18), labels in their lines' colours (#20) and the exact
  solstices (#21). 19 PNGs at 120 dpi, 4.1 MB (was 2.1 MB for 10); 3.5 min
  on the dev container. `test_the_published_gallery_is_complete` now also
  fails if a PNG of a place that left the list is still in the folder.
  The images reach the site with the next `site-v*` release (the #9 trap).
- **Looked at:** Brasília, Juneau, Stockholm, Sydney, Luanda and Ferraz.
  The long Ferraz title fits between the logo and the compass. Juneau
  (58.3° N) and Stockholm (59.3° N) end before the December solstice and
  Ferraz (62.1° S) starts after the June one: the 10° horizon cut (§
  Latitude range).
- **Seen on Luanda, library-side, not fixed here:** in Jun → Dec 2026 the
  unlabelled hour line nearest sunset (hour-line row 32) has 58 samples
  below the horizon cut *inside* its run. `_row_to_hourline` drops NaT
  samples and joins the rest, so a straight segment runs down the right
  edge between 6/9 and 1/11. Brasília's rows have no such gap. Fixed in
  issue #28 (§ Hour lines broken at a gap).
- Not checked in a browser (no JS engine or Chromium here): the
  structural tests, plus a TestClient check that `/`, the manifest and a
  PNG are served under the CSP and that `lisboa.png` is gone.

## Release 0.3.0: one version number for library and site (2026-12-04)

- **The site carries the library's version.** Released together as
  `v0.3.0` (wheel to PyPI) and `site-v0.3.0` (deploy); the site jumped from
  0.1.6 to match. Owner's decision: one number tells which library a site
  runs.
- **A release that changes only the site adds a letter:** `site-v0.3.0a`,
  then `b`, `c`… while the library stays at 0.3.0. The next library release
  drops the letter again.
- **Trap (PEP 440):** in `web/pyproject.toml` write the letter as a local
  version, `0.3.0+a`. A bare `0.3.0a` is read as the alpha pre-release
  `0.3.0a0`, which sorts *before* 0.3.0, and `/api/health` would report
  it that way. `deploy.yml` doesn't compare the tag with the version; only
  `ci.yml` checks `v*` tags against `pyproject.toml`.
- **Why 0.3.0 and not 0.2.5:** new features (label colors, label
  languages, exact solstices, the half-year endpoint) and changed defaults
  (the CLI draws the half-year in progress and writes dates as `21/12`).
- **History rewritten before the release:** the 22 commits since 822d723
  were already on GitHub without issue references. Each message got a
  `Fixes #n` line (`Refs #22` for the gallery: its LinkedIn invitation is
  still a draft), and the hashes cited in this file were updated to the
  rewritten commits; `main` is force-pushed before the tags.

## Website test warnings (2026-12-04)

- **`httpx2` instead of `httpx` for the test client.** Starlette 1.7.0's
  `TestClient` prefers `httpx2` and raises a `StarletteDeprecationWarning`
  when it falls back to `httpx`; a later Starlette may drop the fallback.
  Only the web `dev` group needed it; no code imports it. Locked at
  2.16.2, the newest release more than two weeks old (2.18.0 was hours
  old), with the floor at `>=2.16`.
- **Expected astronomy warnings are filtered for the whole web suite**
  (`filterwarnings` in `web/pyproject.toml`): ERFA "dubious year" past the
  leap-second table, `epv00` for 2100 (past J2000 ± 100 years), and
  astropy's mean polar motion past the bundled IERS tables. **Trap:**
  `solstice_instant` is `lru_cache`d, so each warning appears in
  whichever test first computes that solstice; per-test marks would
  depend on test order. The library suite still shows the same warnings
  (14, from the USNO checks in `test_astronomy.py` and two CLI tests;
  filtering them is #65) **Superseded by #65:** the library now
  silences them itself and these filters are gone; see
  [§ Expected astropy warnings](#expected-astropy-warnings-issue-65-2026-12-19).

## Python versions: floor 3.12, site on 3.15 (2026-12-08)

Commits 3fe16aa (floor), 6281fb4 (pydantic), 3a7e441 (image, dev
container), 4fad12b (CI).

- **Two separate choices.** What we *run on* (Dockerfile, CI, dev
  container) is private and reversible, so it follows the newest Python
  whose wheels exist. What we *declare* (`requires-python`) is the only one
  that shuts people out: raising it later is free, lowering it means
  backporting whatever newer-only syntax crept in.
- **Why 3.12 and not 3.15.** The program reaches people through the
  website and through pipx/uvx; nobody is expected to import it. uvx
  fetches its own Python, but pipx uses the system's (Ubuntu 24.04 has
  3.12, Debian 13 has 3.13), and pip on an older Python doesn't fail: it
  silently installs the last release that accepts it. There is no audience
  yet, so the floor stays as low as costs nothing.
- **Why not 3.11.** numpy 2.5 and contourpy 1.4 had dropped it, so
  `uv.lock` forked (numpy 2.4.6 below 3.12, 2.5.5 above) and CI and the
  image, both on 3.11, ran the older branch. At 3.12 the lock has one
  version of everything.
- **Keeping the floor honest:** ruff's `target-version` is `py312`, and
  CI's `test` runs the library on a matrix of 3.12 and 3.15, the two ends
  the classifiers claim. The wheel is built and smoke-tested on 3.12.
- **Trap: the lock covers only 3.15.** A workspace's Python range is the
  intersection of its members', so once the site requires `>=3.15`,
  `uv sync` and `uv run` refuse 3.12 even for the library alone. The 3.12
  job therefore skips the lock: `uv venv && uv pip install -e ".[dev]"`,
  then `.venv/bin/pytest`. That is also what a pipx user gets (newest
  dependencies, no lock). `uv version`, `uv build` and `uv pip` don't
  check the workspace, so the wheel job runs on 3.12 unchanged.
  `test-web`, `deploy.yml` and `claude.yml` use only 3.15, like the
  Dockerfile: the site runs on the image and nowhere else, so its floor
  needs no test.
- **The site on 3.15 took one upgrade.** It was first going to stop at
  3.14: the locked `pydantic-core` 2.46.5 (from FastAPI) had no cp315
  wheels and the slim image has no Rust compiler. `uv lock
  --upgrade-package pydantic` (2.14.4, pinning `pydantic-core` 2.50.5)
  fixed it; a sync with `--no-build-package` for every compiled dependency
  proves the install is wheels only. **Lesson:** a website-only dependency
  never limited the library, whose own dependencies had cp315 wheels all
  along. Check the newest release on PyPI before treating a missing wheel
  as a blocker.
- **Import time is the same.** The 2.6 vs 0.8 s of § Speed doesn't hold
  for an install like the image's (`--no-editable --compile-bytecode`):
  `import accuratum_web.app` takes 1.03 s on 3.12.16, 3.14.10 and 3.15.2
  once warm, on the dev container.
- **When to raise the floor:** when a scientific dependency drops 3.12
  (they follow SPEC 0, about three years per version), or when the real
  audience turns out to arrive only through the site and uvx. 3.15's lazy
  imports are the one feature that might justify it earlier, and only if
  cold starts are measured to be a problem.
- **Not built here:** the dev container has no Docker, so the 3.15 image
  is first built and smoke-tested by `deploy.yml`.
- **Dependency floors follow the Python floor** (same day, library
  only). The rule: a dependency's floor is the release in which it dropped
  Python 3.11; numpy's is its first release with 3.15 wheels. Only two had
  dropped 3.11: numpy (2.5.0; cp315 wheels from 2.5.2, so `>=2.5.2`) and
  timezonefinder (`>=9.1.0`). astropy, geopy, tzdata and astroplan still
  accept 3.11, so the rule leaves them alone.
- **matplotlib's floor is its newest release, `>=3.11.2` (user
  decision).** It still accepts 3.11, but 3.11.2 is the first with 3.15
  wheels (older ones build from source there), and it is the release the
  text-width tolerance of the tests was tuned for. matplotlib is
  conservative, so following its newest release costs little.
- **Trap: a floor can break another floor.** numpy 2.5 removed
  `np.in1d`, which astropy 7.1.x still calls, so `astropy>=7.1.0` next to
  `numpy>=2.5.2` could not even be imported. astropy went to `>=7.2.0`,
  the first that works. The lock never shows this, because it holds the
  newest versions. Check floors with a throwaway venv:
  `uv pip install --resolution lowest-direct ".[dev]"`, then pytest. Done
  on 3.12 and 3.15: 360 passed on both.
- **The lock got the newest of every library dependency**
  (`uv lock --upgrade-package …`, website packages untouched): astropy
  7.2.0 → 8.0.3, timezonefinder 8.2.2 → 9.2.0 (its data moved to
  `timezonefinder-data`; h3 is gone), geopy 2.5.0, tzdata 2026.6. No code
  change was needed.

## Release 0.4.0: library first, site later (2026-12-10)

- **`v0.4.0` released on its own; `site-v0.4.0` waits.** Library and site
  are both at 0.4.0 in their `pyproject.toml`, but the site is not deployed
  yet: the GCP configuration has to change first (owner's decision, next
  session). Until then the live site is `site-v0.3.0`.
- **Why 0.4.0:** the Python floor went from 3.11 to 3.12 and the
  dependency floors went up (astropy ≥ 8.0, numpy ≥ 2.5.2, matplotlib ≥
  3.11.2, …), which can break installs, and the status moved to Beta.
  Also in it: the compass rose fix (`rosa.png`, dbe361f), the hour-line
  NaT unit (c4d83c6) and, on the site, the Contact page in four
  languages, the gallery's photo invitation and Python 3.15.
- **Trap: a version bump needs `uv lock` too.** The first `v0.4.0` push
  was refused by CI's tag check because the `pyproject.toml` files still
  said 0.3.0 (fixed in a9b2620). That fix in turn left `uv.lock` at 0.3.0
  (fixed in 80a1786, the commit tagged). The Docker build syncs with
  `--frozen`, so a stale lock would go unnoticed there. Bump both
  `pyproject.toml` files, run `uv lock`, commit, then tag.

## SVG download on the website (issue #33, 2026-12-12)

Commits 7d3b689 (API), 3613e42 (page). Branch `feat/33-svg-download`,
merged after the owner's check.

- **A ZIP of two SVGs, not one SVG** (owner's choice). An SVG has one
  page and the site makes two half-years. Two downloads from one click
  trigger the browser's "allow multiple downloads" prompt (and mobile
  browsers keep only the first); a combined SVG wouldn't match the PDF's
  pages. Inside: `accuratum-2025-12-2026-06.svg`, named by the local
  solstice months, as the page names the PDF. The ZIP itself is the PDF's
  name with `-svg.zip`.
- **Same render, third `savefig`.** `make_sundial` saves each figure as
  PNG, PDF page and SVG, so nothing is computed twice. Cost: about 0.15 s
  per page; the ZIP (deflated) is ~64 kB for Brasília, the PDF's size.
  The API answers with `svg_zip` (base64) beside `pngs` and `pdf`.
- **matplotlib's default `svg.fonttype="path"`:** the texts are outlines,
  so the file looks the same without the fonts, and visitors' titles
  can't inject markup (they also appear as `<!-- -->` comments, escaped).
  The logo and compass are embedded as `data:image/png` (the uploads are
  already re-encoded by `sanitize_image`).
- **Checked in Chromium:** the SVG is the same drawing as the PNG. It
  opens smaller, since the size is in pt (537 × 303 pt for Brasília);
  it's vector, so that doesn't matter for print.
- **Layout:** the two downloads are grouped in `.downloads`
  (`margin-left: auto`) inside `.actions`, so with `space-between` they
  stay side by side on the right of Back instead of the SVG button sitting
  alone in the middle; on a phone the group wraps under Back.

## Label placement lessons (from the unmerged `labels` branch)

Ported to `defaults/placement.py`. Originally recorded in
`docs/LESSONS_LABELS.md` (`git show ad69d87:docs/LESSONS_LABELS.md`).

- **Labels sit at line endpoints only.** Day lines get `MM/DD` left of the
  first sample and right of the last; hour lines get `HHh` below their lower
  endpoint and above their upper one (issue #4; see § Hour labels on the
  drawing).
- **One day-line label per local month transition.** One hour-line label per
  row whose *middle* sample lies in `[-time_step/2, time_step/2)` of an
  exact hour; rows now sit on whole standard-time hours (§ Hour lines on
  exact hours). The middle sample avoids DST bias at the ends.
- **Day and hour passes share one set of placed labels**, with days first. At
  the period edges their endpoints converge, and hour labels must yield to day
  labels.
- **Plumb exclusion radius, hour labels only** (half a plumb length; it
  was ~12% of the data extent until issue #13). It kills the noon cluster
  at the plumb base.
- **Collisions are checked per axis:** day lines compare `|Δy|`, hour lines
  compare `|Δx|`. A 2-D box check let near-axis stacks slip through. Only
  labels on the same side are compared (Step 3).
- **Tolerances scale with the data extent** (~4% of `max(range_x, range_y)`).
  Fixed thresholds calibrated on unit-sized prototypes failed on ±6-unit
  plots.
- **Known limits:** extreme latitudes are untested. Collision math is in
  data coordinates, with text boxes estimated for the default render hints
  (see § Hour labels on the drawing). It is best-effort by design, which
  is why labels can be edited.

## Dev environment and multi-machine sync

- **Devcontainer:** `mcr.microsoft.com/devcontainers/python:3.15`, with the
  `.devcontainer/setup.sh` post-create script. uv for everything; build
  backend `uv_build`.
- **CI** (`.github/workflows/ci.yml`) runs `ruff check`, `ruff format --check`
  and `pytest` on pull requests and `v*` tags only. **A `v*` tag builds the
  wheel, publishes a GitHub Release and uploads the wheel to PyPI**
  (Step 5.5). A plain push to `main` triggers nothing.
- **Claude Code's state is per machine.** `CLAUDE_CONFIG_DIR` points to
  `/home/vscode/.claude-code`, which is the Docker volume `claude-code-state`
  (credentials, sessions, memory, plans), so it survives a container rebuild
  but never leaves the machine. `setup.sh` `chown`s the volume and seeds
  `settings.json` with `cleanupPeriodDays: 100000`, because the default
  30-day cleanup wiped the sessions during a 4-month break.
- **The Dropbox sync of sessions was dropped** (Step 6e, 2026-10-01). From
  1be0946 to then, the folders `projects, file-history, skills, agents,
  commands, plans, todos` were bind-mounted from `~/Dropbox/claude-code/`
  over that volume, so sessions moved between the 3 machines. It was dropped
  before going public: the `initializeCommand` created `~/Dropbox/` folders
  on the host of anyone opening the devcontainer, and the setup carried the
  same risk as the `.claude-data/` leak (transcripts next to the repo). The
  user wasn't using it on the main machine any more. `docs/` is the only
  shared context, and moving to another machine means a fresh session.
- **Trap: root-owned leftovers in the volume silently disable transcripts.**
  Docker created the Dropbox mount points (`projects`, `skills`, `agents`,
  `commands`) inside `claude-code-state` as root, and they stayed root-owned
  after the bind mounts were dropped. `setup.sh` only `chown`ed the top
  folder, once. Claude Code then failed every transcript write with
  `EACCES` (shown only in the extension's debug log), so sessions lived in
  memory alone. On 2026-11-23 a suspend/resume closed the VS Code panel and
  the session that made 97fe279 was lost for good, with nothing to
  `--resume`. Now `setup.sh` and `postStartCommand` both run `chown -R` on
  every container start. Check:
  `ls ~/.claude-code/projects/-workspaces-accuratum/*.jsonl`.
- **Only Claude editor tabs survive a restart.** After a suspend, a VS Code
  reopen or a container restart, the extension (v2.1.330) restores a
  session only from an editor tab (`claudeVSCodePanel`, which has a webview
  serializer). The primary and secondary sidebar views have none, so they
  always open a blank conversation (`resume: undefined` in the extension
  log), even though the transcript is safe on disk. Use "Claude Code: Open
  in New Tab" to keep sessions across restarts; otherwise reopen one from
  the Sessions list (Claude icon in the activity bar; its "active" filter
  hides finished sessions) or "Resume conversations". The extension's own
  binary, `~/.vscode-server/extensions/anthropic.claude-code-*/resources/native-binary/claude --resume`,
  stands in for the CLI, which isn't installed in the container.
- **uv versions (2026-11-26).** `uv_build>=0.11.6,<0.14` in both
  `pyproject.toml` files, and `UV_VERSION=0.13.8` in the Dockerfile. With
  the old `<0.13` bound, uv 0.13 couldn't use the `uv_build` bundled in it:
  it warned and fetched an older one from PyPI. Now `uv build -v` says
  "Using bundled `uv_build` backend". `setup.sh` installs the newest uv, so
  widen the bound when uv's minor version moves (0.14).
  **CI's uv moves only with the setup-uv hash (2026-12-08).** The hash pins
  the action's code, not uv: with no `version` input the action installed
  the newest uv on every run, so a breaking minor could reach CI and the
  deploy tests with no commit. Every setup-uv step now has
  `version: latest-known` and `require-checksums: true` (Astral's
  recommendation): the newest uv that commit of the action carries a
  checksum for (v10.4.0 → uv 0.13.9). To move CI's uv, bump the hash. CI
  can lag the devcontainer by a few patch releases.
  Checked for 0.13: none of 0.13.0's breaking changes touch us (Python 3.15
  becomes the default only for downloads, and the image runs with
  `UV_PYTHON_DOWNLOADS=never`), `uv lock` left `uv.lock` unchanged, and the
  0.2.3 wheel built with it has the same files as the one on PyPI (0.13
  switched its tar backend). Pick a uv release at least two weeks old.
- **Git is the source of truth for code and project context.** `.venv` and
  generated images don't travel. `uv.lock` is committed together with any
  dependency change.

## Traps

- **astroplan returned `datetime64[ns]`.** Everything else assumes `[s]`, so
  it was cast on the way out of `get_sunrises_and_sunsets` (b7aa3fd).
  astroplan is gone since #34 (our own Newton solver).
- **Nominatim allows at most 1 request per second** and the free service
  times out at random. Tests mock `accuratum.location.Nominatim` via
  `pytest-mock`. Real calls made CI flaky (fixed in PR #7, 8710e2e). In the
  README and CLI, `--lat-long` is the reproducible path.
- **Negative CLI coordinates need `=`:** `--lat-long=-15.78,-47.92`,
  otherwise argparse reads `-15.78` as a flag.
- **Single-file bind mounts break** when a program saves by writing a new file
  and renaming it. That's why only folders are mounted and `settings.json`
  isn't synced.
- **Ubuntu's `/bin/sh` is dash, which doesn't expand `{a,b}`**, so the
  devcontainer's `initializeCommand` runs through `bash -c`.
- **Bind-mount sources must exist before the container starts**, or Docker
  creates them owned by root. `initializeCommand` runs `mkdir -p` on the host
  first.
- **Generated PNG/SVG at the repo root are ignored** (`/*.png`, `/*.svg`,
  1f10f86). Assets in subfolders (`accuratum/fig/`, `images/`)
  stay tracked.
- **A stale `accuratum.egg-info/` at the repo root hides the real
  version.** It's left over from the old setuptools build, and it's
  git-ignored. The repo root is on `sys.path`, so
  `importlib.metadata.version("accuratum")` reads it before the uv-build
  metadata. Found at 0.2.0: it still said 0.1.0, and so did the
  provenance in every new `project.json`. Delete it on each machine
  (`rm -rf accuratum.egg-info`). Bumping the version also needs
  `uv lock` (0b569cd).
- **`{{index .RepoDigests 0}}` broke the deploy (site-v0.1.1, 2026-11-25).**
  `ubuntu-latest` moved to Ubuntu 26.04 with Docker 29 from late
  October 2026, and Docker 29's containerd image store gives *every* name a
  digest entry, so the local `accuratum-web@sha256:…` came first. gcloud
  then looked for it on Docker Hub (`mirror.gcr.io/library/accuratum-web`):
  "Image … not found". deploy.yml now keeps only the entry starting with the
  Artifact Registry image name and fails if none matches. A tag runs the
  workflow file *at that tag*, so a fix needs a new `site-v*` tag.
  `site-v0.1.2` (4c67e6d) passed every step, the public smoke test
  included (confirmed 2026-11-26).
- **"I see no change on the site" doesn't mean the deploy failed.** Until
  the page shows its version, check the deploy from the outside:
  `curl -s https://api.github.com/repos/aureliobarbosa/accuratum/actions/workflows/deploy.yml/runs`
  (no login needed on a public repo, and no `gh` in the dev container),
  then `/actions/runs/<id>/jobs` for the steps. `curl -sI
  https://accuratum.web.app` shows a `last-modified` equal to the image's
  build time, since the static files' mtime is when the wheel was installed.

## Workflow lessons

- **Reassess the remaining steps after each one.** Finishing a step often
  makes a later one cheaper or unnecessary. Example: the planned custom SVG
  renderer looked replaceable by matplotlib's SVG output after Step 2.
  Propose the simplification before carrying on with the plan as written.
- **Run a subagent's tests in the main thread before trusting them.** Treat
  untracked files as possibly agent-written until you have checked them.
  Unverified agent output was almost deleted as "speculation" during the
  rewrite.

## Security cleanup before going public (Step 6)

- **What leaked:** commit ******* (2026-07-03, "add claude-data") committed
  all of `.claude-data/` (the Claude Code config dir): `.credentials.json`
  (OAuth tokens), `.claude.json` + `backups/`, `projects/` (session
  transcripts), `file-history/`, `shell-snapshots/`, `ide/`, `settings.json`,
  `mcp-needs-auth-cache.json`, `.last-cleanup`. 8b32634, ******* and 3be533e
  untracked it, but it stays in history of `main`, `origin/main` and the
  local branch `restore-claude-sessions`. Tag `v0.1` does not contain it. The
  repo was private, so only people with access could see it. Claude data then
  synced through Dropbox bind mounts, dropped in Step 6e; it now stays in
  the per-machine `claude-code-state` volume.
- **Scan (gitleaks 8.30.1, 195 commits, all refs):** one rule hit,
  `generic-api-key` in `.claude-data/ide/34437.lock` (*******). Trap:
  gitleaks did NOT flag the OAuth tokens in `.claude-data/.credentials.json`
  (*******, 8b32634); a pickaxe (`git log --all -S'sk-ant'`) found them.
  Treat the tokens as leaked regardless. The current tree (tracked and
  untracked) is clean. Non-secret personal data outside `.claude-data`:
  `/home/vscode` paths (harmless devcontainer user) and two emails (the
  author's, and the creator's credit in the docs).
- **Hardening (5636ae0):** `.gitignore` covers `.claude-data/`,
  `.claude/settings.local.json` (now untracked), `.credentials.json`, `.env*`.
  CI has a `secrets` job: gitleaks (pinned version and checksum, not the
  action, which needs a license for organizations) over the full history
  (`fetch-depth: 0`). It fails on the old history until it is rewritten.
- **Rewrite procedure** (never in the working repo): `git clone --no-local`
  into a separate folder, then `git filter-repo --invert-paths --path
  .claude-data/ --refs *******^..main`. Trap: a full-history filter-repo
  strips the GPG signatures GitHub puts on web-made commits, so it rewrote
  212 of 216 commits, `v0.1` and every PR ref. The range limit rewrote only
  the 42 commits from the leak on; older hashes, `v0.1` and the other
  branches kept theirs. Verify (`git log --all -- .claude-data` empty, main's
  tree unchanged, gitleaks clean), then map the doc hashes through
  `.git/filter-repo/commit-map`.
- **Image rights (2026-10-01).** `accuratum/fig/` ships in the wheel.
  - `rosa.png`, then the default compass, is pixel-identical to Commons'
    3840 px rendering of
    [File:Rosa_dos_Ventos.svg](https://commons.wikimedia.org/wiki/File:Rosa_dos_Ventos.svg).
    That file is CC0 and needs no attribution; it is User:Rehua's
    derivative of an OpenClipart drawing. Found through the Commons API: a
    lookup by SHA-1 fails for renderings of SVGs, but the aspect ratio
    (540 × 545 ≈ 3840 × 3876) pointed to the file. **Since 2026-12-19**
    `rosa.png` is gone: the bundled `compass_S.png` and `compass_N.png`
    are the same rose with an all-black letter, edited by the owner
    (§ North up).
  - Look-alikes are CC BY-SA 3.0 and would need attribution: Compass Rose
    English North.svg and its translations, from Serg!o's BrújulaN.svg.
  - The UnB logo (`unb_basic.jpg`) is the university's, and UnB is named in
    LICENSE.md. The unused `unb.jpg` was removed (c68ed1f).
    `logo.png` is the project's own. `escola_nas_estrelas.jpeg` was unused
    and had no confirmed right, so it was removed (6967fcb). The 0.2.1
    wheel that still held it was deleted from PyPI.
- **A fresh repository, not a second rewrite (2026-10-04).** After the
  force-push, GitHub still served the pre-rewrite commits by hash, the leak
  included, and Support could take months to purge them. Hiding the hashes
  with another rewrite would not have made them unreachable in a public
  repo: the Activity page lists force-pushes with the old tip, Actions runs
  name their commits, short hashes resolve (4-hex prefixes can be
  brute-forced), and a new force-push leaves new dangling commits. A
  rewrite would also have changed 54 hashes and both 0.2.x tags. Instead
  the old repo was renamed, an empty `aureliobarbosa/accuratum` created,
  and the clean `main` pushed as-is, so no hash changed. The old repo was
  then deleted, which removes the leaked objects from GitHub. The two
  leaked hashes were masked as `*******` in the docs (0cc4ca4); older
  commits still name them, and they point to nothing.
- **Credentials (2026-10-04).** The leaked `.credentials.json`, run with
  `CLAUDE_CONFIG_DIR=<empty tmp> claude -p hi`, gave "OAuth session expired
  and could not be refreshed". The owner rotated all passwords and signed
  every device out of claude.ai. The scan of the leaked transcripts was
  skipped: the repo was private and is deleted.
- **What stayed behind:** tags `v0.1`, `v0.2.0`, `v0.2.1` and their GitHub
  Releases, PRs #2–#7, and PyPI 0.2.1 (deleted after 0.2.2 was up, so the
  project was never empty; delete a release, never the project, or the
  name is freed). New first release: v0.2.2 (70fe0f4).
- **Who can open PRs (2026-10-04).** Settings → General → Pull requests
  is set to *Collaborators only* (a GitHub option since 2026-02): outsiders
  can still fork, read and comment, but not open a PR. As a second layer,
  Settings → Actions → General requires approval before workflows run on
  PRs from all external contributors. `ci.yml` already used `pull_request`
  (not `pull_request_target`) with a `contents: read` token, so a fork PR
  never saw secrets; the risk removed is wasted runner minutes and cache
  poisoning. Before approving an outside run, read its diff to
  `.github/workflows/`, `pyproject.toml` and the tests: approving runs
  their code. Collaborators on a personal repo can push to `main`, hence
  the planned ruleset.
- **Dropped: sharing Claude's setup in the repo** (skills, plans, memory
  under `.claude/`). Keeping Claude's data in the repo is what led to the
  leak.

## Agents on GitHub issues (2026-11-23)

Goal: agents pick up issues without a machine left on, ask before coding,
and hand over a PR for review.

- **Chosen: `anthropics/claude-code-action`** (`.github/workflows/claude.yml`).
  It runs on GitHub's runners, is started from the issue itself, and CI
  already runs on PRs. Rejected: an always-on home machine running headless
  `claude` (credentials and uptime to look after, and no `gh` in the dev
  container), and a self-hosted Actions runner (on a public repo, PR code
  could run on the machine). Claude Code on the web with a scheduled routine
  stays an option if polling for issues is ever wanted.
- **Branching:** the owner works on `main` or on a branch (trunk-based
  development was dropped on 2026-12-14: issue #34 already ran on
  `perf/…` branches). A guided session stays on the checked-out branch;
  autonomous work always branches; when unsure, ask. Agents work on
  short-lived `claude/…` branches (the action's default prefix), one per
  issue, merged by the owner. CLAUDE.md § Unattended agents has the rules:
  plan comment → `@claude go` → PR. That's the Checkpoints rule, moved onto
  GitHub.
- **Who can start it:** only `github.repository_owner`, by the `agent` label
  or an `@claude` comment. Outsiders can still comment on a public repo, so
  the action's write-access check alone wasn't relied on.
- **WIF trap found while wiring it:** the provider condition was
  `assertion.repository == repo`, so *any* workflow in the repo holding
  `id-token: write` could get deploy credentials. `claude.yml` needs that
  permission (the action trades the OIDC token for the Claude App's token;
  GITHUB_TOKEN pushes don't trigger CI). The condition now also requires
  `workflow_ref` to start with `<repo>/.github/workflows/deploy.yml@refs/tags/site-v`.
  `setup-gcp.sh` re-applies it with `update-oidc` on every run, so rerunning
  the script fixes a provider created earlier.
- **Layers, from the outside in:** owner-only `if:` → the App's permissions
  (no `workflows`) → rulesets on `main` and on the `v*`/`site-v*` tags →
  WIF pinned to deploy.yml on tags. `--allowedTools` only saves prompts; it
  isn't a sandbox.
- **Rendered PNGs** go to `agent-out/` (gitignored), which the workflow
  uploads as an artifact, so visual approval works without committing images.
- **Setup traps hit on the way (2026-11-23/25):** the release tags need a
  *tag* ruleset (a branch ruleset turns `v*` into `refs/heads/v*` and
  leaves the tags open). `CLAUDE_CODE_OAUTH_TOKEN` copied from a terminal
  that wrapped it gets a space in the middle; the action then fails 2 s in
  with `Claude execution failed: result is_error:true` and no clearer
  message in the public view. Clean the token in an editor before pasting.
  `claude setup-token` bills whichever account is logged in on claude.ai in
  the browser. No `gh` in the dev container, so the App and the secret were
  set by hand instead of `/install-github-app`; the CLI is at
  `~/.vscode-server/extensions/anthropic.claude-code-*/resources/native-binary/claude`.
  First successful run: issue #6, plan in 39 s.
- **Trial closed (2026-11-26).** After `@claude go` the App opened PR #7
  (issue #6) and then PR #8 (issue #3) by itself, so *Collaborators only*
  doesn't block it and the "Create PR" link isn't needed. CI ran on both
  (an App's pushes trigger workflows, unlike GITHUB_TOKEN's) and passed.

## GitHub Actions versions (2026-11-25)

All actions bumped to their latest release. GitHub removed Node 20 from
runners on 2026-09-23 (Node 24 the default since 2026-06-16), so the
`node20` actions were already being forced onto Node 24; the bump makes that
official and drops the warning. Node 24 itself changes nothing here: the
project runs no Node code, the runners are GitHub-hosted (always newer than
the 2.327.1 minimum), and Node 24's lost platforms (macOS ≤ 13.4, ARM32) are
not used. What was checked in each major we crossed:

- **`actions/checkout` v4/v5 → v7.** v5: Node 24. v6: credentials persist to
  a separate file under `$RUNNER_TEMP` (claude-code-action's own examples use
  v6+, so the agent's git setup is fine). v7: ESM, and refuses fork-PR
  checkouts on `pull_request_target`/`workflow_run`, events we don't use.
  The `build` job was still on v4, out of line with the rest.
- **`actions/upload-artifact` v4 → v7.** v5/v6: Node 24. v7: ESM, opt-in
  `archive: false`. Our inputs (`name`, `path`, `if-no-files-found`,
  `retention-days`) are unchanged.
- **`actions/download-artifact` v4 → v8.** v5: single downloads *by ID* no
  longer nest; we download by `name`, unchanged. v6/v7: Node 24. v8: ESM,
  non-zip files are not unzipped, and a digest mismatch now fails the job
  (was a warning). Upload v7 and download v8 are the matching pair.
- **`astral-sh/setup-uv` v8.1.0 → v10.4.0** (still SHA-pinned; it publishes
  no floating major tags). v9: `prune-cache` defaults to `false`, so caches
  grow; the public repo's free 10 GB cache with LRU eviction absorbs it.
  v10: `enable-cache: auto` turns the cache off on `pull_request_target`,
  `workflow_run` and `release`, none of which we use.
- **`pypa/gh-action-pypi-publish` v1.14.2 → v1.14.3** (SHA-pinned; the SHA is
  the commit, `v1.14.3^{}`, not the annotated tag object). A security
  release (GHSA-5xjx-3w67-w9x9) with hash-checked dependencies inside.
- Already on the latest major via floating tags: docker/setup-buildx-action
  v4, docker/build-push-action v7, docker/login-action v4,
  google-github-actions/auth v3 and deploy-cloudrun v3,
  softprops/action-gh-release v3, anthropics/claude-code-action v1. All run
  `node24` or are composite.
- **Confirmed (2026-11-26):** the `v0.2.3` tag ran the build, Release and
  PyPI jobs, and PRs #7 and #8 ran checkout/setup-uv on `pull_request`,
  all green.
- **How to recheck:** `curl -s https://api.github.com/repos/<owner>/<action>/releases`
  for the tags, and the `runs.using:` line of `action.yml` at a tag for the
  runtime. No `gh` in the dev container.

## Speed: issue #34 (2026-12-14)

Branch `perf/issue-34-speed`. Commits: 1b195bd (cpu-boost), b5348fb
(erfa interpolator), 74971c6 (render in workers), 7ccb985 (own rise/set,
astroplan dropped), 6fbcd90 (Times from calendar fields), 80a97b3 (sun
interpolated). Done by two subagents in worktrees (library, web), checked
and merged in the main session.

- **Where the time was.** One half-year, Brasília: `build_plot` 10 s.
  astroplan's rise/set search was 6.6 s: it evaluates the sun at 150
  points per day for each rise and each set (~63k samples over 183 + 27
  days) to find two instants a day. The drawn points were 3.4 s (19k
  samples). Per-call overhead was never the problem; samples were.
- **Live site before:** 36 s cold, 27 s warm (`site-v0.4.0a`). The same
  work on the dev container with two workers took ~12 s, so Cloud Run's
  cores are ~2× slower, and a cold start adds ~9 s.
- **After, dev container:** `build_plot` 9.0 → 0.62 s per half-year
  (interpolator 2.2 s, own rise/set 1.4 s, calendar-field Times 1.3 s,
  sun interpolated 0.62 s). Full request with two warm workers 12.1 →
  2.2 s; serial (`workers=0`) 4.7 s. Drawing is now most of it.
- **The issue's ideas, and why they were dropped.** Fewer points: changes
  the drawing and buys little once a sample is cheap. Cache by location:
  map clicks rarely repeat exactly, colors/texts/logos/language vary, an
  in-memory cache dies at scale-to-zero, a persistent one needs a role the
  runtime account doesn't have on purpose. More cores: two tasks only,
  billed per vCPU-second; already one worker per half-year.
- **Own rise/set solver** (`get_sunrises_and_sunsets`, same contract):
  analytic first guess from declination and the hour angle at the cut,
  then vectorized Newton steps on the exact altitude (two at mid-latitudes,
  five next to a polar day, capped at 8). Polar days stay NaT, as astroplan
  returned them. It runs with exact astrometry (`ErfaAstrom`): its samples
  are spread over the half-year, see the next trap.
- **Trap: the interpolator pays off only for samples bunched in time.** It
  computes the terms at the grid hour on each side of every sample, so an
  hour line (one sample per day) costs more with it. All drawn points go
  through one `get_sun_altaz` call for that reason.
- **The two interpolation errors cancel.** Astrometry alone moves the
  drawing ~4×10⁻⁶ plumb lengths, the sun alone also ~4×10⁻⁶; together
  ~1×10⁻⁸ (the Earth-position errors cancel).
- **astroplan was the less exact one.** Old vs new polylines (default
  grid; Brasília, 60°N 10°E, 0.5°N 170°E, 45°S 170°W, 74.9°N 10°E):
  hour lines ≤ 1×10⁻⁸ plumb lengths; day lines' ends slide along the curve
  by up to 5×10⁻³, and one hour line at 74.9° lost one end sample. At the
  day lines' ends the sun's altitude (atan of 1/shadow length) is within
  2.0×10⁻³° of the 10° cut, against 6.9×10⁻³° before; the rest is the
  whole-second rounding of the instants (the sun climbs up to 0.004°/s).
  The drawings look the same.
- **Trap: astropy's `unix` format smears leap seconds** (up to 1 s off on
  a leap-second day). `utc_time` builds Times from calendar fields
  (`ymdhms`), which is exact and skips astropy's string parsing.
- **Render in the workers.** `make_page` computes and draws one page and
  returns PNG, SVG and a one-page PDF; pypdf (pure Python, no deps, web
  only) joins the PDFs in ~10 ms. Redrawing the PDF in the main process
  costs 0.35–0.5 s per page; a pickled Figure is ~300 MB. The joined PDF
  is ~68 KB instead of 61 KB (fonts no longer shared).
- **Trap: collect the workers' results before the temporary folder goes.**
  Uploaded logos travel as paths in the hints; `make_sundial` calls
  `list()` on the map inside the `TemporaryDirectory`.
- **Startup CPU boost** (`--cpu-boost`): a cold start imports astropy and
  matplotlib three times (server + two workers).
- **Scale to zero stays** (owner, 2026-12-14). `min-instances=1` would
  remove cold starts but bills an idle instance. There are almost no users
  yet; the target is ~100 teachers a year after the paper, and the owner
  pays only past ~50 h of use a month. A cold start is the price.
- **Not timed in tests,** on purpose (would need asv); each change was
  timed once by hand.

## Release 0.5.0 (2026-12-14)

- **Library and site together**, `v0.5.0` and `site-v0.5.0`, from the
  same commit. Minor bump: astroplan left the dependencies, and day-line
  ends moved (up to 5×10⁻³ plumb lengths, toward the exact 10° cut).
  Content: issue #34 (§ Speed: issue #34) and, on the site, the SVG ZIP
  (§ SVG download on the website).
- `site-v0.4.0` and `site-v0.4.0a` had been deployed before (the live site
  answered `0.4.0+a` on 2026-12-14); CLAUDE.md and PLAN.md still said the
  site was waiting for `site-v0.4.0`.
- **Live after the deploy:** CI and the deploy green; `/api/health`
  answered 0.5.0 about 270 s after the tag push. Three requests (Brasília,
  instance already warmed by the smoke test): 8.7, 8.3, 8.2 s, against
  27 s warm before. That is ~4× the dev container's 2.2 s, not the 2×
  guessed from compute alone: drawing and the network weigh more on Cloud
  Run. A cold start was not measured.

## Hour lines broken at a gap (issue #28, 2026-12-14)

Commits df414ea (builder), 5caea83 (gallery), aa6ee47 (label
direction).

- **The bug.** An hour line is one time of day across the frame. On the
  line nearest sunset (or sunrise), the sun can drop below the 10° cut
  for weeks in the middle of the frame and come back: near the equator
  the equation of time moves sunset back and forth more than the
  declination does. `hourline_grid` marks those days NaT, and the
  builder dropped every NaT and joined what was left, so a straight
  segment crossed the gap.
- **Where, default grid, 2026:** Luanda, Caracas, Cairo, Beijing in
  Jun → Dec (one evening line, 50–58 days of gap at Luanda and Caracas);
  Quito, Singapore, Lisbon in Dec → Jun (morning lines); Quito in both.
  Brasília has none in either frame: the issue's quote that the #13
  Brasília screenshot already showed it was wrong, as the owner saw.
- **One polyline with a NaN between runs, not two polylines.**
  matplotlib lifts the pen at NaN; `data_extent` and placement's
  `_segments` already skipped non-finite samples; the ends stay finite,
  so the labels still sit on real samples. Two polylines with the same
  hour would have produced duplicate label selectors. The contract is in
  the `Polyline` docstring. `project.json` /
  `polylines.npz` store the NaN as is.
- **Gallery:** only the four images in the current frame with a gap were
  committed. Regenerating changed all 19 PNGs, but the other 15 differed
  only in anti-aliasing (thousands of pixels off by a shade, nothing
  visible), so they were left alone. Like any drawing change, it reaches
  the site with the next `site-v*` release (the #9 trap).
- **Label direction stops at the break** (`_beyond`): it used every
  finite sample, so a short end run looked across the gap: Cairo 16h's
  3-sample end pointed (−0.72, −0.69) instead of (−0.91, 0.42), Quito
  7h's 2-sample start too (Jun → Dec). Both labels were hidden, so no
  gallery image changed, but restoring one by hand would have placed it
  wrong. It now reads only the run that holds the end; a 1-sample run
  has no direction (`None`), like any line too short.

## Release 0.5.1 (2026-12-14)

- **Library and site together**, `v0.5.1` and `site-v0.5.1`. Patch bump:
  a drawing fix with no API change (§ Hour lines broken at a gap). The
  four gallery PNGs it changes were committed before the bump (the #9
  trap).
- **Live:** both tags on 7861b68, annotated like 0.5.0's. CI and the
  deploy green; PyPI serves 0.5.1 and `/api/health` answered site and
  library 0.5.1 about 5 min after the tag push.

## Shorter image buttons (issue #35, 2026-12-14)

- **Both buttons say "Customize"** (one key, `details.customize`), not
  "Customize logo" / "Customize compass": each sits in its
  `.image-choice` beside the image's name and thumbnail, which already
  say which image it changes. Test: `test_each_image_button_just_says_customize`.
- **Site-only change:** it ships with the next site release (a letter
  suffix if the library doesn't change, see CLAUDE.md § Version numbers).

## Two first-half-year choices (issue #36, 2026-12-14)

- **The dropdown offers two options**: the half-year in progress and the
  next one. Six were too many to read. `HALF_YEARS_LISTED` went from 7 to
  3 in `sundial.py`: the list still has one more entry than the choices,
  because the last choice's second page needs its successor's dates. No
  page change: it already offers every entry that has a successor.
- **Site-only change**, like #35: it ships with the next site release.

## Remove badge on the custom images (2026-12-14)

- **"Use default" became a remove badge**: a red circle with an x (a
  "close badge") on a custom image's top right corner, `hidden` until an
  image is chosen. It is a `<button>` whose x is `aria-hidden`, so its
  accessible name is its translated `title` (`details.removeImage`); no
  new i18n attribute was needed.
- **Two boxes:** `.thumb-box` is the fixed, invisible 96x64 box that keeps
  the Customize buttons aligned (#35); inside it, `.thumb-frame` shrinks
  to the picture, so the badge sits on the picture's corner, not on the
  empty box's.
- **Placement (owner found the first one awkward):** top right kept, the
  web's convention for "remove"; top left was rejected as unexpected and,
  on phones, under the image's label. Instead the badge is 24 px (WCAG 2.2
  § 2.5.8 minimum target), `.thumb-box` reserves 12 px at its top and
  right for it (108x76 with border-box, still a 96x64 picture area), and
  the column gap before Customize is 1.5rem. A test reads those numbers.
- **Trap: a first attempt "broke everything"** (782a1cf, dropped unpushed).
  `setupImageChoice` ran before `route()`, so any error in it (likely a
  stale cached `app.js` or `index.html`, one looking for a button the other
  lacks) left the page with no view shown. Image setup now runs after
  `route()`; a test pins the order. No headless browser is available in
  the dev container, so check the details page by eye after changing it.

## Mirror-image dial (issue #27 reopened, 2026-12-16)

- **The bug.** The dial was a mirror image of the ground since v0.1:
  `project` drew the shadow's east component as +x while +y was its south
  component. With the N-up compass (before 0.4.0) the error showed
  north–south; 0.4.0 turned the compass to S up (`rosa.png`, dbe361f),
  which rotates the sheet by 180° and moves the error to east–west. No
  rotation undoes a mirror image. Found in a field test at Planaltina
  (owner): Precision Sundial's dial for the same place had the hour labels
  on the opposite sides from ours. Its PDF is in the owner's untracked
  `accuratum/fig/reference/`.
- **The fix** (b446933): `x = +L·sin(az)`, so the drawing is the ground
  seen from above turned 180°: S up, W right, as Precision Sundial draws
  it and as Paulo chose. The compass does not change. N up would be one
  more 180° turn plus an N-up compass (issue #51).
- **Day-line labels pick their side from geometry.** They assumed the
  sunrise end was on the left; it is on the right now. Same rule as the
  hour lines: `runs_right = xs[0] <= xs[-1]`.
- **Tests from the physics**, not from v0.1's output: sun north → shadow
  up, sun east → shadow right, and a handedness test (east × north must
  turn counterclockwise) that fails on any mirror image whatever the
  orientation. The old test had noticed the wrong sign in a comment and
  then locked it "bit-for-bit" because the user had validated visually.
  **Lesson:** a lock-down test of legacy output must not overrule a sign
  it already doubts; check one point against the physics instead.
- **Regenerated:** the gallery (bfcfbaa; the READMEs show its
  `brasilia.png` from `main`) and both example projects (3306efc).
  `example-projects/images/` held old PNGs with no project folder behind
  them, referenced nowhere and also mirrored; deleted (owner).
- **Trap: saved project folders keep the mirrored geometry.** The spec is
  unchanged, so the stale-spec check cannot see it and `--project` redraws
  the old `polylines.npz`. Folders from ≤ 0.5.1 need `--regenerate`.
- **Still to do:** field tests with the fixed dial, one in the northern
  hemisphere by someone else, and photos for the tutorial (issue #15).

## Release 0.5.2 (2026-12-16)

- **Library and site together**, `v0.5.2` and `site-v0.5.2` (1a11907).
  Patch bump: the mirror-image fix, no API change. The gallery PNGs were
  committed before the bump (the #9 trap). The site release also carries
  the site-only changes since 0.5.1 (#35, #36, the remove badge, the line
  color pickers).

## GitHub issues and labels (issues #43–#45, 2026-12-19)

- **Labels: one type plus one or more areas** (#45). The type is one of
  GitHub's defaults (`bug`, `enhancement`, `documentation`, `question`);
  the areas are new: `area: library`, `area: cli`, `area: website`,
  `area: process`, `area: ci`. The table is in CLAUDE.md § Working
  conventions. Five areas match the package's seams (`core/` and the
  renderers, the CLI, `web/`) plus the two kinds of non-code work.
- **No `blocked` label:** GitHub's own "blocked by" relationship does it,
  and a label would go stale. No priority labels either: one developer,
  and PLAN.md's status line says what is next.
- **`agent` keeps its meaning:** `claude.yml` starts on the `labeled`
  event with that label. **Trap:** `gh` here is logged in as the owner,
  so an agent that adds `agent`, or writes `@claude` in an issue or PR
  comment, starts the unattended workflow. Never do either from a session.
- **The backlog left PLAN.md** (#43): one issue per item, #53–#63, with
  the context and links to this file in the body. North up or south up was
  already #51 and got the context as a comment. The tutorial (#15) was
  closed as not planned by the owner on 2026-12-18, so only its field
  tests became an issue (#63). Pointers in this file now name the issues.
- **Unfinished tasks outside the backlog** (#44), from grepping the docs
  for "not fixed", "still", "later", "open questions" and the code for
  TODO/FIXME (none): labels mid-drawing (#64), the library's expected
  test warnings (#65), the meeting and the paper (#66); DEVELOPERS.md's
  rewrite was already #52, and the 10° cut decision went to #40 as a
  comment. Items found already done (the high-latitude "seen but not
  fixed" list, the gallery invitation, where the search and reverse
  geocoding run) were marked done where they are written.

## Large uploads refused (issue #39, 2026-12-19)

- **Symptom:** a custom compass "blocked" the site's sundial. The owner's
  compass (`compass_N.png`, 3840 × 3876 px, black on a transparent
  background with black under the clear pixels, so it looks completely dark
  in a dark-themed viewer) came back as a
  422, "image is wider or taller than 2000 px.", shown under the button.
  It was the website only: the CLI's `--compass` has no size limit and
  drew it fine. The site's own default then, `fig/rosa.png`, had the same
  size (so does `compass_S.png`, its successor), so downloading the
  default compass, editing it and uploading it back always failed.
- **Not the darkness:** fully black, transparent, greyscale (`L`, `LA`,
  `1`, `I;16`), palette, CMYK JPEG and 1 × 1 uploads all went through
  before the fix. There is no blank-image check or auto-crop anywhere.
- **Fix (e163483):** `sanitize_image` refuses only above
  `MAX_IMAGE_PIXELS` (4096 × 4096, read from the header before decoding,
  the decompression-bomb guard the side limit stood for) and shrinks
  anything larger than `MAX_IMAGE_SIDE` (2000 px) with `thumbnail`,
  keeping the aspect ratio. JPEGs decode at reduced scale through
  `draft`; a 16 MP upload costs 0.2–0.6 s and ~130 MB transient memory,
  well inside the 2 GiB instance (peak 1159 MiB).
- **Trap:** the 422's `detail` is English, shown inside the localized
  "failed" message. The page checks only type and the 2 MB size before
  sending, not pixels; if another server-side image limit is ever added,
  give it a localized client-side check too.

## PDF pages of different sizes (issue #37, 2026-12-19)

- **Cause:** every save used `bbox_inches="tight"`, so a page is the
  drawing's extent, labels, scale bars and overlays included. On the site
  each half-year was its own page size: Brasília 537.8 × 303.2 and
  542.7 × 299.8 pt, London 519.6 × 404.3 and 519.6 × 408.1 pt,
  60° S 461.5 × 402.5 and 460.6 × 398.9 pt (2026, period 0).
- **Fix:** `matplotlib_backend.save(fig, fname, paper=...)`
  ([ADR-0010](adr/0010-paper-sizes-for-printed-pages.md)). With a paper,
  `fit_to_paper` measures the tight box, scales the figure size and every
  point size (text, line widths, markers, dashes through
  `lines.scale_dashes`, scatter areas by the square) by
  `min((W − 2m)/w, (H − 2m)/h)`, and saves with `bbox_inches` set to the
  sheet centred on the drawing. Then it scales everything back, so the
  site saves one figure as a tight PNG, a tight SVG and a sheet PDF.
  A4 factor: about 1.46 for Brasília (width-bound), 1.33 for London
  (height-bound).
- **The site** sends `paper` (`a4`, `a3`, `letter`; default `a4`) from a
  "PDF paper" dropdown in the details form's shared fieldset. Its PNG
  previews and SVGs are unchanged. The CLI has `--paper` (default: tight,
  as before). Paper isn't saved in `project.json`.
- **Traps:** the area outside the figure (a sheet wider than the scaled
  figure) is white in PNG and blank in PDF, tested on the PNG corners.
  matplotlib truncates PNG pixel sizes (A4 at 50 dpi: 584, not 585 px).
  The site keeps `dpi="figure"` for its PDF and SVG, which sets the
  resolution of the embedded logo and compass; `save` passes it through.
- **Checked visually** by saving the PDF path as PNG (no PDF rasterizer
  in the dev container): `agent-out/issue37-*.png`.
- Commits 0439e9a (library), c9dddc7 (CLI), 5e5488b (site PDF),
  96a2bc6 (dropdown).

## Docstrings enforced by ruff (issue #67, 2026-12-19)

- **Convention: Google** (`[tool.ruff.lint.pydocstyle] convention =
  "google"`, `D` in the root `select`). It was already the dominant
  style (`Args:`/`Returns:` in `location.py`, noun-phrase summaries
  elsewhere), and it turns off D401, so summaries like "The local date
  of…" stay. `tests/**`, `web/**`, `notebooks/**` and `scripts/**` are
  exempt through `per-file-ignores`. `web/pyproject.toml` has no ruff
  section, so ruff run from `web/` also reads the root config, and the
  `web/**` pattern still applies there. (`notebooks/` and its exemption
  were deleted later by #57.)
- **Scope:** ruff D asks only for public names and magic methods
  (`__post_init__` included). Non-trivial private helpers got at least
  one line anyway. 41 docstrings added, about 54 rewritten (one-line
  summary plus body, Args/Returns/Raises where not obvious, units,
  pointers to the ADRs).
- **Stale text fixed on the way:** `Polyline`'s hourline metadata is
  `minute_offset`, not `minute`; `Label.selector` is no longer written as
  an SVG id (that backend is gone); `HourlineMetadata.hour` is standard
  time; `project()` gives a finite wrong-side point for `alt < 0`, not
  NaN; date labels are `21/12`/`Dec 21`, not `MM/DD`;
  `docs/LESSONS_LABELS.md` lives on as § Label placement lessons; titles
  are saved in `project.json`, not resolved at render time.
- **Found, not fixed:** an unknown `--timezone` crashes with a traceback
  (#68, fixed below).
- Commits 745ed69 (core), 199d7cc (projections, defaults), d58ce6a
  (renderer, CLI, geocoder).

## Unknown time zone (issue #68, 2026-12-19)

- `--timezone` is checked by argparse (`type=parse_timezone`), so a bad
  zone is a usage error (exit 2, `argument --timezone: unknown IANA time
  zone: 'Foo/Bar'`) before any geocoding or computation.
- **Trap:** `ZoneInfoNotFoundError` is a `KeyError`, not a `ValueError`,
  and a malformed key (`../x`, `""`) raises `ValueError` instead; catch
  both. `--timezone ""` used to fall through `args.timezone or …` to
  timezonefinder silently; it is now refused too.

## Grid flag names (issue #48, 2026-12-19)

- Decision and old→new table in
  [ADR-0011](adr/0011-cli-grid-flags-name-what-they-space.md):
  `--dayline-spacing`, `--dayline-points`, `--hourline-spacing`,
  `--hourline-sampling`; the old flags are hidden aliases that warn.
- **Day lines and hour lines are sampled differently:** a day line gets a
  fixed *number* of points between that day's sunrise and sunset
  (`line_points`), an hour line one point every N *days*
  (`hourline_day_step_days`). Hence `points` vs `sampling`.
- **Trap (argparse):** an alias sharing the new flag's `dest` must have
  `default=argparse.SUPPRESS`, or its default could overwrite the real one.
  The `type=` runs before the action, so an out-of-range value given to an
  alias errors without the deprecation warning.
- The bounds are checked by argparse (`_int_in` over the `*_RANGE`
  constants), so `--hourline-spacing 0` says `argument
  --hourline-spacing: must be an integer from 1 to 240`, not
  `time_step_minutes must be…`. `GridConfig` still checks them for library
  users.
- `ci.yml` (wheel smoke test) still uses `--line-points 50 --time-step 60`;
  agents may not edit workflows, so the owner should switch it.
- Commit ae25af4.

## Help for every CLI option (issue #41, 2026-12-19)

- Every argument, the positional `location` included, has a help string
  with its unit and default. Defaults are read from the code
  (`GridConfig`, `RenderHints`, `DEFAULT_OVERLAYS`,
  `DEFAULT_LABEL_FONTSIZE`), never retyped, so `--help` can't drift.
- `test_every_option_has_help` walks `build_parser()._actions` and fails
  on any non-suppressed action without help; a new flag needs one.

## CLI options grouped by topic (issue #46, 2026-12-19)

- `--help` shows seven `add_argument_group`s, in this order: Location and
  time (with the positional `location`), Output (`--paper` sits here: it
  is an output choice, not saved, [ADR-0010](adr/0010-paper-sizes-for-printed-pages.md)),
  Project folders, Texts, Design, Images, Geometry and grid
  (`--plumb-length` and the four grid flags, plus their hidden aliases).
  Arguments are added in group order, so the usage line follows it too.
  An epilog gives three examples.
- **Trap:** `RawDescriptionHelpFormatter` would keep the examples' line
  breaks but also stop wrapping the group descriptions. `_HelpFormatter`
  keeps as written only text that contains a newline (the description and
  the epilog) and wraps the rest.
- `test_options_are_grouped_by_topic` pins the groups, their order and
  their members; a new flag must join one.
- **Found, not changed:** with `--project`, the Geometry and grid flags
  are ignored without a word (the saved spec wins); the group's
  description says so.

## Hour-line spacing (issue #47, 2026-12-19)

- **Decision** in [ADR-0012](adr/0012-hourline-spacing-divides-the-hour.md):
  `time_step_minutes` / `--hourline-spacing` is one of 1, 2, 3, 4, 5, 6,
  10, 12, 15, 20, 30, 60, 120, 180, 240 (`TIME_STEP_MINUTES_CHOICES`,
  replacing `TIME_STEP_MINUTES_RANGE`). Commit 7b00034.
- **What already worked.** The grid, the labels, the DST rule (Step 4)
  and the broken lines (#28) assume no step: Brasília 2026 p0 at 15, 20,
  30 and 60 min shows the very same visible hour labels (7h–17h, 13 of
  them). The #13 rows sit at k·step after standard-time midnight, so any
  step dividing 60 puts a row on each hour.
- **What didn't.** A step that doesn't divide 60 (and isn't whole hours)
  labels the row nearest the hour, off it: 45 min gave `10h` on 09:45 and
  `8h` on 08:15, 90 min `10h` on 10:30, 7 min `8h` on 08:03. The #13
  half-open window only prevents twins, not this.
- **No visual difference between whole-hour and sub-hour lines.** Looked
  at for 15 min: the centre is denser than at 20, but no more confusing:
  at the default 20 the unlabelled 11h and 13h lines are already told
  apart only by counting. If the owner wants it, it'd be a `minute_offset
  == 0` style in the Plot (ADR-0002), not in the renderer.
- **Kept the multiples of 60** (120 is most tests' fast grid) and the
  small divisors (1–6): they draw correct labels, and refusing them could
  refuse someone's saved project.
- **The CLI message lists the values** (`_int_of` in `cli.py`), not
  argparse `choices`, so `--help` keeps `MINUTES` instead of a 15-item set.
- `test_labelled_hour_lines_sit_on_the_hour_for_each_spacing` pins the
  guarantee for 15, 30, 60 and 180.
- The website keeps its fixed 20-min grid (ADR-0007); offering 15/20/30/60
  there is #50.

## North up (issue #51, 2026-12-19)

- **Decision** in [ADR-0013](adr/0013-north-up-is-south-up-turned-180.md):
  `SundialSpec.orientation` = `"south_up"` (default) | `"north_up"`;
  north up is `(x, y) → (−x, −y)` in `project(..., north_up=True)`;
  `--orientation {south-up,north-up}` in "Geometry and grid". Commits
  3f064ec (spec, projection), 98aadc9 (compass), 9ce9dd2 (CLI).
- **Old projects stay valid.** `spec_hash` drops `orientation` when it is
  the default, so a south-up spec hashes as in 0.5.2
  (`SAMPLE_SPEC_HASH_0_5_2` pins it in `tests/core/test_spec.py`), and a
  `project.json` without the field loads as south up. The field is always
  written, so `"orientation": "north_up"` + `--regenerate` works by hand.
- **Labels needed no change.** Placement already reads sides from the
  geometry (ADR-0006), and every check in it (text boxes, anchor
  tolerances, the plumb mark, Liang–Barsky) is symmetric under a point
  reflection, so the north-up labels are the south-up ones turned, label
  for label, same `hidden` flags (`test_north_up_labels_turn_with_the_drawing`,
  Planaltina and London). **Exception:** a line of one sample (an hour line
  barely above the cut on a coarse grid) has `ys[0] == ys[-1]`, so its
  start label goes below and its end label above in both orientations; the
  pair is the same, the selectors swap. Both are hidden in practice.
- **Compass.** The owner's untracked drafts `fig/compass_N.png` and
  `fig/compass_S.png` (3840 px, ~230 kB, like `rosa.png`) are the same rose
  with a black letter; `rosa.png` has a navy S. `compass_N.png` was copied
  unchanged to `fig/compass_north_up.png` (the bundled N-up rose);
  `rosa.png` stays the S-up default. `compass_S.png` looks like its
  intended black-S replacement, which would make the pair match; left to
  the owner. **Settled the same day** (owner: "the standard for the images
  is the one totally black"): `compass_north_up.png` was renamed
  `compass_N.png`, the owner's `compass_S.png` became the S-up default and
  `rosa.png` was deleted. Saved projects still name the old files, so
  `RETIRED_IMAGES` maps them to the new ones in `resolve_image_path`, and
  `matching_compass` counts them as bundled (`--regenerate` rewrites the
  path). The website serves `DEFAULT_OVERLAYS["compass"]`, so it followed
  without a change. uv_build ships every file under `accuratum/`, so a wheel
  built from a working tree also ships untracked images there.
- **Regenerate swaps a bundled compass** (`matching_compass`): editing the
  orientation by hand would otherwise leave an S-up rose over a north-up
  drawing. Any other compass image is the user's and stays.
- **Checked visually:** Brasília and London, 2026 p0, both ways. North up
  puts the morning hours on the left (west, where the morning shadow
  falls), the dial north of the plumb at London, and the N of the compass
  up; header, scale bars and plumb mark unchanged.
- **Not done:** the website (ADR-0007) keeps south up until #50; the
  default folder name doesn't carry the orientation.

## Wizard (issue #49, 2026-12-19)

- **Decision** in [ADR-0014](adr/0014-bare-run-on-a-terminal-starts-the-wizard.md):
  `accuratum --wizard` / `-i`, or a bare `accuratum` when stdin and stdout
  are TTYs, runs `accuratum/wizard.py`; it builds one argv per half-year
  and runs it through `cli.main`. Commits 85ea149 (`find_place`), c4bb7f3
  (wizard), 54f94c4 (entry points), b2e3b45.
- **Questions:** place or lat,lon (±75° checked at once); the half-year in
  progress (shown with its months), Dec→Jun, Jun→Dec or both, then the
  year; south/north up; hour lines 15/20/30/60 (a short list of
  ADR-0012's choices); png/pdf/svg, and for pdf the paper (A4 by default,
  `none` crops like the CLI); title; an "advanced" y/N for label language
  and day-line spacing. Then the command, and "Draw it now? [Y/n]".
- **Confirming a place** needs the name Nominatim found, so
  `location.find_place` returns `(lat, lon, address)`;
  `location_to_latitude_longitude` wraps it. Its printed error messages
  ("check backtrace") are swallowed with `redirect_stdout` in the wizard,
  which says its own. A failed, empty or rejected search goes back to
  "place or coordinates?", so a user without network can switch.
- **The argv passes the typed place name, not the coordinates**, so the
  folder name and the default title are the same as for
  `accuratum "belem, brazil"`; the run geocodes it again (see ADR-0014).
- **Output path.** PNG keeps the CLI's default (`<folder>/accuratum.png`);
  PDF/SVG get `-o <folder>/accuratum.<ext>`, the folder from
  `cli.project_dir_name` (extracted from `_default_project_dir`). The CLI
  creates the folder before rendering, so the path is valid. An existing
  `project.json` there is asked about: yes adds `--force`, no cancels.
- **Tests** (`tests/test_wizard.py`) script sessions with a `Session`
  object (`ask`/`say`/`run`), mock Nominatim and patch `cli._now` to
  2026-12-19 (in progress: Jun→Dec 2026). Each built argv is checked with
  the real `_parse_args`; one end-to-end run appends a coarse grid to the
  argv. A test patches `cli._interactive` for the TTY rule.
- `--wizard` sits in the "Location and time" group (the #46 test wants
  every option grouped), long name first like `--output, -o`.
- **Not done:** questions in Portuguese; arrow-key menus (would need a
  dependency, ADR-0014); colours, logo, subtitle and timezone stay flags.

## Horizon cut from 10° to 30° (issue #40, 2026-12-19)

- **Decision** in [ADR-0015](adr/0015-horizon-cut-from-10-to-30-degrees.md),
  superseding ADR-0005's fixed cut: `GridConfig.horizon_degrees`, 10°
  (default) to 30°; `--min-sun-altitude DEGREES` in "Geometry and grid";
  the wizard's advanced step asks for it. Commits 4a8e7cc, ca7c11e, f1ede56.
- **The parameter already existed.** `horizon_degrees` fed
  `get_sunrises_and_sunsets` in both grids since the core rewrite, with a
  0–45° range and no flag; only the range, the flag and the empty case were
  missing. Nothing else read the 10°: the plumb-exclusion radius is in
  plumb lengths (§ issue #13), not a fraction of the drawing, and label
  placement works on whatever geometry it gets.
- **Hash unchanged.** `spec_to_dict` always wrote `grid.horizon_degrees`,
  so every saved spec hashes with `10.0` in it; omitting the default (as
  #51 did for `orientation`) would have changed every hash. Keeping the
  field as it was is the compatible choice.
- **Why 30°:** at ±75° the solstice noon sun is 38.4° high; with a 30° cut
  days with declination > 15° (about 1 May – 12 Aug in the north) remain,
  and every solstice-to-solstice frame contains its summer solstice, so a
  CLI or site spec can't come out empty
  (`test_the_highest_cut_still_draws_both_half_years_at_the_latitude_limit`).
- **Empty-plot crash (fixed).** A frame where the sun never clears the cut
  (a hand-made polar-night frame; unreachable from the CLI) crashed in
  `hourline_grid` with numpy's "zero-size array to reduction operation
  minimum". The grid now has no rows, and `build_plot` raises a
  `ValueError` naming the cut, which `--regenerate` turns into an
  `error:` line.
- **The longest shadow** is `plumb / tan(cut)` to within 0.1 %: the
  sunrise/sunset search and astropy's altitude of the drawn samples differ
  by a few arcseconds (5.6719 vs 5.6713 plumbs at 10°), so the test allows
  1e-3.
- **Checked visually** (Brasília 2026 p0, London 2026 p1, 10° and 20°):
  at 20° Brasília loses about an hour at each end of the day (hour labels
  8h–16h instead of 7h–17h) and the scale bar (one plumb) is twice as
  long relative to the drawing; London's dial ends in
  mid-November (noon sun under 20° from ~18 Nov to ~24 Jan), and its last
  drawn day line carries no label, as at ±62° with 10° (labels go to month
  starts and the frame's ends, and the frame's end is gone).
- **Not done:** the website keeps 10° (no form field) until its redesign.

## DEVELOPERS.md rewrite (issue #52, 2026-12-19)

- **Rewritten for a developer new to the project**, not copied from the
  old README: set up/test/lint, the CLI by `--help` group with a
  flag → `GridConfig` table, a runnable API example, the website loop,
  releases, and how work is organised. It links to CLAUDE.md, the ADRs
  and UX.md instead of repeating them.
- **The API example was run** (Brasília, period 1, `horizon_degrees=15`,
  English labels; PNG and an A4 PDF). **Trap:** `matplotlib_backend.render`
  opens overlay files as given, so the `accuratum:fig/...` paths of
  `default_render_hints()` or a loaded project must go through
  `resolve_image_path` first, or matplotlib fails with "Please open the
  URL for reading". The CLI (`_resolved`), the site and the gallery all
  do this; the old README example dodged it with a bare `RenderHints()`.
- **No outside pull requests:** the READMEs say so, so the "How work is
  organised" section describes the issue and commit workflow without
  inviting PRs.
- **Example projects regenerated** (4dfd66f) with `--regenerate`, so their
  `project.json` names `compass_S.png` instead of the retired `rosa.png`
  and records `orientation`. The geometry was byte-identical; the PNGs
  differ only in the compass's letter.

## Landing phrase and Draw buttons (issue #62, 2026-12-19)

- **The owner's landing phrase** replaces the placeholder in
  `home.tagline`: "Desenhe o seu Relógio de Sol!" / "Draw your sundial!";
  es "¡Dibuja tu reloj de sol!" and fr "Dessinez votre cadran solaire !"
  were written to match. The French space before "!" is a plain space,
  like the rest of `fr.json`.
- **Both buttons that start a sundial say "Draw"** (Desenhar / Draw /
  Dibujar / Dessiner): the landing button (`home.generate`) and the
  Details submit (`details.generate`). The keys keep their names, so the
  HTML and JS are unchanged. `<title>` stays "Accuratum" (the page has
  no meta description).
- `test_the_landing_phrase_and_both_buttons_say_draw` pins the three
  strings in every locale.

## Site address under the drawing (issue #38, 2026-12-19)

- **The owner chose the address alone**, no logo or mark: the issue first
  asked for the site's mark at the bottom-left, then a comment settled on
  the web address. It is printed as `accuratum.web.app`, without
  `https://`: shorter and easier to read and type from paper, browsers add
  the scheme, and `.app` is an HSTS-preloaded domain, so it opens over
  https anyway.
- **A generic library hint, not a site special case:**
  `RenderHints.footer: str | None = None`. The default keeps CLI output and
  saved projects unchanged; it round-trips in `project.json`'s `render`
  section like any hint, and an old project loads with `None`
  (`hints_from_dict` fills missing keys). No ADR: it adds an optional key,
  not a contract.
- **Placement:** one scale-bar gap (`SCALE_BAR_PAD * data_extent`) under
  the horizontal scale bar, left-aligned with the vertical bar's line,
  `va="top"`, 6 pt grey `#808080`, `gid="footer"`. It is placed in
  data units like the bars, not with a point offset: `fit_to_paper`
  scales fonts and markers but not offsets, so a point offset would slide
  into the bar's end caps on a large sheet. The gap clears the caps
  (3 pt). `_draw_scale_bars` now returns the bars' outer corner for it.
  Drawn unclipped outside the frozen limits, so the tight crop and
  `fit_to_paper`'s margins take it in (tested on A4 for a tall drawing).
  `parse_math=False`: a `$` is shown as typed.
- **CLI:** `--footer TEXT` in the Texts group (cheap: one field in
  `_render_hints`). Saved in a new project like the design flags; with
  `--project` it applies to that run, `''` removes a saved one.
- **Site:** `sundial.SITE_ADDRESS` goes into every page's hints in
  `_hints`, so the PNG previews, both PDF pages and the SVGs carry it.
  It is not a `SundialRequest` field: visitors can't change it (tested).
- **Gallery images were not redrawn**: the site redesign (#50) will
  regenerate them.
- Commits: 4aca071 (hint + renderer), 8d1dd74 (CLI), 2356dc6 (site).
  Checked visually on the site's output for Brasília (both PDF pages and
  a PNG preview) and Tromsø (69.65° N).

## Usage counters (issue #54, 2026-12-19)

Decision: [ADR-0016](adr/0016-usage-counted-from-log-lines-without-cookies.md).
Setup and reading: [web/docs/USAGE.md](../web/docs/USAGE.md).

- **The owner approved the shape** (via the orchestrator): a Cloud
  Monitoring dashboard opened with his Google login, pypistats.org for the
  wheel; no database, no public stats page.
- **Downloads were invisible to the server:** the PDF and SVG ZIP arrive
  in the same `POST /api/sundial` response and the page turns them into
  `blob:` links (`setDownload` in `app.js`). Hence the beacon
  `POST /api/download` from `navigator.sendBeacon` on each link's click.
  `connect-src 'self'` already covers beacons; a string body goes as
  `text/plain`, a CORS-safelisted type, and carries a `Content-Length`,
  so `limit_request_size`'s 411 doesn't bite.
- **uvicorn's access log printed visitor IPs.** With `--proxy-headers
  --forwarded-allow-ips='*'` it logged the `X-Forwarded-For` address for
  every request, into the same Cloud Logging stream as the events. Now
  `--no-access-log` (a620cd3); Cloud Run's request log already had every
  request. Takes effect on the next site deploy.
- **Refusals log only a reason**, never `str(exc)`: the 422 messages
  echo the offending value (`got {value!r}`), which can be visitor text.
- **Field choice:** `lang` and `paper` say which options matter;
  `hemisphere` + 15° `lat_band` say roughly where (Brazil spans two
  bands); no longitude, which with latitude would narrow to a region.
  Everything else (period, colours, custom images) was left out until a
  question needs it.
- **One metric, label per field** (`accuratum_usage`, `DELTA`/`INT64`)
  rather than one metric per event: one `gcloud` command, and a field an
  event lacks extracts as an empty label. The filter pins
  `resource.labels.service_name="accuratum-web"` (deploy.yml's
  `SERVICE`); `test_ops.py` checks it.
- **Not checked against Google Cloud:** the agent had no access. The
  JSON follows the documented `LogMetric` and `Dashboard`
  (`mosaicLayout`, `xyChart`, `scorecard`, `timeSeriesFilter`) schemas.
  If a 30-day card shows no data, widen the time range or edit the card in
  the console and copy the JSON back.
- **Not done:** a sentence about anonymous counting on the About page.
  Its Portuguese text is the owner's word for word
  (`test_the_portuguese_text_is_the_owners_word_for_word`), so it waits
  for the owner's own wording.
- Commits: 61d163f (`usage.py`), 0308990 (route, beacon, JS), a620cd3
  (no access log), b6e1e4f (metric, dashboard, USAGE.md).

## Website redesign (issue #50, 2026-12-19)

The owner's redesign of the details form (part 1) and the #37 review
notes on the download step (part 2). The flow is in
[web/docs/UX.md § 3. Details](../web/docs/UX.md#3-details) and
[§ 4. Result](../web/docs/UX.md#4-result); the API changes are
amendments of [ADR-0007](adr/0007-website-workspace-and-trust-boundary.md),
[ADR-0010](adr/0010-paper-sizes-for-printed-pages.md) and
[ADR-0016](adr/0016-usage-counted-from-log-lines-without-cookies.md).

### Part 1: Design, Images and Texts

- **Names, not values, cross the trust boundary.** The server got
  `design`, `subtitle_kind`, `orientation`, `logo_choice` and
  `compass_choice`, each checked against a tuple (`_check_choice` in
  `sundial.py`); free colors and the four free texts are gone, leaving
  only the title (≤ 80 characters, `$` escaped). A `custom` choice
  without its upload, or an upload without `custom`, is a 422.
- **Designs live in the site** (`DESIGNS` in `sundial.py`), not the
  library: only the site offers them. Classic `#d55e00`/`#0072b2`, Earth
  `#a6611a`/`#018571` (ColorBrewer BrBG ends), Black and grey
  `#666666`/`#000000`, Black only `#000000`/`#000000`; all with dashed
  date lines and labels in their line's color. Only these four knobs
  vary; `line_width` stays the library's 0.5 pt. No dark-background
  design: `RenderHints` has no background color.
- **Subtitle kinds live in the library** (`subtitle_text`,
  `SUBTITLE_KINDS`, `MONTH_NAMES`, `DATE_FORMATS` in
  `defaults/titles.py`), so the CLI can offer them later. "Location" is
  the coordinates only: the spec may have no name and the title usually
  is the name. "Solstices" is the site's old default subtitle (#19), so
  it stays the default; the owner's "approximate dates" was read as these
  local solstice dates.
- **The page writes no subtitle or date.** `GET /api/half-years` takes
  `lang` and returns each kind's text; the page reloads it on a language
  change (keeping the chosen half-year), and the Texts panel shows the
  exact subtitles. This removed `formatDate`, `subtitleFor` and
  `details.dateFormat` from the page.
- **No logo / no compass** is just a missing overlay: the renderer draws
  the overlays it gets, and `_fit_between_overlays` then has more room
  for the title.
- **The standard compass follows the orientation** through
  `default_render_hints(orientation)`; the thumbnail swaps between
  `api/image/compass` and the new `api/image/compass_north_up`.
- **Settings panels** are one native `<dialog>` opened with
  `showModal()` (inert background, Esc, focus back to the badge), filled
  from the form and the markup's `data-*` values. `test_static.py` ties
  those values (design colors, line width, image size 12 %, font sizes
  14/10 pt) to `DESIGNS` and the library defaults, so they can't drift.
  Line samples are SVG `stroke` attributes, which the CSP allows (no
  `style=`).
- **Trap:** `form.title` is the form's input named `title` only thanks to
  `[LegacyOverrideBuiltIns]`; `app.js` uses `form.elements.title` to be
  plain about it.
- **Old pages still work:** a cached page sends `dayline_color`,
  `title0`… and uploads without a choice; `_request_from_form` maps that
  to the classic design, `title0`, the default subtitle kind and `custom`
  for an uploaded image.
- **Not checked in a browser:** Playwright's Chromium can't start in the
  dev container (no `libatk-1.0.so.0`). `app.js` was only parsed (QuickJS)
  and the page's structure tested; the owner checks it on a local server.
  Site PNGs of the designs and north up were rendered and looked at.
- Commits: a7f4348 (library subtitle kinds), ae7f639 (server), e12aafa
  (page), and this docs commit.

### Part 2: paper at the download step, A2, the gallery

- **Every paper's PDF comes with the drawing.** The owner wants the
  paper chosen on the download page. The server keeps no state between
  requests (Cloud Run, scale to zero), so a later "PDF on A3" request
  would compute both half-years again. Instead each worker saves its
  drawn figure once per sheet (`make_page` → `PageFiles.pdfs`), and the
  response carries `pdfs: {a4, a3, a2, letter}`. Changing the paper only
  swaps the `blob:` link (`showPdf` in `app.js`): no wait, no extra
  rate-limit hit, no error path. **Cost, measured** on the dev container
  (Brasília, default grid): two warm workers 2.15 → 3.07 s per request
  (Cloud Run is ~2× slower), serial 3.9 → 5.7 s; the JSON grows from
  ~900 to ~1330 KiB (two-page PDFs: A4 89, A3 105, A2 126, Letter
  87 KiB). Each PDF save is ~0.25 s: `fit_to_paper` measures the tight
  box twice and saves once. If the first response must get faster, the
  alternative is a light `POST /api/pdf` that recomputes the two
  half-years for one paper (~1.3 s on dev) when the paper changes.
- **Rejected: rescaling one PDF with pypdf** for the other sheets. The
  logo and compass are embedded at the figure's resolution, so on A2
  (factor ~2.9 over the nominal figure) they would print at a third of
  the resolution `fit_to_paper` gives them; ADR-0010 had rejected it too.
- **The paper left `SundialRequest`:** it no longer crosses the trust
  boundary. A page cached from before still sends `paper` and reads one
  `pdf`; `app._legacy_paper` checks it against `PAPERS` (422 otherwise)
  and adds `pdf` to the response only then, so new pages don't download
  it twice.
- **A2** joins `sundial.PAPERS` (`a4`, `a3`, `a2`, `letter`, the owner's
  order); the library already had `a0`–`a4`. Pages stay landscape
  (ADR-0010); the dropdown's label says "(landscape)" and each option
  gives the sheet wider than tall (tested in every language). The PDF's
  file name ends in its paper (`…-2026-06-2027-06-a3.pdf`).
- **Usage events:** `sundial_generated` drops `paper` and gains `design`
  and `orientation`; the beacon's body is `svg` or `pdf:<paper>`, so
  `download` carries `paper` (a bare `pdf` from an older page still
  counts). The metric has 9 labels, one under Cloud Logging's 10 per
  log-based metric; a label can be added to an existing metric but not
  removed, which is fine since the owner hasn't created it yet. The
  dashboard's "Sundials by paper" became "PDF downloads by paper", and
  "Sundials by design" and "by orientation" were added.
- **Compass routes named by file:** `api/image/compass_S` and
  `compass_N`, built from `COMPASS_IMAGES`; part 1's `compass_north_up`
  was never deployed and went; `compass` stays as an alias for cached
  pages.
- **The gallery goes through the site's request path**
  (`gallery.request_for` → `page_jobs` → `page_plot`): the site's
  defaults plus the place's title, pt-BR and its logo by name. Before, it
  built its own spec, subtitle and hints, and missed the #38 footer. It
  takes an optional output folder. **The published images were not
  regenerated**: all 19 were drawn into `agent-out/i50/gallery/` for the
  owner to approve (the only visible change is the address under each
  drawing); then `cd web && uv run python -m accuratum_web.gallery` and
  commit `static/gallery/`.
- **Not checked in a browser** (Chromium can't start in the dev
  container, as in part 1): `app.js` was parsed with QuickJS and the
  page's structure tested.
- Commits: 7a8d748 (usage events), 9a27e04 (paper at the download, A2),
  b4b4e1e (compass routes), 835f2ba (gallery), and this docs commit.

### Part 3: one subtitle, without the year, or none

The owner's answers after part 2: "only one subtitle, not two", chosen
as the place or the period, and the dates without the year.

- **Kinds:** `location` | `months` | `solstices` (default) | `none`
  (`SUBTITLE_KINDS`). The form already had one `subtitle_kind` for both
  pages and no per-page text fields, so nothing had to be removed; each
  page's text is still derived from the one kind.
- **Solstices drop the year:** `21/12 → 21/06` (pt-BR, es, fr: day and
  month with two digits, as the owner wrote it), `Dec 21 → Jun 21` in
  English through `date_label`, like the dial's date labels. The US
  numeric `mm/dd/yyyy` went with the year, and so did `DATE_FORMATS`
  (now the private `_day_and_month`). The dial's own labels stay
  unpadded (`21/6`); only the subtitle pads.
- **`none` is `""`:** the renderer already skips an empty header text,
  so the title has the header to itself (it keeps its height; the header
  is not re-centred). `GET /api/half-years` sends `"none": ""`; the
  Text settings list no per-page subtitle for it.
- **Form:** `months` and `solstices` sit in an `<optgroup>` "Period"
  between "Location (latitude, longitude)" and "No subtitle"; each option
  shows an example. `i18n.js` gained `data-i18n-label` (an optgroup's
  `label`). No cached-page path: an old page only sends the old kinds.
- **CLI unchanged:** it uses `default_subtitle` (ISO
  `2025-12-21 / 2026-06-21`), a separate function; the example projects
  were not regenerated.
- **Gallery not regenerated:** its code path now writes `21/06 → 21/12`,
  but `static/gallery/` still shows the year until the owner approves a
  new run (the `agent-out/i50/gallery/` render predates this part).
- Site PNGs looked at: `agent-out/i50b/` (solstices pt-BR and en, none).
- Commits: 1664c9a (no year), e6c6eb9 (`none`, the period group), and
  this docs commit.

## Expected astropy warnings (issue #65, 2026-12-19)

Commits 27081be (library), 4fd1efa (anyio). The decision is
[ADR-0019](adr/0019-library-silences-only-the-expected-astropy-warnings.md),
recorded afterwards in the docs audit of 2026-12-19.

- **Users saw them too, not only the tests.** `accuratum --year 2030`
  printed ERFA "dubious year" warnings (`taiutc`, `d2dtf`, `dtf2d`,
  `utctai`) on stderr, so a pytest-only filter would have hidden the
  symptom from the developer and left it to everyone else. The years the
  spec allows (1901–2100) also raise epv00's "date outside the range
  1900-2100 AD" (2100) and astropy's "Tried to get polar motions for
  times before/after IERS data is valid" (1901, and past the bundled
  IERS tables). None moves the shadow visibly.
- **Silenced where the library calls astropy.** `core/astronomy.py` is
  the only module that touches astropy time scales; its public functions
  (`utc_time`, `get_sun_altaz`, `get_sunrises_and_sunsets`,
  `solstice_instant`) run under `silence_expected_warnings()`, a
  `catch_warnings` block with one ignore filter per entry of
  `EXPECTED_WARNINGS` (category *and* message regex). Any other warning
  still shows; a test checks that a different ErfaWarning message and a
  `UserWarning` with the same words get through. The lru_cache trap of
  per-test marks doesn't arise: the filter is inside the cached function.
- **No module-level `warnings.filterwarnings`.** It would change the
  filters of any program that imports the library, for the whole process.
- **Thread safety.** `catch_warnings` swaps the process-wide filter list
  (Python 3.15 here has `sys.flags.context_aware_warnings == 0`), so
  concurrent threads could leak or drop one of these ignore filters. Both
  are harmless, and the website computes in worker processes anyway.
- **pyerfa is a declared dependency now**: the library imports
  `erfa.ErfaWarning` (astropy's `astropy.utils.exceptions.ErfaWarning`
  re-export is deprecated since astropy 6.1).
- **The last warning was anyio's**, a `PytestRemovedIn10Warning` for
  pytest's renamed `CallSpec2`; anyio 4.16.0 fixes it. Both suites now
  end with **0 warnings** (593 and 340 tests).
- **Warnings are not turned into errors** (`filterwarnings = ["error"]`):
  a font or deprecation warning from a dependency upgrade would then fail
  unrelated tests. With a clean summary, a new warning is easy to see.

## Portable project folders (issue #60, 2026-12-19)

Commit 9c832a9; the contract is
[ADR-0017](adr/0017-project-folders-hold-their-own-images.md).

- **Layout.** `<folder>/project.json`, `polylines.npz`, and `images/` only
  when a custom image is used: `images/logo.png`, `images/compass.jpg`
  (the overlay's `name` plus the source's suffix, as given: `.PNG` stays
  `.PNG`). `project.json` says `"image_path": "images/logo.png"`.
- **Where.** `save_project` copies (`_images_saved_in`), `load_project`
  joins and checks (`images_found_in`, public because `cli._regenerate`
  reads `project.json` itself and must resolve the same way). Both are in
  `core/project_io.py`. In memory, image paths are ordinary file paths,
  so a project loaded from A and saved to B takes its images along.
- **Python 3.12/3.13 path features weighed** (the floor is 3.12, so 3.13
  ones were out anyway): `Path.relative_to(walk_up=True)` (3.12) writes
  `../x.png`, which is what made folders fragile, so it is not used;
  `Path.from_uri`/`as_uri` (3.13) give absolute `file:` URIs, the
  opposite of portable; `Path.full_match` (3.13) is glob matching,
  unrelated. What does the work predates them: `Path.resolve()` (not
  `strict=True`, so a missing file gets our own message) plus
  `is_relative_to` (3.9) for the containment check, the same pair
  `resolve_image_path` uses for `accuratum:` paths, and `shutil.copyfile`.
  `importlib.resources.files` keeps resolving bundled images, unchanged.
- **Containment is checked on the resolved path**, so a symlink inside the
  folder that points outside is refused too, not only `..`.
- **Collisions.** A copy target that another overlay of the same project
  still uses (say the logo is `images/compass.png`) becomes
  `compass-2.png`. A stale `images/logo.jpg` left by an earlier `.png`
  logo was first kept; since the follow-up below it is deleted.
- **Old folders.** An absolute path still loads and renders; the next
  save, `--regenerate`, copies it in. `--regenerate` now checks the
  images before computing (`error: logo file not found: ...`), as
  generate already did.
- **Not changed.** The website never saves a folder (ADR-0007).
  `--project DIR --logo X` was for that run only and `version` stayed 2;
  both changed in the follow-up below.
- **Trap.** The test fixture `_project()` in `tests/core/test_project.py`
  used a non-existent `logo.png`; save now copies custom images, so it
  uses a bundled path.


## Release 0.6.0 (2026-12-19)

- **Library first, site later**, as 0.4.0: `v0.6.0` is tagged on its own
  (owner's decision); `site-v0.6.0` waits. Both `pyproject.toml` files say
  0.6.0 (ADR-0008: a bump edits both and the lock, edfd289), so the next
  site deploy needs no bump. Until then the live site is `site-v0.5.2`.
- **Why a minor bump:** new CLI options and renamed flags (the old names
  still work, with a warning), a new spec field (`orientation`), project
  folders that hold their own images, and a horizon cut that is no
  longer fixed.
- **CLI:** the wizard (`--wizard`, `-i`, or a bare run in a terminal,
  #49, ADR-0014); every option described in `--help` (#41) and grouped by
  topic with examples (#46); grid flags named after what they space
  (`--dayline-spacing`, `--dayline-points`, `--hourline-spacing`,
  `--hourline-sampling`; #48, ADR-0011); `--paper` (#37, ADR-0010);
  `--orientation south-up|north-up` with the all-black `compass_S.png` /
  `compass_N.png` roses (#51, ADR-0013); `--min-sun-altitude` from 10° to
  30° (#40, ADR-0015); `--footer` (#38); an unknown `--timezone` is a
  usage error (#68); hour-line spacings must divide the hour (#47,
  ADR-0012).
- **Library:** docstrings everywhere, enforced by ruff pydocstyle (#67);
  portable project folders that copy custom images into `images/` (#60,
  ADR-0017); the expected astropy warnings silenced where the library
  calls astropy (#65); a test guarding that `core/` never imports
  matplotlib (#56); the outdated notebooks deleted (#57); subtitle kinds
  (coordinates, months, solstices, none) without the year (#50).
- **Process:** decisions as ADRs (#42), the backlog and unfinished tasks
  moved to GitHub issues with a label scheme (#43–#45), DEVELOPERS.md
  rewritten for 0.6 (#52).
- **Committed but not deployed, for `site-v0.6.0`:** the redesign (#50:
  Design, Images and Texts fieldsets, designs, orientation, subtitle
  kinds, paper chosen at the download, A2), the paper picker and the
  two-page PDF printed on one sheet (#37), large uploads shrunk instead of
  refused (#39), the landing phrase and Draw buttons (#62), the site
  address under every drawing (#38), the cookie-free usage counters (#54).
  Before that tag: the owner approves the redrawn gallery and it is
  committed (the #9 trap). After the deploy: the one-time `gcloud` steps
  of `web/docs/USAGE.md`. (No `site-v0.6.0` was tagged: these go out as
  `site-v0.6.1`, see [§ Site release 0.6.1](#site-release-061-2026-12-19).)
- **Checks before the tag (local):** 612 library and 340 website tests,
  ruff clean. The wheel was built from a `git archive` of HEAD, because
  `uv_build` packs every file under `accuratum/`, tracked or not: a build
  in the working tree picked up the untracked `fig/unb_basic_black.jpg`.
  CI builds from a clean checkout, so the release is safe. The wheel holds
  `fig/compass_N.png`, `compass_S.png`, `logo.png`, `unb_basic.jpg`, no
  `rosa.png` (only a legacy alias in `defaults/overlays.py` maps old
  projects' `accuratum:fig/rosa.png` to `compass_S.png`). Installed on
  Python 3.12 in a fresh venv with an empty `HOME`: `--help`, a Brasília
  project, an A4 PDF from it (842×595 pt), north-up, and CI's own smoke
  command all ran; nothing was downloaded.
- **Trap: CI's smoke test still uses `--line-points` and `--time-step`.**
  They are deprecated aliases now, so it passes with two warnings. Only
  the owner edits `ci.yml`; switch it to `--dayline-points` and
  `--hourline-spacing` before the aliases are removed.


## Images saved with --project; format 3 (issue #60 follow-up, 2026-12-19)

Commits 91ff031 (saving) and f4530ca (format 3); the decisions are
amendments to [ADR-0017](adr/0017-project-folders-hold-their-own-images.md).

- **Where.** `cli._open` calls `_save_images` after `load_project` when
  `--logo`/`--compass` is given; `--regenerate` passes the same images
  to `_regenerate`. Both go through `_with_overlays`, which
  `_render_hints` now also uses, but without the rects: `--logo-rect`
  stays for that run. `_resolved` checks the file before anything is
  written, so a missing image leaves `project.json` untouched.
- **Round trip.** An image save is `load_project` then `save_project`, so
  everything `Project` holds survives (hand-moved labels, `hidden`, an
  edited title; tested). Keys a user added by hand that `Project` doesn't
  know are dropped, as on `--regenerate`.
- **Deleting the old copy** is generic in `save_project`
  (`_copies_used_by`): it reads the `project.json` it is about to
  replace, so `generate --force` over an old project cleans its copies
  too. Only resolved paths under `images/` count; a malformed old file
  counts as using nothing. Same-suffix replacements overwrite in place
  (the old copy isn't "taken", as only the new overlays count).
- **Atomic write.** `project.json` was written with `write_text`; now
  `project.json.tmp` plus `os.replace`, the temp file removed on failure.
  The npz is still written directly (it is recomputed if missing).
- **Bundled by name.** `--logo accuratum:fig/logo.png` used to become
  `<cwd>/accuratum:fig/logo.png` through `os.path.abspath`;
  `_portable_path` now keeps the prefix.
- **Version check.** It moved to `project_io.read_project_json`, which
  `_regenerate` now uses too: before, `--regenerate` read `project.json`
  itself, skipped the check, and would have rewritten a newer folder as
  an older format.
- **Example projects** (`example-projects/*`) stay format 2, with
  bundled images only; `test_the_example_projects_load` keeps format 2
  loading honest. Rewriting them would add nothing. (Since deleted, the
  same day: the folder by the owner, c5b591a, the test in 6628a0e.)


## Release 0.6.1 (2026-12-19)

- **The library alone, this once.** The root `pyproject.toml` and
  `uv.lock` say 0.6.1 (1740aec); `web/pyproject.toml` stays 0.6.0, by
  the owner's decision, because the site gets its own bump in a later
  step. That is a one-time departure from
  [ADR-0008](adr/0008-version-numbers-and-release-tags.md)'s "a bump
  edits both files". Until the site is bumped, `/api/health` on a local
  run reports site 0.6.0 with library 0.6.1. The live site is still
  `site-v0.5.2`.
- **New since `v0.6.0`:** `--logo`/`--compass` given with `--project`
  are saved in the folder (91ff031); project format 3, with custom images
  at paths relative to the folder, while format 2 folders still load and
  are saved back as 3 (f4530ca); `project.json` is written atomically;
  `--regenerate` checks the folder's format version (see
  [§ Images saved with --project](#images-saved-with---project-format-3-issue-60-follow-up-2026-12-19));
  `accuratum --version` prints `accuratum 0.6.1` (#74, cb10baa).
- **`--version`** is argparse's `version` action, next to `--help`
  outside the topic groups. It reads `importlib.metadata.version`, so
  `pyproject.toml` stays the only source of the number; the package has
  no `__version__`. A non-empty argv never starts the wizard (ADR-0014).
- **`example-projects/` left git** (c5b591a, owner). Its load test used
  `iterdir()` at collection time and stopped the whole suite; it now
  globs, so it skips while the folder is gone (c730c02). Since the
  folder is gone on purpose, the test was then deleted (6628a0e). Format 2
  loading is still tested by
  `test_a_format_2_project_loads_and_is_saved_back_as_format_3` and its
  CLI twin.
- **Checks before the tag (local):** 636 library tests (1 skipped, the
  example projects) and 340 website tests, ruff clean. The wheel was
  built from a `git archive` of HEAD (the untracked
  `fig/unb_basic_black.jpg` stays out; see § Release 0.6.0). It holds
  `fig/compass_N.png`, `compass_S.png`, `logo.png` and `unb_basic.jpg`.
  Installed on Python 3.12 in a fresh venv with an empty `HOME`:
  `accuratum --version` printed `accuratum 0.6.1` and exited 0, and a
  Brasília generation saved a project whose provenance says 0.6.1.

## Gallery in random styles (issue #75, 2026-12-19)

Commits 65fcc7b (greyscale overlays), d88acb3 (`hide_labels`), e418d9b
(the styles), 196e6f7 (the images). The decision is
[ADR-0018](adr/0018-gallery-in-random-styles-brasilia-fixed.md); the
owner's request came through the lead session.

- **Brasília** keeps the site's defaults in the "grey" design (hour lines
  `#000000`, day lines `#666666`, dashed) with UnB's black logo,
  `fig/unb_basic_black.jpg`: the owner's file, committed as is (54 kB,
  a 1383×354 greyscale JPEG). It is in the package now, so the wheel
  grows by 54 kB. The site's form doesn't offer it.
- **Trap: a greyscale image came out purple and yellow.** matplotlib reads
  a one-channel JPEG as a 2-D array, and `imshow` paints a 2-D array with
  its default colormap (viridis). The renderer now stacks such an image
  into RGB (65fcc7b). A CLI `--logo` had the same bug; the site's uploads
  were spared because `sanitize_image` re-encodes them as RGBA.
- **No labels:** `accuratum.core.plot.hide_labels(plot)` marks every date
  and hour label `hidden`, as a hand edit of `project.json` does (custom
  labels only on request). It is not a render hint, so `project.json`'s
  render section didn't change.
- **Horizon cut capped by latitude** (`ALTITUDE_CAPS`): at most 20° from
  45° and 15° from 55° (Paris; Juneau, Moscow, Stockholm, Ferraz). The
  library's "nothing to draw" error can't happen in a half-year within
  ±75°, whose highest noon sun is at least 38.4°, so nothing is resampled.
  The cap is for looks: a 30° cut at 59° N keeps about two of six months.
- **First trial, rejected (seed 415788):** one palette drawn per place gave
  four all-black dials of 18 (Caracas, Cairo, New Delhi, Beijing), and
  Juneau's navy solid day lines blended into its hour lines. Since then
  the palettes are dealt from a shuffled deck, and the one-hue palettes
  (`ONE_HUE`: grey, black, navy, sepia) never get solid day lines.
- **Committed run: `--seed 34438`**, June → December 2026, the half-year
  in progress on 2026-12-19, two days before the solstice. Two of 18
  without labels (Caracas, Beijing), six north up (Santiago, Stockholm,
  Johannesburg, Tokyo, Sydney, Ferraz). 19 PNGs, 3.5 MB (was 4.1 MB),
  26 s for all 19 on the dev container (3.5 min before #34). Each run prints the
  seed, and `index.json` keeps each image's `style`.
- **Looked at:** all 19 on a contact sheet (`agent-out/gallery-sheet.png`),
  and at full size Brasília, Juneau, Cairo, Caracas, New York, Stockholm
  and Ferraz. Dotted day lines (0.5 pt) are faint at 120 dpi but visible;
  kept, since they are a library style.
- **After 2026-12-21** the half-year in progress is December → June 2027;
  `--seed 34438` redraws it in the same styles.

## Site release 0.6.1 (2026-12-19)

- **The site catches up with the library:** `web/pyproject.toml` and
  `uv.lock` say 0.6.1 (e5e9eee), for the tag `site-v0.6.1`. This ends
  the one-time split of [§ Release 0.6.1](#release-061-2026-12-19); both
  files carry one number again, as
  [ADR-0008](adr/0008-version-numbers-and-release-tags.md) asks. No
  `site-v0.6.0` was ever tagged.
- **New on the site since the live `site-v0.5.2`**
  (`git log site-v0.5.2..HEAD -- web/`), besides library 0.6.1:
  - the landing phrase and the Draw buttons (#62, 30a0c25);
  - the site address under every drawing (#38, 2356dc6);
  - cookie-free usage counters as JSON log lines, with a log-based
    metric and a dashboard (#54, 61d163f, 0308990, a620cd3, b6e1e4f;
    [ADR-0016](adr/0016-usage-counted-from-log-lines-without-cookies.md));
  - the redesign: Design, Images and Texts fieldsets, designs,
    orientation, subtitle kinds (coordinates, months, solstices, none,
    without the year), the paper chosen at the download step, A2 added
    (#50, ae7f639 to a77eb3d);
  - large uploads shrunk instead of refused (#39, e163483);
  - both PDF pages on the same landscape sheet, A4, A3, A2 or Letter,
    instead of each cropped to its own drawing (#37, 5e5488b, 96a2bc6;
    [ADR-0010](adr/0010-paper-sizes-for-printed-pages.md));
  - the gallery in random styles, Brasília fixed in black and grey
    (#75, e418d9b, 196e6f7;
    [ADR-0018](adr/0018-gallery-in-random-styles-brasilia-fixed.md)).
- **After the deploy, the owner** runs the one-time `gcloud` steps of
  [web/docs/USAGE.md](../web/docs/USAGE.md) (enable Monitoring, create
  the `accuratum_usage` metric and the dashboard). Until then the events
  are logged but not counted.
- **Checks before the tag (local):** 640 library tests, none skipped
  once the example-projects check was deleted (6628a0e), and 376 website
  tests, ruff clean.

**The first `site-v0.6.1` deploy failed at its smoke test** (2026-12-19):
`scripts/smoke.sh` still sent the pre-#50 form fields and read a single
`body["pdf"]`, while `/api/sundial` now answers with `pdfs` (one per
paper). Nothing went live. Fixed in 8132980; with the owner's OK the
tag was moved to the fixed commit (it had never deployed). **Trap:** the
web tests don't run `scripts/smoke.sh`, so a change to the API's request
or response must update it by hand; run it against a local
`uvicorn` before tagging.

## GitHub icon in the footer (issue #72, 2026-12-29)

- **Moved from the top bar to the footer**, as the owner asked (aa3b998).
  On review the footer became three lines: the versions, the copyright, and
  "Open Source at" ending in the icon, now as big as the text. All are
  translated. [web/docs/UX.md](../web/docs/UX.md) is updated.
- The icon is drawn at 12 px, so padding with an equal negative margin
  keeps its tap target at 24 px (WCAG 2.2).
- Not deployed: it goes out with the next site release.
