# ADR-0012: The hour-line spacing divides the hour, or is whole hours

- **Status:** Accepted (2026-12-19)
- **Issue:** #47

## Context

Issue #47 asks for hour lines every 15, 20, 30 or 60 minutes.
`time_step_minutes` (`--hourline-spacing`) already took any integer from 1
to 240, and the drawing works at all four. But rows sit at whole multiples
of the step after standard-time midnight (issue #13), and each hour's `Hh`
label goes to the row in `[-step/2, step/2)` of it. Only when the step
divides 60, or is a whole number of hours, is that row *on* the hour.
Otherwise the label sits on a line off the hour: at 45 minutes Brasília
read `10h` on the 09:45 line and `8h` on 08:15; at 7 minutes `8h` on
08:03.

## Decision

- `time_step_minutes` is one of `TIME_STEP_MINUTES_CHOICES` in
  `core/spec.py`: **1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60, 120, 180,
  240**. That list replaces `TIME_STEP_MINUTES_RANGE`.
- `GridConfig` refuses any other value with
  `time_step_minutes must be one of 1, 2, …, got 45.`, so library users,
  `spec_from_dict` and saved projects are checked alike.
- The CLI checks `--hourline-spacing` (and its alias `--time-step`)
  against the same list: `argument --hourline-spacing: must be one of …
  minutes, got 45`. The list is not argparse `choices`, so `--help` keeps
  the `MINUTES` metavar and says the rule in words.
- Default stays 20. The website keeps its fixed grid
  ([ADR-0007](0007-website-workspace-and-trust-boundary.md)); offering a
  choice there is issue #50.

## Consequences

- Every value of the old range that drew correct labels is kept, so a
  saved project with one still loads and keeps its `spec_hash`.
- A saved project with another value (45, 90, …) is refused with a clear
  error, instead of being drawn with wrong labels. None was found in the
  repo.
- Whole-hour and sub-hour lines look the same; the only marks of a whole
  hour are its labels (a choice of #47, see PROJECT_KNOWLEDGE.md).

## Alternatives considered

- **Only the issue's set {15, 20, 30, 60}:** would refuse 120, the fast
  grid of most tests, and 5 or 10, which draw correctly, and could refuse
  someone's saved project. Nothing gained.
- **Keep any value, label by the nearest line:** a label would still name
  a line that isn't the hour; the dial would read wrong.

## References

- Issue #47; commit 7b00034.
- [PROJECT_KNOWLEDGE.md § Hour-line spacing](../PROJECT_KNOWLEDGE.md#hour-line-spacing-issue-47-2026-12-19).
