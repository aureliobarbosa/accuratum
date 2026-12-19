# ADR-0013: North up is the south-up drawing turned 180°, chosen in the spec

- **Status:** Accepted (2026-12-19)
- **Amended 2026-12-19:** the bundled roses are the owner's all-black
  `fig/compass_S.png` and `fig/compass_N.png`; old project paths to
  `rosa.png` / `compass_north_up.png` resolve to them (`RETIRED_IMAGES`).
- **Issue:** #51

## Context

Since 0.5.2 the dial is the ground seen from above turned 180°: south up,
west right ([ADR-0006](0006-dial-is-a-rotation-not-a-mirror.md)). Many
basic-education textbooks draw the compass with north up, so teachers
would recognise that drawing (owner, 2026-12-16). A mirror image would
put the morning on the wrong side, so north up must be a rotation too.

## Decision

- **`SundialSpec.orientation`** is `"south_up"` (default) or `"north_up"`
  (`ORIENTATIONS` in `core/spec.py`). It changes the geometry, so it lives
  in the spec and its hash, not in the render hints.
- **North up is `(x, y) → (−x, −y)`** of the south-up drawing: N up, E
  right. `project(..., north_up=True)` does it; nothing else turns. Label
  sides already come from geometry (ADR-0006), so every label turns with
  the lines; the header (logo, title, compass) stays upright.
- **The default orientation is left out of `spec_hash`.** Specs and
  projects from ≤ 0.5.2 have no field, load as south up and keep their
  hash. `project.json` always writes the field, so it can be edited.
- **The default compass follows the orientation** (`COMPASS_IMAGES` in
  `defaults/overlays.py`): `fig/compass_S.png` (S up) and
  `fig/compass_N.png` (N up), the same all-black rose. A user's compass is used as given;
  `--regenerate` swaps only a bundled one.
- **CLI:** `--orientation {south-up,north-up}` in "Geometry and grid";
  with `--project` it needs `--regenerate`, like `--label-lang`.

## Consequences

- The handedness test runs for both orientations; a mirror fails either.
- A one-sample line has no direction: its two labels go below and above
  the point in both orientations, so only that pair doesn't turn exactly.
- The default project folder name doesn't say the orientation; a second
  orientation of the same half-year needs `--project-dir` or `--force`.
- The website still draws south up; its redesign (#50) exposes the option.

## Alternatives considered

- **A renderer flag that flips the axes:** the renderer draws only what
  the `Plot` says ([ADR-0002](0002-pure-data-pipeline.md)), and the label
  placement must see the turned geometry.
- **Writing the field only when not default:** keeps `project.json`
  byte-identical, but hides the option from hand editing; dropping it from
  the hash alone keeps old projects valid.

## References

- Issue #51; commits 3f064ec, 98aadc9, 9ce9dd2.
- [PROJECT_KNOWLEDGE.md § North up](../PROJECT_KNOWLEDGE.md#north-up-issue-51-2026-12-19).
