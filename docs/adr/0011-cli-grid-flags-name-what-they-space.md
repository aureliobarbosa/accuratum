# ADR-0011: CLI grid flags say what they space; the library keeps its field names

- **Status:** Accepted (2026-12-19)
- **Amended 2026-12-19:** `--hourline-spacing` takes only the values of
  `TIME_STEP_MINUTES_CHOICES`, no longer a range ([ADR-0012](0012-hourline-spacing-divides-the-hour.md)).
- **Issue:** #48

## Context

Each line family has two steps: one *between* neighbouring lines and one
*along* a line (its sampling). The CLI flags didn't say which was which:
`--time-step` is the gap between hour lines, `--line-points` the number of
points on each day line, and `--dayline-day-step` and `--hourline-day-step`
look alike but mean the gap between day lines and the sampling along an
hour line. The library's `GridConfig` fields have the same names, and
`spec_hash` hashes `project.json`'s spec *with its keys*
([ADR-0003](0003-project-folder-format.md)).

## Decision

- **CLI names:** *spacing* is between lines, *points*/*sampling* is along
  a line.

  | New flag | Old flag (hidden alias) | `GridConfig` field | Default |
  |---|---|---|---|
  | `--dayline-spacing DAYS` | `--dayline-day-step` | `dayline_day_step_days` | 7 |
  | `--dayline-points N` | `--line-points` | `line_points` | 500 |
  | `--hourline-spacing MINUTES` | `--time-step` | `time_step_minutes` | 20 |
  | `--hourline-sampling DAYS` | `--hourline-day-step` | `hourline_day_step_days` | 1 |

- **The old flags keep working**, hidden from `--help`
  (`help=argparse.SUPPRESS`), and print a one-line deprecation warning on
  stderr. They are listed in `cli.DEPRECATED_GRID_FLAGS`.
- **The library keeps its field names.** `GridConfig`, `project.json` and
  the website are unchanged; the table above is the mapping.
- argparse checks the bounds (the `*_RANGE` constants of `core/spec.py`),
  so an error names the flag that was typed.

## Consequences

- Every saved project still loads and still matches its hash.
- A reader of `project.json` meets the old vocabulary; the mapping lives
  here, in `GridConfig`'s docstring and in `docs/DEVELOPERS.md`.
- `ci.yml`'s wheel smoke test uses `--line-points` and `--time-step`; it
  keeps passing (with a warning) until the owner edits the workflow.
- Removing the aliases is a breaking CLI change: do it in a minor release
  at the earliest, and say so in the release notes.

## Alternatives considered

- **Rename the `GridConfig` fields too:** would change every saved
  project's `spec_hash` (they'd all be refused as stale) unless loading
  translated old keys *and* hashing used the old ones, plus the web
  tests' fixtures. Too much for a naming fix.
- **Drop the old flags:** breaks CI and anyone's scripts for no gain.
- **`--dayline-sampling MINUTES`:** the code samples a fixed *number* of
  points per day line, not a time step, so the flag says `points`.

## References

- Issue #48; commit ae25af4.
- [PROJECT_KNOWLEDGE.md § Grid flag names](../PROJECT_KNOWLEDGE.md#grid-flag-names-issue-48-2026-12-19).
