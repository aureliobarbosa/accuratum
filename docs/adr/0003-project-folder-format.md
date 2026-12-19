# ADR-0003: A run is a project folder, refused when its spec is stale

- **Status:** Accepted (2026-09-28; recorded 2026-12-19)
- **Amended 2026-12-19:** custom overlay images are copied into the
  folder and saved relative to it ([ADR-0017](0017-project-folders-hold-their-own-images.md), #60);
  `--project DIR --logo X`/`--compass X` save the image; format `version` 3.
- **Issue:** PLAN Step 1

## Context

Labels used to be recomputed on every render, with overrides applied after
the placement heuristic, so an override couldn't restore a dropped label
and moved both ends of a line at once. A full year takes seconds to
compute; drawing it takes a fraction of a second.

## Decision

- A run is saved like a simulation result, in one folder:
  - `project.json`: `format`, `version: 3` (2 is still read),
    `provenance`, `spec`,
    `spec_hash`, `render` settings, and the `labels` one per line;
  - `polylines.npz`: flat `x`/`y`/`offsets` arrays plus per-line keys and
    the `spec_hash`, loaded with `allow_pickle=False`.
- **Labels are plain data.** A suppressed label is kept with `hidden: true`;
  every line end has its own label and selector. Overrides are gone.
- **`spec_hash`** is SHA-256 of the canonical spec JSON, excluding
  `location.name`; `render` is outside it.
- **Loading checks staleness:** an edited spec raises `StaleProjectError`
  (the CLI asks for `--regenerate`); an npz from another spec is
  rejected; a missing npz is recomputed and the labels kept.
- `--project DIR` renders without recomputing; render flags override
  `render` for that run only, except a `--logo`/`--compass` image, which
  is saved ([ADR-0017](0017-project-folders-hold-their-own-images.md)).

## Consequences

- Hand-editing labels in `project.json` is the supported way to fine-tune
  a dial (goal 3).
- **Trap:** a change to the geometry code doesn't change the spec, so old
  folders still pass the check and redraw old geometry (it happened with
  [ADR-0006](0006-dial-is-a-rotation-not-a-mirror.md)). They need
  `--regenerate`.
- Changing the geometry format touches only the reader and writer in
  `core/project.py` and `core/project_io.py`.

## Alternatives considered

- **Geometry in the JSON:** 0.5 MB of numbers, unreadable by hand.
- **Parquet:** needs pyarrow (~40 MB). **CSV:** offered; the owner chose
  `.npz` (no new dependency, compact, numpy-native).

## References

- Commits 3c1cfa3, f6effd8, adb38de; open follow-up #59; #60 is
  [ADR-0017](0017-project-folders-hold-their-own-images.md).
- [PROJECT_KNOWLEDGE.md § Project folders](../PROJECT_KNOWLEDGE.md#project-folders-and-editable-labels).
