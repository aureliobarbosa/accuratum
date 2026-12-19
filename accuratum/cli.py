"""Accuratum CLI — generates a project folder, or renders a saved one.

The CLI is the only place I/O lives: argv parsing, geocoding, timezone
lookup, current time, file output. Everything below the
``SundialSpec`` construction is pure (see :func:`accuratum.core.builder.build_plot`).

Two modes:

- **generate** (a location or ``--lat-long``): compute the sundial and save it
  as a project folder (``project.json`` + ``polylines.npz``), then render it;
- **render** (``--project DIR``): load a saved project, including hand-edited
  labels, and render it without recomputing. ``--regenerate`` recomputes it
  from its (edited) spec instead.
"""

import argparse
import math
import os
import re
import shutil
import sys
from dataclasses import replace
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from matplotlib.colors import to_hex
from timezonefinder import timezone_at

from accuratum.core.builder import build_plot
from accuratum.core.hints import LINE_STYLES, RenderHints
from accuratum.core.plot import Plot
from accuratum.core.project import Project, hints_from_dict
from accuratum.core.project_io import (
    PROJECT_FILE,
    StaleProjectError,
    images_found_in,
    load_project,
    read_project_json,
    save_project,
)
from accuratum.core.spec import (
    DAY_STEP_RANGE,
    DEFAULT_ORIENTATION,
    HORIZON_DEGREES_RANGE,
    LINE_POINTS_RANGE,
    MAX_LATITUDE,
    ORIENTATIONS,
    TIME_STEP_MINUTES_CHOICES,
    GridConfig,
    Location,
    SundialSpec,
    half_year_on,
    solstice_timeframe,
    spec_from_dict,
)
from accuratum.defaults.labels import DEFAULT_LABEL_LANG, LABEL_LANGUAGES
from accuratum.defaults.overlays import (
    DEFAULT_LABEL_FONTSIZE,
    DEFAULT_OVERLAYS,
    PACKAGE_PREFIX,
    default_overlays,
    default_render_hints,
    matching_compass,
    resolve_image_path,
)
from accuratum.defaults.titles import default_subtitle, default_title
from accuratum.location import location_to_latitude_longitude
from accuratum.renderers import matplotlib_backend

DEFAULT_OUTPUT_NAME = "accuratum.png"
_DEFAULT_GRID = GridConfig()

# Old grid flag -> its new name (issue #48, ADR-0011). Kept as hidden aliases.
DEPRECATED_GRID_FLAGS = {
    "--line-points": "--dayline-points",
    "--time-step": "--hourline-spacing",
    "--dayline-day-step": "--dayline-spacing",
    "--hourline-day-step": "--hourline-sampling",
}


def parse_lat_long(value: str) -> tuple[float, float]:
    """Parse ``--lat-long``: ``"LAT,LON"`` in degrees, optionally in parentheses.

    Raises:
        ValueError: If there aren't exactly two numbers.
    """
    cleaned = value.strip().lstrip("(").rstrip(")")
    parts = [p.strip() for p in cleaned.split(",")]
    if len(parts) != 2:
        raise ValueError(f"expected 'LAT,LON', got {value!r}")
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        raise ValueError(f"could not parse {value!r} as two floats.")


def parse_rect(value: str) -> tuple[float, float, float, float]:
    """Parse an overlay rect: ``"LEFT,BOTTOM,WIDTH,HEIGHT"`` in figure coords, optionally in parentheses.

    Raises:
        ValueError: If there aren't exactly four numbers.
    """
    cleaned = value.strip().lstrip("(").rstrip(")")
    parts = [p.strip() for p in cleaned.split(",")]
    if len(parts) != 4:
        raise ValueError(f"expected 'LEFT,BOTTOM,WIDTH,HEIGHT', got {value!r}")
    try:
        return tuple(float(p) for p in parts)  # type: ignore[return-value]
    except ValueError:
        raise ValueError(f"could not parse {value!r} as four floats.")


def parse_color(value: str) -> str:
    """Parse a color flag: any matplotlib color (``orange``, ``#123ABC``, ``C0``), returned as ``#rrggbb``.

    Raises:
        ValueError: If matplotlib doesn't know the color.
    """
    try:
        return to_hex(value)
    except ValueError:
        raise ValueError(f"not a color: {value!r}")


def parse_timezone(value: str) -> str:
    """Parse ``--timezone``: an IANA time zone name (``America/Sao_Paulo``), returned unchanged.

    Raises:
        argparse.ArgumentTypeError: If the zone is unknown or the name malformed.
    """
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise argparse.ArgumentTypeError(f"unknown IANA time zone: {value!r}") from None
    return value


def _int_in(low: int, high: int):
    """An argparse ``type`` for an integer in ``[low, high]``, so a bad grid value names its flag."""

    def parse(value: str) -> int:
        """*value* as an int, or an :class:`argparse.ArgumentTypeError` giving the bounds."""
        try:
            number = int(value)
        except ValueError:
            number = None
        if number is None or not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be an integer from {low} to {high}, got {value}")
        return number

    return parse


def _float_in(low: float, high: float, unit: str):
    """An argparse ``type`` for a finite number in ``[low, high]``, so a bad value names its flag."""

    def parse(value: str) -> float:
        """*value* as a float, or an :class:`argparse.ArgumentTypeError` giving the bounds."""
        try:
            number = float(value)
        except ValueError:
            number = math.nan
        if not low <= number <= high:  # also false for NaN
            raise argparse.ArgumentTypeError(f"must be a number from {low:g} to {high:g} {unit}, got {value}")
        return number

    return parse


def _int_of(choices: tuple[int, ...], unit: str):
    """An argparse ``type`` for an integer in *choices*, so a bad value names its flag."""

    def parse(value: str) -> int:
        """*value* as an int, or an :class:`argparse.ArgumentTypeError` listing *choices*."""
        try:
            number = int(value)
        except ValueError:
            number = None
        if number not in choices:
            allowed = ", ".join(map(str, choices))
            raise argparse.ArgumentTypeError(f"must be one of {allowed} {unit}, got {value}")
        return number

    return parse


_GRID_TYPES = {
    "--dayline-spacing": _int_in(*DAY_STEP_RANGE),
    "--dayline-points": _int_in(*LINE_POINTS_RANGE),
    "--hourline-spacing": _int_of(TIME_STEP_MINUTES_CHOICES, "minutes"),
    "--hourline-sampling": _int_in(*DAY_STEP_RANGE),
    "--min-sun-altitude": _float_in(*HORIZON_DEGREES_RANGE, "degrees"),
}


class _DeprecatedAlias(argparse.Action):
    """Store like the new flag, but warn on stderr that the old name is deprecated."""

    def __call__(self, parser, namespace, values, option_string=None):
        """Warn, then store *values* under the new flag's dest."""
        new = DEPRECATED_GRID_FLAGS[option_string]
        print(f"{parser.prog}: warning: {option_string} is deprecated; use {new}.", file=sys.stderr)
        setattr(namespace, self.dest, values)


def _rect_text(name: str) -> str:
    """The default rect of overlay *name*, as typed on the command line: ``0.12,0.82,0.12,0.12``."""
    return ",".join(f"{v:g}" for v in DEFAULT_OVERLAYS[name].rect)


_EXAMPLES = """\
examples:
  # answer a few questions instead (also what a bare `accuratum` does in a terminal)
  accuratum --wizard
  # the half-year in progress, at a place found by name
  accuratum "belem, brazil"
  # Brasília, June to December 2026, as a PDF on an A4 sheet
  accuratum --lat-long=-15.78,-47.92 --year 2026 --period 1 -o brasilia.pdf --paper a4
  # that saved project again, as an SVG, without recomputing
  accuratum --project lat-15.78_lon-47.92_2026_p1 -o panel.svg
"""


class _HelpFormatter(argparse.HelpFormatter):
    """Wraps text as usual, but keeps text that has its own line breaks (the examples) as written."""

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        """Leave *text* as is if it holds a newline, else wrap it."""
        if "\n" in text:
            return "".join(indent + line for line in text.splitlines(keepends=True))
        return super()._fill_text(text, width, indent)


def _installed_version(pkg: str) -> str:
    """*pkg*'s installed version, or ``"unknown"``; the pyproject version is the only source."""
    try:
        return version(pkg)
    except PackageNotFoundError:
        return "unknown"


def build_parser() -> argparse.ArgumentParser:
    """The ``accuratum`` argument parser; cross-flag rules are checked in :func:`_parse_args`.

    ``--help`` and ``--version`` are its only options outside a topic group.
    """
    parser = argparse.ArgumentParser(
        prog="accuratum",
        description=(
            "Generate an Accuratum sundial for a location and save it as a project folder\n"
            "(project.json + polylines.npz), or render a saved project with --project."
        ),
        epilog=_EXAMPLES,
        formatter_class=_HelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {_installed_version('accuratum')}",
        help="Print the accuratum version and exit.",
    )
    location_time = parser.add_argument_group(
        "Location and time", "A place name or --lat-long, and the half-year to draw. Or --wizard to be asked."
    )
    location_time.add_argument(
        "--wizard",
        "-i",
        action="store_true",
        help="Ask a few questions instead, print the equivalent command and run it. "
        "A bare `accuratum` in a terminal does the same. Takes no other arguments.",
    )
    location_time.add_argument(
        "location",
        nargs="?",
        default=None,
        help='Place to geocode, e.g. "belem, brazil" (needs the network; Nominatim). Or give --lat-long.',
    )
    location_time.add_argument(
        "--lat-long",
        type=parse_lat_long,
        default=None,
        metavar="LAT,LON",
        help=f"Coordinates in degrees, latitude within ±{MAX_LATITUDE:g}°. "
        "Negative values need '=': --lat-long=-15.78,-47.92.",
    )
    location_time.add_argument(
        "--year",
        type=int,
        default=None,
        help="Year the half-year ends in. Alone, it gives --period 0. "
        "Without --year and --period: the half-year in progress at the location.",
    )
    location_time.add_argument(
        "--period",
        type=int,
        choices=(0, 1),
        default=None,
        help="0 = Dec(year-1) -> Jun(year), 1 = Jun(year) -> Dec(year), between the exact solstices. "
        "Alone, it takes the current year.",
    )
    location_time.add_argument(
        "--timezone",
        type=parse_timezone,
        default=None,
        metavar="ZONE",
        help="IANA time zone of the hour lines, e.g. America/Sao_Paulo. "
        "Default: the zone at the coordinates, else UTC.",
    )
    output = parser.add_argument_group("Output")
    output.add_argument(
        "--output",
        "-o",
        default=None,
        metavar="FILE",
        help=f"Image to write (.png, .pdf, .svg). Defaults to {DEFAULT_OUTPUT_NAME} in the project folder.",
    )
    output.add_argument(
        "--paper",
        type=str.lower,
        choices=tuple(matplotlib_backend.PAPER_SIZES_MM),
        default=None,
        help=(
            "Put the drawing on this sheet, landscape, scaled to fit within 10 mm margins (any format). "
            "Default: the page is cropped to the drawing, so its size changes with the place."
        ),
    )
    project = parser.add_argument_group(
        "Project folders", "Each run saves a folder; --project renders it again without recomputing."
    )
    project.add_argument(
        "--project-dir",
        default=None,
        metavar="DIR",
        help="Folder for a new project. Defaults to <location>_<year>_p<period> in the current directory.",
    )
    project.add_argument("--force", action="store_true", help="Overwrite an existing project folder.")
    project.add_argument(
        "--project",
        default=None,
        metavar="DIR",
        help=(
            "Render a saved project folder without recomputing it. Render flags "
            "(--label-fontsize, --title, ...) override its saved render settings for this run only; "
            "--logo and --compass are saved in it (see Images)."
        ),
    )
    project.add_argument(
        "--regenerate",
        action="store_true",
        help=(
            "With --project: recompute geometry and labels from the project's spec "
            "(after editing it). The old project.json is kept as project.json.bak."
        ),
    )
    texts = parser.add_argument_group("Texts")
    texts.add_argument(
        "--title",
        default=None,
        help="Text above the drawing. Defaults to the location name, or its coordinates. "
        "'' for none. With --project: this run only.",
    )
    texts.add_argument(
        "--subtitle",
        default=None,
        help="Text under the title. Defaults to the timeframe's dates. '' for none. With --project: this run only.",
    )
    texts.add_argument(
        "--footer",
        default=None,
        metavar="TEXT",
        help="Small grey text under the scale bars, e.g. a web address. None by default. "
        "Saved in a new project; with --project: this run only, '' for none.",
    )
    design = parser.add_argument_group(
        "Design", "Saved in a new project. With --project they apply to this run only, except --label-lang."
    )
    design.add_argument(
        "--dayline-color",
        type=parse_color,
        default=None,
        metavar="COLOR",
        help=f"Color of the day lines: a name or #rrggbb. Default {RenderHints.dayline_color}.",
    )
    design.add_argument(
        "--hourline-color",
        type=parse_color,
        default=None,
        metavar="COLOR",
        help=f"Color of the hour lines: a name or #rrggbb. Default {RenderHints.hourline_color}.",
    )
    design.add_argument(
        "--dayline-style",
        choices=LINE_STYLES,
        default=None,
        help=f"Line style of the day lines. Default {RenderHints.dayline_style}. Hour lines are always solid.",
    )
    design.add_argument(
        "--label-line-color",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Date and hour labels in the color of their lines (default); --no-label-line-color draws them black.",
    )
    design.add_argument(
        "--label-fontsize",
        type=float,
        default=None,
        metavar="PT",
        help=f"Size of the date and hour labels, in points. Default {DEFAULT_LABEL_FONTSIZE:g}.",
    )
    design.add_argument(
        "--label-lang",
        choices=LABEL_LANGUAGES,
        default=None,
        help=(
            f"Language of the date labels: 21/12 (pt-BR, es, fr) or Dec 21 (en). Default {DEFAULT_LABEL_LANG}. "
            "Saved in the project; with --project it needs --regenerate."
        ),
    )
    images = parser.add_argument_group(
        "Images",
        "The logo and compass in the header above the drawing. Saved in a new project; an image file is "
        "copied into the project folder's images/. With --project, --logo and --compass are saved in the "
        "project too and used from then on; --logo-rect and --compass-rect apply to this run only.",
    )
    images.add_argument(
        "--logo",
        default=None,
        metavar="PATH",
        help="Image drawn top left: a file, or a bundled one as accuratum:fig/<file>. Default: the bundled UnB logo.",
    )
    images.add_argument(
        "--logo-rect",
        type=parse_rect,
        default=None,
        metavar="LEFT,BOTTOM,WIDTH,HEIGHT",
        help=f"Where the logo goes, in figure fractions (0-1). Default {_rect_text('logo')}.",
    )
    images.add_argument(
        "--compass",
        default=None,
        metavar="PATH",
        help="Image drawn top right, used as given: a file, or a bundled one as accuratum:fig/<file>. "
        "Default: the bundled compass rose, S up or N up to match --orientation.",
    )
    images.add_argument(
        "--compass-rect",
        type=parse_rect,
        default=None,
        metavar="LEFT,BOTTOM,WIDTH,HEIGHT",
        help=f"Where the compass goes, in figure fractions (0-1). Default {_rect_text('compass')}.",
    )
    grid = parser.add_argument_group(
        "Geometry and grid",
        "Saved in the project's spec; to change a saved project, edit project.json and use --regenerate. "
        "Coarser values compute faster.",
    )
    grid.add_argument(
        "--plumb-length",
        type=float,
        default=1.0,
        metavar="LENGTH",
        help="Height of the plumb (gnomon); the drawing's coordinates are in the same unit. Default %(default)g.",
    )
    grid.add_argument(
        "--dayline-spacing",
        type=_GRID_TYPES["--dayline-spacing"],
        default=_DEFAULT_GRID.dayline_day_step_days,
        metavar="DAYS",
        help="Days between two day lines; the last date always gets one. Default %(default)s.",
    )
    grid.add_argument(
        "--dayline-points",
        type=_GRID_TYPES["--dayline-points"],
        default=_DEFAULT_GRID.line_points,
        metavar="N",
        help="Points along each day line, sunrise to sunset (its smoothness). Default %(default)s.",
    )
    grid.add_argument(
        "--hourline-spacing",
        type=_GRID_TYPES["--hourline-spacing"],
        default=_DEFAULT_GRID.time_step_minutes,
        metavar="MINUTES",
        help="Minutes between two hour lines: a number that divides 60 (15, 20, 30, 60, ...) "
        "or 120, 180, 240, so that a line falls on every labelled hour. 20 draws three per hour. "
        "Default %(default)s.",
    )
    grid.add_argument(
        "--hourline-sampling",
        type=_GRID_TYPES["--hourline-sampling"],
        default=_DEFAULT_GRID.hourline_day_step_days,
        metavar="DAYS",
        help="Days between two points along each hour line (its smoothness). Default %(default)s.",
    )
    grid.add_argument(
        "--min-sun-altitude",
        type=_GRID_TYPES["--min-sun-altitude"],
        default=_DEFAULT_GRID.horizon_degrees,
        metavar="DEGREES",
        help="Lowest sun altitude drawn (the horizon cut), from {:g} to {:g} degrees. A higher cut gives "
        "shorter shadows, so a smaller dial, but drops the early and late hours and, far from the equator, "
        "the winter weeks with the sun always below it. Default %(default)g.".format(*HORIZON_DEGREES_RANGE),
    )
    grid.add_argument(
        "--orientation",
        choices=tuple(o.replace("_", "-") for o in ORIENTATIONS),
        default=None,
        help="Which side of the drawing faces up: south-up (west on the right) or north-up (east on the right), "
        "as many textbooks draw it. North up is the same dial turned 180°, with an N-up compass. "
        f"Default {DEFAULT_ORIENTATION.replace('_', '-')}. With --project it needs --regenerate.",
    )
    for old, new in DEPRECATED_GRID_FLAGS.items():
        grid.add_argument(
            old,
            dest=new.removeprefix("--").replace("-", "_"),
            type=_GRID_TYPES[new],
            action=_DeprecatedAlias,
            default=argparse.SUPPRESS,
            help=argparse.SUPPRESS,
        )
    return parser


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse *argv* (``sys.argv`` if ``None``) and reject incompatible flags; exits on error."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.wizard:
        parser.error("--wizard asks for everything; give it no other arguments.")
    if args.location is not None and args.lat_long is not None:
        parser.error("provide either a location string or --lat-long, not both.")
    if args.project is not None and (args.location is not None or args.lat_long is not None):
        parser.error("--project renders a saved project; don't give a location with it.")
    if args.regenerate and args.project is None:
        parser.error("--regenerate needs --project.")
    if args.label_lang is not None and args.project is not None and not args.regenerate:
        parser.error("--label-lang rewrites the labels; with --project it needs --regenerate.")
    if args.orientation is not None and args.project is not None and not args.regenerate:
        parser.error("--orientation changes the geometry; with --project it needs --regenerate.")
    return args


def resolve_location(args: argparse.Namespace) -> tuple[float, float]:
    """``(lat, lon)`` in degrees from ``--lat-long``, or else by geocoding the location string.

    Raises:
        SystemExit: If neither is given or the geocoder finds nothing.
    """
    if args.lat_long is not None:
        return args.lat_long
    if args.location is None:
        raise SystemExit("error: provide a location string or --lat-long")
    latlon = location_to_latitude_longitude(args.location)
    if latlon is None:
        raise SystemExit(f"error: could not resolve location {args.location!r} via geocoder.")
    return latlon


def _spec_from_args(args: argparse.Namespace) -> SundialSpec:
    """Build a :class:`SundialSpec` from CLI args.

    The time zone is ``--timezone``, else the one at the coordinates, else
    UTC. The timeframe is the solstice-to-solstice half-year from
    :func:`_half_year`.

    Raises:
        SystemExit: If a value is out of bounds.
    """
    lat, lon = resolve_location(args)
    if abs(lat) > MAX_LATITUDE:
        raise SystemExit(f"error: latitude {lat:g}° is outside the supported range ±{MAX_LATITUDE:g}°.")
    tz_str = args.timezone or timezone_at(lat=lat, lng=lon) or "UTC"
    tz = ZoneInfo(tz_str)
    year, period = _half_year(args, tz)
    try:
        return SundialSpec(
            location=Location(lat=lat, lon=lon, timezone=tz_str, name=args.location),
            timeframe=solstice_timeframe(year, period, tz),
            plumb_length=args.plumb_length,
            grid=GridConfig(
                dayline_day_step_days=args.dayline_spacing,
                line_points=args.dayline_points,
                hourline_day_step_days=args.hourline_sampling,
                time_step_minutes=args.hourline_spacing,
                horizon_degrees=args.min_sun_altitude,
            ),
            year=year,
            period=period,
            orientation=_orientation(args) or DEFAULT_ORIENTATION,
        )
    except ValueError as exc:
        raise SystemExit(f"error: {exc}")


def _orientation(args: argparse.Namespace) -> str | None:
    """The spec's orientation from ``--orientation`` (``north-up`` -> ``north_up``), ``None`` if not given."""
    return args.orientation.replace("-", "_") if args.orientation is not None else None


def _now(tz: ZoneInfo) -> datetime:
    """The current time in *tz*; a seam for tests to patch."""
    return datetime.now(tz=tz)


def _half_year(args: argparse.Namespace, tz: ZoneInfo) -> tuple[int, int]:
    """``(year, period)`` from the flags.

    Neither given: the half-year in progress at the location (issue #5).
    ``--year`` alone keeps period 0, as before; ``--period`` alone takes
    the current year.
    """
    if args.year is None and args.period is None:
        return half_year_on(_now(tz).date(), tz)
    year = args.year if args.year is not None else _now(tz).year
    return year, args.period if args.period is not None else 0


def project_dir_name(name: str | None, lat: float, lon: float, year: int | None, period: int | None) -> Path:
    """``<location-slug>_<year>_p<period>``, e.g. ``planaltina-df_2026_p0``.

    Without a location *name* the slug is the coordinates, e.g.
    ``lat-15.78_lon-47.92``. Relative to the current directory. The wizard
    uses it to put a PDF or SVG in the folder the run will create.
    """
    if name:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    else:
        base = f"lat{lat:.2f}_lon{lon:.2f}"
    return Path(f"{base}_{year}_p{period}")


def _default_project_dir(spec: SundialSpec) -> Path:
    """The default folder of a new project: :func:`project_dir_name` of *spec*."""
    loc = spec.location
    return project_dir_name(loc.name, loc.lat, loc.lon, spec.year, spec.period)


def _provenance() -> dict[str, str]:
    """The project's ``provenance``: accuratum and astropy versions, and the local creation time."""
    return {
        "accuratum": _installed_version("accuratum"),
        "astropy": _installed_version("astropy"),
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


# --- render hints ------------------------------------------------------------


def _render_hints(
    args: argparse.Namespace, saved: RenderHints | None, orientation: str = DEFAULT_ORIENTATION
) -> RenderHints:
    """Merge render flags over *saved* hints (or the defaults for *orientation*). Flags win.

    A ``--logo``/``--compass`` flag (or its rect) replaces the overlay of
    that name, or adds it from the default overlays of *orientation* if the
    project has none. A ``--compass`` image is used as given, whatever the
    orientation.
    """
    base = saved or default_render_hints(orientation)
    overlay_flags = (("logo", args.logo, args.logo_rect), ("compass", args.compass, args.compass_rect))
    return replace(
        _with_overlays(base, overlay_flags, orientation),
        label_fontsize=args.label_fontsize if args.label_fontsize is not None else base.label_fontsize,
        dayline_color=args.dayline_color or base.dayline_color,
        hourline_color=args.hourline_color or base.hourline_color,
        dayline_style=args.dayline_style or base.dayline_style,
        label_color_from_line=(
            args.label_line_color if args.label_line_color is not None else base.label_color_from_line
        ),
        footer=(args.footer or None) if args.footer is not None else base.footer,
    )


def _image_flags(args: argparse.Namespace) -> tuple[tuple[str, str | None, None], ...]:
    """The ``--logo``/``--compass`` images, without their rects: what ``--project`` saves."""
    return (("logo", args.logo, None), ("compass", args.compass, None))


def _with_overlays(
    hints: RenderHints,
    changes: Sequence[tuple[str, str | None, tuple[float, float, float, float] | None]],
    orientation: str = DEFAULT_ORIENTATION,
) -> RenderHints:
    """*hints* with each ``(name, image path, rect)`` of *changes* applied to the overlay of that name.

    ``None`` keeps the current value. A named overlay the hints lack is
    added from the default overlays of *orientation*.
    """
    defaults = default_overlays(orientation)
    overlays = list(hints.overlays)
    for name, path, rect in changes:
        if path is None and rect is None:
            continue
        index = next((i for i, o in enumerate(overlays) if o.name == name), None)
        current = overlays[index] if index is not None else defaults[name]
        updated = replace(
            current,
            image_path=_portable_path(path) if path is not None else current.image_path,
            rect=rect if rect is not None else current.rect,
        )
        if index is None:
            overlays.append(updated)
        else:
            overlays[index] = updated
    return replace(hints, overlays=overlays)


def _portable_path(path: str) -> str:
    """*path* made absolute, so it names the same file whatever the project folder.

    A bundled image (``accuratum:fig/...``) is kept as it is. Saving the
    project copies any other file into the folder and stores it relative to
    it (:func:`accuratum.core.project_io.save_project`).
    """
    if path.startswith(PACKAGE_PREFIX):
        return path
    return os.path.abspath(path)


def _resolved(hints: RenderHints) -> RenderHints:
    """Resolve ``accuratum:`` image paths and check that every overlay file exists.

    Raises:
        SystemExit: If a path leaves the package or a file is missing.
    """
    overlays = []
    for overlay in hints.overlays:
        try:
            path = resolve_image_path(overlay.image_path)
        except ValueError as exc:
            raise SystemExit(f"error: {overlay.name or 'overlay'} {exc}")
        if not os.path.isfile(path):
            raise SystemExit(f"error: {overlay.name or 'overlay'} file not found: {path}")
        overlays.append(replace(overlay, image_path=path))
    return replace(hints, overlays=overlays)


def _titled(plot: Plot, args: argparse.Namespace) -> Plot:
    """Replace the plot's title and subtitle with the ones given by flag."""
    return replace(
        plot,
        title=args.title if args.title is not None else plot.title,
        subtitle=args.subtitle if args.subtitle is not None else plot.subtitle,
    )


def _kept(saved: str | None, old_default: str, new_default: str) -> str:
    """The title or subtitle to keep on regenerate.

    A text edited by hand (*saved* differs from *old_default*) survives; a
    default or missing one becomes *new_default*.
    """
    return new_default if saved is None or saved == old_default else saved


# --- modes -------------------------------------------------------------------


def _generate(args: argparse.Namespace) -> tuple[Project, Path]:
    """Generate mode: compute a new project from the location flags and save it.

    Returns:
        The project and its folder.

    Raises:
        SystemExit: If the folder already holds a project (without
            ``--force``), an overlay image is missing, or a value is out of
            bounds.
    """
    spec = _spec_from_args(args)
    folder = Path(args.project_dir) if args.project_dir else _default_project_dir(spec)
    if (folder / PROJECT_FILE).exists() and not args.force:
        raise SystemExit(
            f"error: {folder} already holds a project; use --project {folder} to render it, or --force to overwrite."
        )
    render = _render_hints(args, None, spec.orientation)
    _resolved(render)  # fail on a missing image before the slow computation
    lang = args.label_lang or DEFAULT_LABEL_LANG
    plot = _titled(build_plot(spec, lang), args)
    project = Project(spec=spec, plot=plot, render=render, provenance=_provenance(), label_lang=lang)
    save_project(project, folder)
    print(f"Saved project to {folder}/")
    return project, folder


def _regenerate(
    folder: Path,
    label_lang: str | None = None,
    orientation: str | None = None,
    images: Sequence[tuple[str, str | None, None]] = (),
) -> Project:
    """Recompute *folder*'s project from its spec and save it, keeping a ``.bak``.

    The timeframe follows ``year``/``period`` when the spec has them. The
    labels keep the saved language unless *label_lang* is given; label
    edits are lost (#59), hand-edited titles are kept (:func:`_kept`).
    *orientation* replaces the spec's; a bundled compass is swapped for the
    one of the (new or edited) orientation, a user's compass is kept.
    *images* (:func:`_image_flags`) replace the saved logo or compass.
    Custom images are copied into the folder if they aren't in it yet
    (an absolute path saved before issue #60).

    Raises:
        ValueError: If a newer accuratum saved the project, the saved spec
            is malformed or out of bounds, or an image path leads out of the
            folder.
        SystemExit: If an overlay image is missing.
    """
    data = read_project_json(folder)
    label_lang = label_lang or data.get("label_lang", DEFAULT_LABEL_LANG)
    spec = spec_from_dict(data["spec"])
    old_title, old_subtitle = default_title(spec), default_subtitle(spec)
    if spec.year is not None and spec.period is not None:
        spec.timeframe = solstice_timeframe(spec.year, spec.period, ZoneInfo(spec.location.timezone))
    if orientation is not None:
        spec.orientation = orientation
    render = images_found_in(matching_compass(hints_from_dict(data.get("render", {})), spec.orientation), folder)
    render = _with_overlays(render, images, spec.orientation)
    _resolved(render)  # fail on a missing image before the slow computation
    shutil.copyfile(folder / PROJECT_FILE, folder / (PROJECT_FILE + ".bak"))
    plot = build_plot(spec, label_lang)
    plot = replace(
        plot,
        title=_kept(data.get("title"), old_title, plot.title),
        subtitle=_kept(data.get("subtitle"), old_subtitle, plot.subtitle),
    )
    project = Project(spec=spec, plot=plot, render=render, provenance=_provenance(), label_lang=label_lang)
    save_project(project, folder)
    print(f"Regenerated {folder}/ (previous file kept as {PROJECT_FILE}.bak)")
    return project


def _save_images(project: Project, folder: Path, images: Sequence[tuple[str, str | None, None]]) -> Project:
    """*project* with *images* (:func:`_image_flags`) as its logo or compass, saved in *folder*.

    The rest of ``project.json`` is written back as it was loaded. The
    images are copied into the folder, and a copy they replace is deleted
    (:func:`~accuratum.core.project_io.save_project`).

    Raises:
        SystemExit: If an image is missing; nothing is saved then.
    """
    updated = replace(project, render=_with_overlays(project.render, images, project.spec.orientation))
    _resolved(updated.render)
    save_project(updated, folder)
    names = " and ".join(name for name, path, _ in images if path is not None)
    print(f"Saved the new {names} in {folder}/")
    return updated


def _open(args: argparse.Namespace) -> tuple[Project, Path]:
    """Render mode: load ``--project``, or regenerate it with ``--regenerate``.

    A ``--logo`` or ``--compass`` image is saved in the project
    (:func:`_save_images`); the other render flags apply to this run only.

    Returns:
        The project and its folder.

    Raises:
        SystemExit: If there is no ``project.json``, or it is stale or invalid.
    """
    folder = Path(args.project)
    if not (folder / PROJECT_FILE).is_file():
        raise SystemExit(f"error: no {PROJECT_FILE} in {folder}")
    images = _image_flags(args)
    try:
        if args.regenerate:
            return _regenerate(folder, args.label_lang, _orientation(args), images), folder
        project = load_project(folder)
        if any(path is not None for _, path, _ in images):
            project = _save_images(project, folder, images)
        return project, folder
    except StaleProjectError as exc:
        raise SystemExit(f"error: {exc} Run with --project {folder} --regenerate.")
    except ValueError as exc:
        raise SystemExit(f"error: {folder / PROJECT_FILE}: {exc}")


def _interactive() -> bool:
    """Whether a person is at the terminal: stdin and stdout are both TTYs (a seam for tests)."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI on *argv* (``sys.argv`` if ``None``): open or generate a project, then render it.

    ``--wizard`` alone, or no arguments at all on a terminal, runs the
    wizard instead (ADR-0014); with no terminal, no arguments stays an error.
    ``--help`` and ``--version`` print and exit 0 through ``SystemExit``.

    Returns:
        The exit status: 0, or the wizard's. Errors exit through ``SystemExit`` with a message.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["--wizard"], ["-i"]) or (not argv and _interactive()):
        from accuratum.wizard import run_wizard  # the wizard imports this module

        return run_wizard()
    args = _parse_args(argv)
    project, folder = _open(args) if args.project is not None else _generate(args)
    hints = _resolved(_render_hints(args, project.render))
    output = args.output or str(folder / DEFAULT_OUTPUT_NAME)
    _save(_titled(project.plot, args), hints, output, paper=args.paper)
    print(f"Saved Accuratum clock to {output}")
    return 0


def _save(plot: Plot, hints: RenderHints, output: str, paper: str | None = None) -> None:
    """Render with matplotlib and save to *output*; its extension (.png, .pdf, .svg) picks the format.

    *paper* is a key of :data:`~accuratum.renderers.matplotlib_backend.PAPER_SIZES_MM`,
    or ``None`` to crop the page to the drawing.
    """
    fig, _ = matplotlib_backend.render(plot, hints)
    matplotlib_backend.save(fig, output, paper=paper)


__all__ = ["build_parser", "main", "parse_lat_long", "parse_rect", "parse_timezone", "resolve_location"]


if __name__ == "__main__":
    sys.exit(main())
