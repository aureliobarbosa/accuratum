# Accuratum — for developers

> **First version.** This file is, for now, a copy of the technical sections
> of the old `README.md` (install, CLI, project folders, library usage,
> development). It will be improved in issue #52. The project's
> internals and decisions are in [PROJECT_KNOWLEDGE.md](PROJECT_KNOWLEDGE.md)
> and the working rules in [CLAUDE.md](../CLAUDE.md).

Accuratum draws a horizontal sundial (the shadow cast by a plumb/gnomon on a
flat surface) for a given location on Earth, computed precisely with
[astropy](https://www.astropy.org/).
A full year is covered by two solstice-to-solstice frames
(December → June and June → December).

## Install

Install it from PyPI:

```bash
pip install accuratum
uv tool install accuratum   # or: just the `accuratum` CLI, in its own environment
```

Or install the development version directly from GitHub, pinned to a
branch, tag, or commit if needed:

```bash
pip install git+https://github.com/aureliobarbosa/accuratum.git@main
pip install git+https://github.com/aureliobarbosa/accuratum.git@<tag-or-sha>
```

Requirements: Python ≥ 3.12. Major dependencies (astropy, matplotlib,
geopy, numpy, timezonefinder) are installed automatically.

## CLI usage

After installation the `accuratum` command is available.

### The wizard

`accuratum --wizard` (or `-i`) asks a few questions, each with a default
that Enter accepts: a place name (geocoded, then confirmed by the name
OpenStreetMap found) or latitude,longitude; the half-year (the one in
progress, December → June, June → December, or both); south or north up;
the hour-line spacing (15/20/30/60 min); png, pdf (with a paper size,
A4 by default) or svg; the title; and, if asked, the label language,
the day-line spacing and the lowest sun altitude drawn. It prints the equivalent command, then runs it as
if typed. PDF and SVG files go into the project folder. A bare
`accuratum` starts the wizard when stdin and stdout are a terminal; in a
script or CI it still fails with "provide a location"
([ADR-0014](adr/0014-bare-run-on-a-terminal-starts-the-wizard.md)).
Ctrl-C or end of input cancels without creating anything.

### Flags

```bash
# By location string (resolved via Nominatim/OpenStreetMap), for the
# half-year in progress there. Creates the project folder
# belem-brazil_<year>_p<period>/ with project.json, polylines.npz and
# accuratum.png
accuratum "belem, brazil"

# By explicit latitude/longitude (use '=' for negative values)
accuratum --lat-long=-15.78,-47.92 --output brasilia.png

# A given half-year, from solstice to solstice: --period 0 is December → June,
# 1 is June → December (--year alone gives 0, --period alone this year's)
accuratum --lat-long=-15.78,-47.92 --year 2026 --period 1

# Override the overlay logo and its position/size (figure coords, 0-1)
accuratum --lat-long=0,0 --logo my_logo.png --logo-rect=0.1,0.8,0.15,0.15

# Title and subtitle; they default to the location name (or its coordinates)
# and the timeframe. '' leaves one out
accuratum "belem, brazil" --title "Belém do Pará" --subtitle "Praça da República"

# Date labels in English (Dec 21). The default, pt-BR, writes 21/12, as do
# es and fr; hour labels (7h) are the same in every language
accuratum --lat-long=40.71,-74.01 --label-lang en

# North up, as many textbooks draw it: the same dial turned 180° (east on
# the right), with an N-up compass. The default is south-up (west on the right)
accuratum --lat-long=-15.78,-47.92 --orientation north-up

# Date and hour labels take the color of their lines; this draws them black
accuratum --lat-long=-15.78,-47.92 --no-label-line-color

# Vector output (.svg or .pdf) that a print shop can scale to any panel size
accuratum --lat-long=-15.78,-47.92 --output panel.svg

# On a sheet of paper, landscape, the drawing scaled to fit within 10 mm
# margins (a0-a4, letter, legal, tabloid; any format). Without --paper the
# page is cropped to the drawing
accuratum --lat-long=-15.78,-47.92 --output brasilia.pdf --paper a4

# Hand-edit labels in <folder>/project.json, then render without recomputing
accuratum --project lat-15.78_lon-47.92_2026_p0 --output clock.svg

# After editing the spec in project.json (e.g. "period"), recompute it
accuratum --project lat-15.78_lon-47.92_2026_p0 --regenerate

# Rewrite a saved project's labels in another language (label edits are lost)
accuratum --project lat-15.78_lon-47.92_2026_p0 --regenerate --label-lang en
```

### Project folders

Each run saves a folder (`--project-dir` sets it; an existing one is only
overwritten with `--force`):

- `project.json` — short and hand-editable: the `spec` (location, year,
  period, grid, `orientation`, ...), the `render` settings (font size, colors, logo and
  compass), the `title` and `subtitle` (`""` leaves one out), the
  `label_lang` the labels were written in, and the `labels`, one
  per line. Move a label by editing `x`/`y`;
  hide or restore one with `hidden` (labels the placement heuristic suppressed
  are kept, hidden); add one by appending `{"text": "...", "x": 0, "y": 3}`.
- `polylines.npz` — the computed day and hour lines (NumPy arrays).

Rendering a folder with `--project` uses the saved lines and labels as they
are. Render flags given on the command line win over the saved settings for
that run. If the spec was edited, `--project` refuses and asks for
`--regenerate`, which recomputes lines and labels (label edits are lost; an
edited title or subtitle is kept; the previous file is kept as
`project.json.bak`).

Hour lines are labelled in the zone's **standard time**. Where daylight
saving applies, add one hour to the dial's reading in summer, as with any
sundial.

Latitudes from 75° S to 75° N are supported. Past about 56.5°, the winter
sun stays below the 10° horizon cut for some weeks around the solstice, so
the dial covers less of the year the closer it is to the poles.

Nothing is drawn while the sun is lower than `--min-sun-altitude`
(the horizon cut), 10° by default and up to 30°. A higher cut makes
shorter shadows, so a smaller dial: the longest shadow is the plumb
length divided by tan(cut), 5.7 plumbs at 10°, 2.7 at 20°, 1.7 at 30°.
It also drops the early and late hours, and far from the equator more
winter weeks: at London (51.5° N) a 20° cut loses about two months
around the December solstice
([ADR-0015](adr/0015-horizon-cut-from-10-to-30-degrees.md)).

See `accuratum --help` for the full list of options (grid resolution,
timezone override, plumb length, etc.). The grid flags are saved in the
spec's `grid` under the library's names: `--dayline-spacing` →
`dayline_day_step_days`, `--dayline-points` → `line_points`,
`--hourline-spacing` → `time_step_minutes`, `--hourline-sampling` →
`hourline_day_step_days`, `--min-sun-altitude` → `horizon_degrees` ([ADR-0011](adr/0011-cli-grid-flags-name-what-they-space.md)).
`--hourline-spacing` takes a number of minutes that divides 60 (15, 20,
30, 60, ...) or 120, 180, 240, so that a line falls on every labelled hour
([ADR-0012](adr/0012-hourline-spacing-divides-the-hour.md)).

Geocoding uses the free [Nominatim](https://nominatim.org/) service via
`geopy`, which has strict rate limits and requires network access. For
batch or reproducible use, prefer `--lat-long`.

## Library usage

A `SundialSpec` describes the sundial; `build_plot` turns it into a `Plot`
(pure data); a renderer draws it. Labels are plain data: each endpoint label
has its own `selector`, and labels the placement heuristic suppressed are kept
with `hidden=True`.

```python
from datetime import datetime
from zoneinfo import ZoneInfo

from accuratum.core.builder import build_plot
from accuratum.core.hints import RenderHints
from accuratum.core.spec import Location, SundialSpec, TimeFrame
from accuratum.renderers import matplotlib_backend

tz = ZoneInfo("America/Sao_Paulo")
spec = SundialSpec(
    location=Location(lat=-15.78, lon=-47.92, timezone="America/Sao_Paulo"),
    timeframe=TimeFrame(start=datetime(2025, 12, 21, tzinfo=tz), end=datetime(2026, 6, 21, tzinfo=tz)),
)
plot = build_plot(spec)  # pure data: polylines + labels, no matplotlib
# build_plot(spec, label_lang="en") writes the dates as "Dec 21"; see
# accuratum.defaults.labels.LABEL_LANGUAGES

fig, _ = matplotlib_backend.render(plot, RenderHints())
fig.savefig("clock.png", dpi=200, bbox_inches="tight")
fig.savefig("clock.svg", bbox_inches="tight")  # vector; .pdf works too
```

To save and reload a project folder from Python, use
`accuratum.core.project.Project` with `accuratum.core.project_io.save_project`
/ `load_project`.

## Development

Development uses [uv](https://docs.astral.sh/uv/) and runs inside a devcontainer.

```bash
git clone https://github.com/aureliobarbosa/accuratum.git
cd accuratum
uv sync --extra dev
uv run pytest
uv run accuratum --help
```

Code formatting/linting:

```bash
uv run ruff check --fix
uv run ruff format
```

Prototype notebooks live in
[`notebooks/`](../notebooks/)
and are not shipped in the built distribution.
