# ADR-0015: The horizon cut is a spec parameter from 10° to 30°, 10° by default

- **Status:** Accepted (2026-12-19)
- **Issue:** #40. Supersedes [ADR-0005](0005-fixed-10-degree-horizon-cut.md)'s
  fixed cut; its ±75° limit stays.

## Context

ADR-0005 fixed the cut at 10°: lower, shadows grow past 5.7 plumb lengths
(`plumb / tan(alt)`), with blurred tips and terrain in the way. Issue #40
asked for a parameter. The owner (2026-12-19): "I want the cut in the
horizon altitude to be bigger than 10 degrees and customizable (10 is
standard and the user decides)." A higher cut gives a smaller panel
(2.7 plumbs at 20°, 1.7 at 30°) at the price of hours and winter weeks.

## Decision

- **`GridConfig.horizon_degrees`**, which already fed the grids, is the
  parameter: default 10°, allowed **10° to 30°**
  (`HORIZON_DEGREES_RANGE`; was 0–45°). Below 10° stays refused, for
  ADR-0005's reasons.
- **30° is the top** because at ±75° (`MAX_LATITUDE`) the summer-solstice
  sun peaks at 38.4° (90° − 75° + 23.44°): a 30° cut still leaves it up
  for weeks (declination > 15°, ~May–Aug in the north) in each
  solstice-to-solstice half-year, so no valid CLI or site spec comes out
  empty. 45° would draw nothing past ~68°, and a 1-plumb dial loses most
  hours at any latitude.
- **It changes the geometry, so it is in the spec and its hash.** The
  field and its default are unchanged, so every saved spec keeps its
  hash; one without the field loads as 10°.
- **Nothing to draw is an error**, not a crash: a hand-made frame with the
  sun always under the cut makes `build_plot` raise `ValueError` ("the sun
  never clears the N° horizon cut in this timeframe").
- **CLI:** `--min-sun-altitude DEGREES` in "Geometry and grid"
  ([ADR-0011](0011-cli-grid-flags-name-what-they-space.md): the flag says
  what it does, `GridConfig` keeps its name); the wizard asks for it in
  its advanced step (whole degrees).

## Consequences

- ±75° stays consistent: a higher cut only shortens the hour window, so
  the hour-label repeats past ~75.5° (ADR-0005) can't get worse.
- Far from the equator a higher cut drops more winter: at London a 20°
  cut ends the Jun→Dec dial in mid-November.
- A project with a cut under 10°, possible only by hand editing, is now
  refused at load.
- The website still uses 10° until its redesign exposes the option.

## Alternatives considered

- **Keep 0–45° and rely on the empty-plot error:** allows the long
  shadows ADR-0005 rejected, and cuts that draw nothing at high latitudes.
- **A latitude-dependent upper bound:** exact, but one rule is easier to
  explain on a form.

## References

- Issue #40; commits 4a8e7cc (range, empty-plot error), ca7c11e (CLI),
  f1ede56 (wizard).
- [PROJECT_KNOWLEDGE.md § Horizon cut](../PROJECT_KNOWLEDGE.md#horizon-cut-from-10-to-30-issue-40-2026-12-19).
