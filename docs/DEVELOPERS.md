# Accuratum — for developers

Accuratum draws the shadow lines of a vertical plumb (gnomon) on flat
ground, for any place up to 75° of latitude, computed with
[astropy](https://www.astropy.org/). One dial covers half a year, from
solstice to solstice. A full year takes two dials: December → June
(`--period 0`) and June → December (`--period 1`).

This page gets you from a fresh clone to a change you can test. It links to
the rest instead of repeating it:

| What | Where |
|---|---|
| Working rules: TDD, commits, issues, branches, agents | [CLAUDE.md](../CLAUDE.md) |
| Decisions and contracts (why things are the way they are) | [docs/adr/](adr/README.md) |
| Findings, traps, measurements, commit history by topic | [PROJECT_KNOWLEDGE.md](PROJECT_KNOWLEDGE.md) (grep it, don't read it whole) |
| What's left to do | [GitHub issues](https://github.com/aureliobarbosa/accuratum/issues) and [PLAN.md](PLAN.md) |
| The website's flow | [web/docs/UX.md](../web/docs/UX.md) |

## Set up, test, lint

You need [uv](https://docs.astral.sh/uv/). The repo has a devcontainer
(`.devcontainer/`) that installs everything.

```bash
git clone https://github.com/aureliobarbosa/accuratum.git
cd accuratum
uv sync --all-packages --extra dev --group dev   # library + web/, Python ≥ 3.12
uv run pytest -q                                 # library tests
(cd web && uv run pytest -q)                     # website tests
uv run ruff check . && uv run ruff format --check .   # what CI enforces
```

Before a commit, run `uv run ruff check --fix` and `uv run ruff format`.
Every module, public function and class in `accuratum/` needs a
Google-style docstring; ruff's `D` rules check it (tests, `web/` and
`scripts/` are exempt). CI runs only on pull requests and `v*` tags, so a
push to `main` is not checked: run the checks yourself.

The code is a pure-data pipeline, `SundialSpec → build_plot → Plot →
renderer` ([ADR-0002](adr/0002-pure-data-pipeline.md)); `core/` imports
no matplotlib and does no I/O. The module map is in
[CLAUDE.md § Architecture](../CLAUDE.md#architecture). `tests/` mirrors
the package.

To use the released package instead: `pip install accuratum`, or
`uv tool install accuratum` for just the command.

## The command line

`uv run accuratum --help` lists every option, in the groups below. Each
run computes the dial, saves it as a project folder and draws
`accuratum.png` in it. `accuratum --version` prints the installed
version, e.g. `accuratum 0.6.1`.

**The wizard.** `accuratum --wizard` (`-i`), or a bare `accuratum` on a
terminal, asks for the place, half-year, orientation, hour-line spacing,
format and title, prints the equivalent command and runs it. Without a
terminal a bare run is still an error
([ADR-0014](adr/0014-bare-run-on-a-terminal-starts-the-wizard.md)).

**Location and time.** A place name (geocoded through Nominatim, which
needs the network and allows one request a second) or `--lat-long`
(negative values need `=`). Without `--year`/`--period`, the half-year in
progress there. `--timezone` overrides the zone found at the coordinates.
Hour lines are in the zone's standard time, never daylight saving time.

```bash
accuratum "belem, brazil"
accuratum --lat-long=-15.78,-47.92 --year 2026 --period 1
```

**Output.** `-o` picks the file; its extension picks PNG, PDF or SVG.
Without `--paper` the page is cropped to the drawing; with it the drawing
is scaled onto a landscape sheet with 10 mm margins
([ADR-0010](adr/0010-paper-sizes-for-printed-pages.md)). SVG and PDF are
vector, for a print shop to scale to a panel.

```bash
accuratum --lat-long=-15.78,-47.92 -o brasilia.pdf --paper a4
```

**Project folders.** Each run saves `<location>_<year>_p<period>/`
(`--project-dir` to choose, `--force` to overwrite): `project.json`
(spec, render settings, title, labels, all hand-editable) and
`polylines.npz` (the lines). `--project DIR` draws a folder again without
recomputing; render flags then apply to that run only, except `--logo`
and `--compass`, which are saved in it. After editing the
spec in `project.json`, `--project` refuses until `--regenerate`, which
recomputes the lines and labels (label edits are lost, an edited title is
kept, the old file stays as `project.json.bak`). A `--logo` or `--compass`
image is copied into the folder's `images/` and saved relative to it, so
the folder can be moved or sent as it is; a bundled one is named
`accuratum:fig/<file>`. Replacing it with `--project DIR --logo X`
deletes the old copy. Folders are format 3; format 2 ones (0.6.0) load
and are upgraded the next time accuratum writes them. The format is
[ADR-0003](adr/0003-project-folder-format.md) and
[ADR-0017](adr/0017-project-folders-hold-their-own-images.md).

```bash
accuratum --project lat-15.78_lon-47.92_2026_p1 -o panel.svg
accuratum --project lat-15.78_lon-47.92_2026_p1 --regenerate --label-lang en
accuratum --project lat-15.78_lon-47.92_2026_p1 --logo my_school.png   # saved for good
```

In `project.json`, move a label by editing its `x`/`y`, hide or restore it
with `hidden` (labels the placement heuristic suppressed are kept, hidden),
or append a new one: `{"text": "...", "x": 0, "y": 3}`.

**Texts.** `--title` and `--subtitle` default to the place name (or its
coordinates) and the dates; `''` leaves one out. `--footer TEXT` adds a
line of small grey text under the scale bars (the website puts its address
there); there is none by default.

**Design.** Line colors (any matplotlib color, saved as `#rrggbb`),
`--dayline-style`, label size, labels black instead of the line color
(`--no-label-line-color`), and `--label-lang` (`pt-BR` writes `21/12`,
`en` writes `Dec 21`).

**Images.** `--logo`/`--compass` replace the bundled UnB logo and compass
rose in the header band; `--logo-rect`/`--compass-rect` place them in
figure fractions.

**Geometry and grid.** These are saved in the spec, so changing them on a
saved project means editing `project.json` and `--regenerate`. The flags
name what they space; the spec keeps the library's names
([ADR-0011](adr/0011-cli-grid-flags-name-what-they-space.md)):

| Flag | `GridConfig` / spec field | Default | Notes |
|---|---|---|---|
| `--dayline-spacing` | `dayline_day_step_days` | 7 | the last date always gets a line |
| `--dayline-points` | `line_points` | 500 | smoothness of day lines |
| `--hourline-spacing` | `time_step_minutes` | 20 | divides 60, or 120/180/240 ([ADR-0012](adr/0012-hourline-spacing-divides-the-hour.md)) |
| `--hourline-sampling` | `hourline_day_step_days` | 1 | smoothness of hour lines |
| `--min-sun-altitude` | `horizon_degrees` | 10 | 10° to 30° ([ADR-0015](adr/0015-horizon-cut-from-10-to-30-degrees.md)) |
| `--plumb-length` | `plumb_length` | 1 | unit of the drawing's coordinates |
| `--orientation` | `orientation` | `south-up` | `north-up` is the same dial turned 180° ([ADR-0013](adr/0013-north-up-is-south-up-turned-180.md)) |

Nothing is drawn while the sun is below the horizon cut. A higher cut
gives a smaller dial (the longest shadow is the plumb length / tan(cut))
but drops early and late hours and, far from the equator, winter weeks.
Past about 56.5° the winter sun stays under 10° for weeks, so the dial
ends before the solstice there.

## The Python API

`build_plot` returns a `Plot`: polylines, labels, title and subtitle as
plain data. `RenderHints` holds the drawing settings. A project folder
stores the bundled images as portable `accuratum:fig/...` paths, which
`resolve_image_path` turns into files before matplotlib opens them.

```python
from dataclasses import replace
from zoneinfo import ZoneInfo

from accuratum.core.builder import build_plot
from accuratum.core.project import Project
from accuratum.core.project_io import load_project, save_project
from accuratum.core.spec import GridConfig, Location, SundialSpec, solstice_timeframe
from accuratum.defaults.overlays import default_render_hints, resolve_image_path
from accuratum.renderers import matplotlib_backend

tz = "America/Sao_Paulo"
spec = SundialSpec(
    location=Location(lat=-15.78, lon=-47.92, timezone=tz),
    timeframe=solstice_timeframe(2026, 1, ZoneInfo(tz)),  # period 1: June -> December 2026
    year=2026,
    period=1,
    grid=GridConfig(time_step_minutes=30, horizon_degrees=15),
)
plot = build_plot(spec, label_lang="en")  # pure data: polylines, labels, title; no matplotlib
hints = default_render_hints(spec.orientation)  # bundled logo and compass, label size

# A project folder stores the portable "accuratum:fig/..." image paths.
save_project(Project(spec=spec, plot=plot, render=hints), "brasilia_2026_p1")
project = load_project("brasilia_2026_p1")  # what `accuratum --project` reads

# The renderer opens files, so turn those paths into real ones first.
overlays = [replace(o, image_path=resolve_image_path(o.image_path)) for o in project.render.overlays]
fig, _ = matplotlib_backend.render(project.plot, replace(project.render, overlays=overlays))
matplotlib_backend.save(fig, "brasilia.png")  # cropped to the drawing
matplotlib_backend.save(fig, "brasilia.pdf", paper="a4")  # .svg works too
```

Every `SundialSpec` input is validated on construction (`ValueError`);
the bounds are constants in `accuratum.core.spec`. `load_project` raises
`StaleProjectError` when the saved spec no longer matches its hash.

## The website

`web/` is its own uv workspace project; it imports only the library's
public API ([ADR-0007](adr/0007-website-workspace-and-trust-boundary.md)).
`web/accuratum_web/sundial.py` is the trust boundary, `app.py` the FastAPI
app (`POST /api/sundial`), `static/` the page (plain JS, translations in
`static/locales/`).

```bash
(cd web && uv run uvicorn accuratum_web.app:app --reload)   # http://127.0.0.1:8000
(cd web && uv run pytest -q)
```

The page's flow is fixed in [web/docs/UX.md](../web/docs/UX.md). The
gallery PNGs in `static/gallery/` are committed output: regenerate them
when the drawing changes, and at each solstice for the new half-year:

```bash
(cd web && uv run python -m accuratum_web.gallery)                         # fresh random styles
(cd web && uv run python -m accuratum_web.gallery --seed 34438)            # the committed run's styles
(cd web && uv run python -m accuratum_web.gallery ../agent-out/gallery)    # elsewhere, to look first
```

Every place but Brasília gets a style drawn at random
([ADR-0018](adr/0018-gallery-in-random-styles-brasilia-fixed.md)). Each
run prints its seed and every place's style, and `index.json` keeps each
image's style. All 19 take about half a minute. The site is deployed by `deploy.yml` on a `site-v*` tag.

**Usage metrics:** the site logs one anonymous JSON line per sundial,
refusal and download, counted on a Cloud Monitoring dashboard; the
wheel's downloads are on <https://pypistats.org/packages/accuratum>.
The one-time `gcloud` setup and how to read both are in
[web/docs/USAGE.md](../web/docs/USAGE.md)
([ADR-0016](adr/0016-usage-counted-from-log-lines-without-cookies.md)).

## Releases

One version for the library and the site; a `v*` tag publishes the wheel
to GitHub Releases and PyPI, a `site-v*` tag deploys the site. Bumping
means editing both `pyproject.toml` files and running `uv lock`. Only the
owner creates tags. Details: [ADR-0008](adr/0008-version-numbers-and-release-tags.md).

## How work is organised

The project does not take outside pull requests for now (see the
[README](../README.md#for-developers)); bug reports and suggestions are
welcome as issues. Inside the project, new work starts as a GitHub issue
titled `type(area): what`, labelled with one type (`bug`, `enhancement`,
`documentation`, `question`) and at least one `area: ...` label
([ADR-0009](adr/0009-github-issues-as-backlog.md); the label table is in
[CLAUDE.md](../CLAUDE.md#working-conventions)). The failing test comes
first, each subtask is one commit with a prefixed message (`feat:`,
`fix:`, `docs:`...) ending in `(#n)`, and a decision that someone could
later reopen gets an ADR in the commit that closes the issue
([docs/adr/README.md](adr/README.md)).
