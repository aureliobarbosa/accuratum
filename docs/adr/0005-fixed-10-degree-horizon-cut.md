# ADR-0005: The 10° horizon cut is fixed; latitudes stop at ±75°

- **Status:** Accepted (2026-09-29; recorded 2026-12-19). **Questioned by
  issue #40**, which asks for a parameter for this altitude: resolving #40
  means superseding or amending this ADR.
- **Issue:** PLAN Step 5

## Context

Day and hour lines are drawn only while the sun is at least 10° above the
horizon. Past |lat| ≈ 56.5° (90° − 23.44° − 10°) the winter sun stays
below that all day, so the dial loses its winter weeks. Shadow length is
`plumb / tan(alt)`: 5.7× the plumb at 10°, 12.7× at 4.5°.

## Decision

- **The cut stays at 10°, at every latitude** (owner's decision). Days with
  the sun below it all day are skipped (NaT in the grids, empty polylines
  dropped); the dial ends before the winter solstice there. That is
  expected, not a bug.
- **`MAX_LATITUDE = 75`.** `Location` rejects |lat| > 75 and the CLI exits
  before the timezone lookup. Past ~75.5° hour-label selectors repeat; the
  theoretical wall is 76.56°.

## Consequences

- The panel's size is set by its longest shadow, so a lower cut would more
  than double its north–south extent for a few winter weeks and shrink the
  part used all year. Long shadows also have blurry tips (the sun is ~0.5°
  wide), and a low sun is the first one blocked by terrain.
- Losing winter weeks at high latitudes is accepted. Features that lower
  the cut were ruled out; #40 reopens that question explicitly.
- The website accepts the same ±75°.

## Alternatives considered

- **A latitude-dependent cut:** keeps the solstice, but at the cost above.
- **±62° as the limit:** the original target; ±75° turned out clean at
  every longitude tried.

## References

- Commits 77831fd, b113142, 1ce757f; issue #40 and its context comment.
- [PROJECT_KNOWLEDGE.md § Latitude range](../PROJECT_KNOWLEDGE.md#latitude-range-step-5).
