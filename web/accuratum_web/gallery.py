"""The website's gallery: one sundial per place, spread across the globe, each in its own style.

Generated once, not per visit, and served as static files::

    cd web && uv run python -m accuratum_web.gallery                # into static/gallery/
    cd web && uv run python -m accuratum_web.gallery OUT_DIR        # elsewhere, to look before replacing
    cd web && uv run python -m accuratum_web.gallery --seed 75      # the styles of an earlier run

Each image is the first page the website would draw for a visitor who
reads Portuguese: the half-year in progress on the day it is generated,
titled with its place, the site's subtitle (the solstices' dates,
``21/06 → 21/12``), date labels in pt-BR and the site's address underneath
(issue #38). It goes through the site's own
:func:`~accuratum_web.sundial.page_jobs`, so those conventions follow the
site.

The look varies (issue #75). Brasília is fixed: the site's defaults in its
black and grey design, with UnB's black logo (:data:`BRASILIA_STYLE`).
Every other place gets a :class:`Style` drawn at random on each run
(:func:`sample_style`): how many hour and day lines, the colors, the day
lines' dashes, the horizon cut, the orientation, and now and then no
labels. This is a maintainer's script, not the trust boundary, so it can
use values the site's form doesn't offer. ``--seed N`` draws the styles of
an earlier run again; every run prints its seed and each place's style, and
``index.json`` keeps each image's style. The Gallery page shows every
image; the landing carousel opens with Brasília and picks five more at random.
"""

import argparse
import json
import random
import re
import sys
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, timezone
from pathlib import Path

from accuratum.core.hints import LINE_STYLES
from accuratum.core.plot import hide_labels
from accuratum.core.spec import DEFAULT_ORIENTATION, HORIZON_DEGREES_RANGE, ORIENTATIONS, GridConfig, half_year_on
from accuratum.defaults.overlays import ACCURATUM_LOGO, PACKAGE_PREFIX, resolve_image_path
from accuratum.renderers.matplotlib_backend import render, save
from accuratum_web.sundial import DESIGNS, GRID, PageJob, SundialRequest, page_jobs, page_plot

GALLERY_DIR = Path(__file__).parent / "static" / "gallery"
PNG_DPI = 120
LABEL_LANG = "pt-BR"  # the website's default language


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float


# The places of issue #22, in its order. Cities that had a university campus
# in the gallery before keep the campus's coordinates (Brasília is UnB's);
# the others are city centres, to about 0.01°.
PLACES = (
    Place("Brasília", -15.7631, -47.8706),
    Place("Toronto", 43.6629, -79.3957),
    Place("Juneau", 58.30, -134.42),
    Place("New York", 40.8075, -73.9626),
    Place("Santiago", -33.4446, -70.6507),
    Place("Caracas", 10.4906, -66.8906),
    Place("Buenos Aires", -34.60, -58.38),
    Place("Lisbon", 38.7527, -9.1581),
    Place("Paris", 48.8487, 2.3431),
    Place("Moscow", 55.76, 37.62),
    Place("Stockholm", 59.33, 18.07),
    Place("Cairo", 30.04, 31.24),
    Place("Luanda", -8.84, 13.23),
    Place("Johannesburg", -26.20, 28.05),
    Place("New Delhi", 28.61, 77.21),
    Place("Tokyo", 35.7126, 139.7620),
    Place("Beijing", 39.9869, 116.3059),
    Place("Sydney", -33.87, 151.21),
    Place("Estação Antártica Comandante Ferraz", -62.08, -58.39),
)


def half_year(today: date) -> tuple[int, int]:
    """The ``(year, period)`` in progress on *today*, one for every place.

    The solstices' UTC dates decide it: the places' own dates differ by a
    day at most, and only on a solstice."""
    return half_year_on(today, timezone.utc)


def title_for(place: Place) -> str:
    return place.name


# --- the styles (issue #75) ------------------------------------------------------------

PALETTES = {
    **{name: (design.dayline_color, design.hourline_color) for name, design in DESIGNS.items()},
    # ColorBrewer's diverging schemes' dark ends, like "earth": told apart by color-blind readers too.
    "red-blue": ("#b2182b", "#2166ac"),  # RdBu
    "orange-purple": ("#b35806", "#542788"),  # PuOr
    "purple-green": ("#762a83", "#1b7837"),  # PRGn
    "pink-green": ("#c51b7d", "#276419"),  # PiYG
    # One hue in two shades, like "grey": the darker one for the hour lines.
    "navy": ("#4d6a8a", "#0b2545"),
    "sepia": ("#8c6d46", "#3e2a14"),
}
"""Line colors by name, ``(day lines, hour lines)``: the site's designs and a few more.

Chosen by hand, not drawn as random RGB: each is dark enough to read on
white paper and prints in color or grey."""
ONE_HUE = frozenset({"grey", "black", "navy", "sepia"})
"""The palettes whose two families differ only in shade, if at all: their day lines are never solid."""
HOURLINE_MINUTES = (15, 20, 30, 60)  # GridConfig.time_step_minutes: 4, 3, 2 or 1 hour lines per hour
DAYLINE_DAYS = (5, 7, 10, 14)  # GridConfig.dayline_day_step_days
SUN_ALTITUDES = (10.0, 15.0, 20.0, 25.0, 30.0)  # GridConfig.horizon_degrees, 10° to 30° (ADR-0015)
ALTITUDE_CAPS = ((55.0, 15.0), (45.0, 20.0))
"""``(latitude, highest cut)``: from that far from the equator, no higher cut.

The library refuses only a frame with nothing above the cut, which can't
happen within ±75° (the half-year's highest noon sun is at least 38.4°
there). But a 30° cut at 59° N keeps about two of its six months, and a
nearly empty dial isn't one to show."""
NO_LABELS_CHANCE = 0.25
BRASILIA_LOGO = PACKAGE_PREFIX + "fig/unb_basic_black.jpg"  # UnB's logo in black, for the black and grey design


@dataclass(frozen=True)
class Style:
    """How one place's drawing looks: the gallery's own settings, wider than the site's form.

    ``hourline_minutes``, ``dayline_days`` and ``min_sun_altitude`` are the
    :class:`~accuratum.core.spec.GridConfig` fields ``time_step_minutes``,
    ``dayline_day_step_days`` and ``horizon_degrees``; the colors are
    :data:`PALETTES`'s ``palette``. ``labels=False`` hides every date and
    hour label. ``logo`` is a bundled image (``accuratum:fig/...``)."""

    palette: str
    dayline_color: str
    hourline_color: str
    dayline_style: str = "dashed"
    hourline_minutes: int = GRID.time_step_minutes
    dayline_days: int = GRID.dayline_day_step_days
    min_sun_altitude: float = GRID.horizon_degrees
    orientation: str = DEFAULT_ORIENTATION
    labels: bool = True
    logo: str = ACCURATUM_LOGO

    def grid(self, base: GridConfig = GRID) -> GridConfig:
        """*base*'s sampling with this style's line spacings and horizon cut. Raises ``ValueError`` out of range."""
        return replace(
            base,
            time_step_minutes=self.hourline_minutes,
            dayline_day_step_days=self.dayline_days,
            horizon_degrees=self.min_sun_altitude,
        )

    def describe(self) -> str:
        """One line for the terminal: ``grey (#666666 days, #000000 hours), dashed day lines every 7 days, ...``."""
        return ", ".join(
            [
                f"{self.palette} ({self.dayline_color} days, {self.hourline_color} hours)",
                f"{self.dayline_style} day lines every {self.dayline_days} days",
                f"hour lines every {self.hourline_minutes} min",
                f"sun above {self.min_sun_altitude:g}°",
                self.orientation.replace("_", " "),
                "labels" if self.labels else "no labels",
            ]
        )


BRASILIA_STYLE = Style(
    palette="grey",
    dayline_color=DESIGNS["grey"].dayline_color,
    hourline_color=DESIGNS["grey"].hourline_color,
    dayline_style=DESIGNS["grey"].dayline_style,
    logo=BRASILIA_LOGO,
)
"""Brasília's drawing, the same on every run (owner, issue #75): the site's defaults in black and grey."""


def max_sun_altitude(lat: float) -> float:
    """The highest horizon cut the gallery draws at *lat* (:data:`ALTITUDE_CAPS`)."""
    for latitude, cap in ALTITUDE_CAPS:
        if abs(lat) >= latitude:
            return cap
    return HORIZON_DEGREES_RANGE[1]


def sample_style(place: Place, rng: random.Random, palette: str | None = None) -> Style:
    """A style drawn at random for *place*, in *palette* if given; Brasília's is always :data:`BRASILIA_STYLE`.

    Every choice is uniform over its list, the horizon cut over the values
    *place*'s latitude allows. In a :data:`ONE_HUE` palette the day lines
    are never solid: only their dashes tell them from the hour lines."""
    if place.name == "Brasília":
        return BRASILIA_STYLE
    palette = palette or rng.choice(sorted(PALETTES))
    dayline_color, hourline_color = PALETTES[palette]
    styles = [s for s in LINE_STYLES if s != "solid" or palette not in ONE_HUE]
    return Style(
        palette=palette,
        dayline_color=dayline_color,
        hourline_color=hourline_color,
        dayline_style=rng.choice(styles),
        hourline_minutes=rng.choice(HOURLINE_MINUTES),
        dayline_days=rng.choice(DAYLINE_DAYS),
        min_sun_altitude=rng.choice([a for a in SUN_ALTITUDES if a <= max_sun_altitude(place.lat)]),
        orientation=rng.choice(ORIENTATIONS),
        labels=rng.random() >= NO_LABELS_CHANCE,
    )


def draw_styles(places: Sequence[Place], seed: int) -> list[Style]:
    """One style per place, in order: the same *seed* draws the same styles.

    The palettes are dealt from a shuffled deck, reshuffled when it runs
    out, so that one run shows them all before any comes twice: a draw per
    place gave runs with four black dials out of 18."""
    rng = random.Random(seed)
    deck: list[str] = []
    styles = []
    for place in places:
        if place.name == "Brasília":
            styles.append(BRASILIA_STYLE)
            continue
        deck = deck or rng.sample(sorted(PALETTES), len(PALETTES))
        styles.append(sample_style(place, rng, deck.pop()))
    return styles


def job_for(place: Place, style: Style, year: int, period: int, grid: GridConfig = GRID) -> PageJob:
    """The first page the site would draw at *place* for a pt-BR visitor, in *style*.

    The site's path sets the title, subtitle, footer and the compass for the
    orientation; the style then sets the grid (on *grid*'s sampling), the
    lines' colors and dashes, and the logo."""
    request = SundialRequest(
        lat=place.lat,
        lon=place.lon,
        year=year,
        period=period,
        title=title_for(place),
        orientation=style.orientation,
        logo_choice="accuratum",  # replaced below by the style's
        lang=LABEL_LANG,
    )
    job = page_jobs(request, grid=style.grid(grid))[0]
    logo = resolve_image_path(style.logo)
    hints = replace(
        job.hints,
        dayline_color=style.dayline_color,
        hourline_color=style.hourline_color,
        dayline_style=style.dayline_style,
        overlays=[replace(o, image_path=logo) if o.name == "logo" else o for o in job.hints.overlays],
    )
    return replace(job, hints=hints)


def _slug(text: str) -> str:
    """``Estação Antártica`` → ``estacao-antartica``: accents dropped, not the letters."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def generate(
    out_dir: Path, today: date, styles: Sequence[Style], grid: GridConfig = GRID, places: Sequence[Place] = PLACES
) -> list[dict]:
    """Write one PNG per place, each in its style (parallel to *places*), and ``index.json``; return the index.

    *grid* gives the sampling; each style its own line spacings and horizon cut."""
    out_dir.mkdir(parents=True, exist_ok=True)
    year, period = half_year(today)
    entries = []
    for place, style in zip(places, styles, strict=True):
        job = job_for(place, style, year, period, grid)
        plot = page_plot(job)
        if not style.labels:
            plot = hide_labels(plot)
        fig, _ = render(plot, job.hints)
        image = f"{_slug(place.name)}.png"
        save(fig, out_dir / image, dpi=PNG_DPI)  # cropped to the drawing, as the site's previews
        entries.append({"name": place.name, "image": image, "subtitle": plot.subtitle, "style": asdict(style)})
        print(f"{place.name}: {image}: {style.describe()}", file=sys.stderr)
    (out_dir / "index.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entries


def main(argv: Sequence[str] | None = None) -> None:
    """``python -m accuratum_web.gallery [OUT_DIR] [--seed N]``: draw the styles, print the seed, generate."""
    parser = argparse.ArgumentParser(prog="python -m accuratum_web.gallery", description=__doc__.splitlines()[0])
    parser.add_argument("out_dir", nargs="?", type=Path, default=GALLERY_DIR, help="default: static/gallery/")
    parser.add_argument("--seed", type=int, help="draw the styles of an earlier run; default: a fresh seed")
    args = parser.parse_args(argv)
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1_000_000)
    print(f"Gallery seed {seed} (--seed {seed} draws these styles again)", file=sys.stderr)
    generate(args.out_dir, date.today(), draw_styles(PLACES, seed))


if __name__ == "__main__":
    main()
