# Architecture Decision Records

An ADR records one decision that shapes the project: what was decided,
why, and what it costs. They exist so that a future session, human or
agent, doesn't reopen a settled question without knowing why it was
settled. They are the project's contracts.

## When to write one

Write an ADR for any decision that a future agent could otherwise
re-litigate:

- **architecture**: module boundaries, what may import what, plug-in points;
- **contracts and data formats**: files on disk, public API, HTTP routes;
- **behaviour that looks like a bug but is chosen**, such as the 10°
  floor of the horizon cut;
- **workflow rules**: releases, versions, issues, how docs are kept.

Don't write one for a bug fix, a measurement or a trap. Those go to
[PROJECT_KNOWLEDGE.md](../PROJECT_KNOWLEDGE.md) (see
[ADR-0001](0001-record-decisions-as-adrs.md)). Day-to-day working
conventions, such as the commit format, TDD, docstrings (#67) and the
rule on committing images, live in [CLAUDE.md](../../CLAUDE.md), as
ADR-0001's table says; they need no ADR unless they set a contract that
code or other documents rely on.

## How

- **One file per decision**, `NNNN-kebab-title.md`, numbered in order.
  Copy [0000-template.md](0000-template.md). Keep it to about a page
  (40–50 lines); link the detail instead of copying it.
- **Status** is one of `Proposed`, `Accepted` or `Superseded by NNNN`,
  with a date. An ADR is `Proposed` while its issue is open and becomes
  `Accepted` in the commit that closes the issue.
- **Supersede, don't rewrite.** A reversed decision gets a new ADR; the
  old one only has its status changed to `Superseded by NNNN`. A small
  change of detail can be an `Amended YYYY-MM-DD:` line under the status.
- **References** point to the issue, the commits and the
  PROJECT_KNOWLEDGE.md section that hold the detail.
- **Add a row to the index** below in the same commit.

## Index

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-record-decisions-as-adrs.md) | Decisions are recorded as ADRs; how the docs are split | Accepted |
| [0002](0002-pure-data-pipeline.md) | Pure-data pipeline `SundialSpec → build_plot → Plot → renderer`; `core/` imports no matplotlib | Accepted |
| [0003](0003-project-folder-format.md) | A run is a project folder: `project.json` + `polylines.npz`, refused when the spec is stale | Accepted; amended 2026-12-19 |
| [0004](0004-matplotlib-only-renderer.md) | matplotlib is the only renderer; no custom SVG writer, no cairo | Accepted; amended 2026-12-19 |
| [0005](0005-fixed-10-degree-horizon-cut.md) | The 10° horizon cut is fixed; latitudes limited to ±75° | Superseded by 0015 |
| [0006](0006-dial-is-a-rotation-not-a-mirror.md) | The dial is the ground seen from above turned 180° (S up, W right), never a mirror | Accepted |
| [0007](0007-website-workspace-and-trust-boundary.md) | The website is its own uv workspace project with one route and one trust boundary (plus a download beacon); every visitor choice is a name from a fixed list | Accepted; amended 2026-12-19 (4×) |
| [0008](0008-version-numbers-and-release-tags.md) | One version for library and site; `v*` and `site-v*` tags; `+a` for site-only releases | Accepted |
| [0009](0009-github-issues-as-backlog.md) | GitHub issues are the backlog; one type label plus area labels | Accepted |
| [0010](0010-paper-sizes-for-printed-pages.md) | A page can be a standard landscape sheet (`--paper`); the site's PDF always is | Accepted; amended 2026-12-19 |
| [0011](0011-cli-grid-flags-name-what-they-space.md) | CLI grid flags say what they space (`--dayline-spacing`, ...); old names are hidden aliases; `GridConfig` keeps its names | Accepted; amended 2026-12-19 |
| [0012](0012-hourline-spacing-divides-the-hour.md) | The hour-line spacing (`time_step_minutes`) divides 60 or is whole hours, so labels sit on the hour | Accepted |
| [0013](0013-north-up-is-south-up-turned-180.md) | North up (`SundialSpec.orientation`) is the south-up drawing turned 180°, with an N-up compass | Accepted; amended 2026-12-19 |
| [0014](0014-bare-run-on-a-terminal-starts-the-wizard.md) | `--wizard`, or a bare run on a TTY, asks questions and runs the equivalent argv through `cli.main`; no TTY, no prompt | Accepted |
| [0015](0015-horizon-cut-from-10-to-30-degrees.md) | The horizon cut is `GridConfig.horizon_degrees`, 10° to 30° (default 10°), `--min-sun-altitude`; ±75° stays | Accepted |
| [0016](0016-usage-counted-from-log-lines-without-cookies.md) | Site usage is counted from whitelisted JSON log lines and a Cloud Monitoring dashboard; no cookies, no IPs, no database | Accepted; amended 2026-12-19 |
| [0017](0017-project-folders-hold-their-own-images.md) | A project folder holds its own images: custom ones are copied to `images/` and saved relative to the folder; paths that lead out are refused; `--project DIR --logo X` saves the image; format 3 | Accepted; amended 2026-12-19 |
| [0018](0018-gallery-in-random-styles-brasilia-fixed.md) | The gallery draws each place in a random style (spacings, palette, dashes, horizon cut, orientation, labels); Brasília is fixed in black and grey with UnB's black logo; `--seed N` repeats a run | Accepted |
| [0019](0019-library-silences-only-the-expected-astropy-warnings.md) | The library silences only the expected astropy/ERFA warnings, by category and message, inside `core/astronomy.py`; no module-level filter; warnings aren't errors in the tests | Accepted |
