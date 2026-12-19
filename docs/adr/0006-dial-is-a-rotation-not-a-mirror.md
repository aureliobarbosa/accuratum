# ADR-0006: The dial is the ground turned 180°, never a mirror

- **Status:** Accepted (2026-12-16; recorded 2026-12-19)
- **Issue:** #27

## Context

From v0.1 to 0.5.1 the dial was a mirror image of the ground: `project`
drew the shadow's east component as +x while +y was its south component.
No rotation of the sheet undoes a mirror. A field test at Planaltina,
against Precision Sundial's dial for the same place, found it.

## Decision

- **The drawing is the ground seen from above, turned 180°: south up,
  west right**, as Precision Sundial draws it and as Paulo chose. In
  `projections/accuratum.py`, `x = +L·sin(az)`. The S-up compass stays.
- **Label sides come from geometry**, not from assumed directions: a line
  runs right when `xs[0] <= xs[-1]`, for day and hour lines alike.
- **Geometry tests come from the physics**, not from earlier output: sun
  north → shadow up, sun east → shadow right, and a handedness test
  (east × north turns counterclockwise) that fails on any mirror whatever
  the orientation.

## Consequences

- Project folders from ≤ 0.5.1 keep the mirrored geometry and pass the
  stale-spec check ([ADR-0003](0003-project-folder-format.md)); they need
  `--regenerate`.
- North up is one more 180° turn plus an N-up compass, a rotation, so it
  doesn't conflict with this ADR; see
  [ADR-0013](0013-north-up-is-south-up-turned-180.md) (#51).
- A lock-down test of legacy output must not overrule a sign it already
  doubts.

## Alternatives considered

- **Keep the mirror and flip the compass:** impossible; a mirror is not a
  rotation.

## References

- Commit b446933; regenerated outputs bfcfbaa, 3306efc; release 0.5.2.
- [PROJECT_KNOWLEDGE.md § Mirror-image dial](../PROJECT_KNOWLEDGE.md#mirror-image-dial-issue-27-reopened-2026-12-16).
