"""The interactive wizard: a few questions, then the same run as the flags (issue #49).

``accuratum --wizard`` (or ``-i``, or a bare ``accuratum`` on a terminal)
asks where the sundial is and a handful of choices, each with a default
that Enter accepts. It then prints the equivalent command line, so the
user learns the flags, and runs that argv through :func:`accuratum.cli.main`:
the wizard builds arguments and never duplicates the CLI's logic.

Only the stdlib's ``input`` is used. The question and answer functions are
injected, so tests script a whole session.
"""

import contextlib
import io
import shlex
from dataclasses import dataclass
from typing import Callable, Sequence
from zoneinfo import ZoneInfo

from geopy.exc import GeopyError
from timezonefinder import timezone_at

from accuratum import cli
from accuratum.core.project_io import PROJECT_FILE
from accuratum.core.spec import (
    DAY_STEP_RANGE,
    HORIZON_DEGREES_RANGE,
    MAX_LATITUDE,
    MAX_YEAR,
    MIN_YEAR,
    GridConfig,
    half_year_on,
)
from accuratum.defaults.labels import DEFAULT_LABEL_LANG, LABEL_LANGUAGES
from accuratum.location import find_place
from accuratum.renderers.matplotlib_backend import PAPER_SIZES_MM

Ask = Callable[[str], str]
Say = Callable[..., None]

HOURLINE_SPACINGS = ("15", "20", "30", "60")
"""The hour-line spacings offered, in minutes: a short list of the CLI's choices (ADR-0012)."""
DEFAULT_PAPER = "a4"
"""The wizard's paper for a PDF. The CLI's default crops the page instead, but a PDF is usually printed."""
_MONTHS = {0: ("Dec", "Jun"), 1: ("Jun", "Dec")}


class _Cancelled(Exception):
    """The user chose not to go on; nothing was created."""


@dataclass(frozen=True)
class _Place:
    """Where the sundial is: a place *name* to pass on, or ``None`` for coordinates."""

    name: str | None
    lat: float
    lon: float

    def argv(self) -> list[str]:
        """The location argument: the place name, or ``--lat-long=LAT,LON`` (the ``=`` keeps negatives)."""
        return [self.name] if self.name else [f"--lat-long={self.lat},{self.lon}"]


def _words(options: Sequence[str]) -> str:
    """``"a, b or c"``."""
    return ", ".join(options[:-1]) + " or " + options[-1]


def _pick(ask: Ask, say: Say, prompt: str, options: Sequence[str], default: str) -> str:
    """Ask until the answer is one of *options*; Enter gives *default*."""
    while True:
        answer = ask(f"{prompt} ({'/'.join(options)}) [{default}]: ").strip().lower() or default
        for option in options:
            if answer == option.lower():
                return option
        say(f"Please answer {_words(options)}.")


def _menu(ask: Ask, say: Say, question: str, entries: Sequence[str], default: int = 1) -> int:
    """Show numbered *entries* and return the number chosen (from 1); Enter gives *default*."""
    say(question)
    for number, entry in enumerate(entries, start=1):
        say(f"  {number}) {entry}")
    numbers = [str(n) for n in range(1, len(entries) + 1)]
    while True:
        answer = ask(f"Choice [{default}]: ").strip() or str(default)
        if answer in numbers:
            return int(answer)
        say(f"Please answer {_words(numbers)}.")


def _yes(ask: Ask, say: Say, prompt: str, default: bool) -> bool:
    """A yes/no question; Enter gives *default*."""
    while True:
        answer = ask(f"{prompt} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        say("Please answer y or n.")


def _int(ask: Ask, say: Say, prompt: str, default: int, low: int, high: int) -> int:
    """Ask for an integer in ``[low, high]``; Enter gives *default*."""
    while True:
        answer = ask(f"{prompt} [{default}]: ").strip()
        if not answer:
            return default
        if answer.lstrip("-").isdigit() and low <= int(answer) <= high:
            return int(answer)
        say(f"Please answer a whole number from {low} to {high}.")


def _ask_coordinates(ask: Ask, say: Say) -> _Place:
    """Ask for ``LAT,LON`` until it parses and the latitude is within ±75°."""
    while True:
        try:
            lat, lon = cli.parse_lat_long(ask("Latitude,longitude (e.g. -15.78,-47.92): "))
        except ValueError:
            say("Please give two numbers separated by a comma, e.g. -15.78,-47.92.")
            continue
        if abs(lat) <= MAX_LATITUDE:
            return _Place(None, lat, lon)
        say(f"Latitude {lat:g}° is outside the supported range, ±{MAX_LATITUDE:g}°.")


def _ask_place(ask: Ask, say: Say) -> _Place:
    """Where the sundial is: a place name, geocoded and confirmed, or coordinates."""
    while True:
        kind = _menu(ask, say, "Where is the sundial?", ["a place name, e.g. belem, brazil", "latitude and longitude"])
        if kind == 2:
            return _ask_coordinates(ask, say)
        name = ask("Place name: ").strip()
        if not name:
            continue
        say("Looking it up on OpenStreetMap...")
        try:
            with contextlib.redirect_stdout(io.StringIO()):  # find_place prints its own errors
                found = find_place(name)
        except (ValueError, GeopyError) as exc:
            say(f"The search failed ({exc or type(exc).__name__}). Try again, or give latitude and longitude.")
            continue
        if found is None:
            say(f"Nothing found for {name!r}. Try another spelling, or add the country.")
            continue
        lat, lon, address = found
        if abs(lat) > MAX_LATITUDE:
            say(f"{address} is at latitude {lat:.2f}°, outside the supported range, ±{MAX_LATITUDE:g}°.")
            continue
        say(f"Found: {address} ({lat:.4f}, {lon:.4f})")
        if _yes(ask, say, "Is this the place?", True):
            return _Place(name, lat, lon)


def _ask_half_years(ask: Ask, say: Say, place: _Place) -> list[tuple[int, int]]:
    """The ``(year, period)`` pairs to draw: the one in progress, one chosen, or both of a year."""
    tz = ZoneInfo(timezone_at(lat=place.lat, lng=place.lon) or "UTC")
    year, period = half_year_on(cli._now(tz).date(), tz)
    first, last = _MONTHS[period]
    start_year = year - 1 if period == 0 else year
    choice = _menu(
        ask,
        say,
        "Which half-year? A sundial covers one solstice to the next.",
        [
            f"the one in progress: {first} {start_year} -> {last} {year}",
            "December -> June",
            "June -> December",
            "both, a whole year (two drawings)",
        ],
    )
    if choice == 1:
        return [(year, period)]
    year = _int(ask, say, "Year it ends in", year, MIN_YEAR, MAX_YEAR)
    return {2: [(year, 0)], 3: [(year, 1)], 4: [(year, 0), (year, 1)]}[choice]


def _ask_options(ask: Ask, say: Say, place: _Place) -> tuple[list[str], str, list[str]]:
    """The other answers: flags before ``-o``, the file type, flags after ``-o``.

    Only answers that differ from the CLI's defaults become flags, so the
    printed command stays short.
    """
    flags: list[str] = []
    say("Which side faces up? South has west on the right; north has east on the right, as in many textbooks.")
    if _pick(ask, say, "Up", ("south", "north"), "south") == "north":
        flags += ["--orientation", "north-up"]
    default_spacing = str(GridConfig().time_step_minutes)
    spacing = _pick(ask, say, "Minutes between hour lines", HOURLINE_SPACINGS, default_spacing)
    if spacing != default_spacing:
        flags += ["--hourline-spacing", spacing]
    kind = _pick(ask, say, "File type", ("png", "pdf", "svg"), "png")
    after: list[str] = []
    if kind == "pdf":
        paper = _pick(ask, say, "Paper", (*PAPER_SIZES_MM, "none"), DEFAULT_PAPER)
        if paper != "none":
            after += ["--paper", paper]
    title = ask(f"Title above the drawing [{place.name or 'the coordinates'}]: ").strip()
    if title:
        after += [f"--title={title}"] if title.startswith("-") else ["--title", title]
    if _yes(ask, say, "Advanced options (label language, day-line spacing, lowest sun altitude)?", False):
        lang = _pick(ask, say, "Language of the date labels", LABEL_LANGUAGES, DEFAULT_LABEL_LANG)
        if lang != DEFAULT_LABEL_LANG:
            after += ["--label-lang", lang]
        default_days = GridConfig().dayline_day_step_days
        days = _int(ask, say, "Days between day lines", default_days, *DAY_STEP_RANGE)
        if days != default_days:
            after += ["--dayline-spacing", str(days)]
        default_cut = round(GridConfig().horizon_degrees)
        low, high = (round(d) for d in HORIZON_DEGREES_RANGE)
        say("A higher lowest sun altitude gives shorter shadows (a smaller dial) but fewer early and late hours.")
        cut = _int(ask, say, "Lowest sun altitude drawn, in degrees", default_cut, low, high)
        if cut != default_cut:
            after += ["--min-sun-altitude", str(cut)]
    return flags, kind, after


def build_argvs(ask: Ask, say: Say) -> list[list[str]]:
    """Ask the questions and return one CLI argv per half-year to draw.

    Raises:
        EOFError, KeyboardInterrupt: When input ends or the user presses Ctrl-C.
        _Cancelled: If the user won't replace an existing project folder.
    """
    place = _ask_place(ask, say)
    half_years = _ask_half_years(ask, say, place)
    before, kind, after = _ask_options(ask, say, place)
    argvs = []
    for year, period in half_years:
        folder = cli.project_dir_name(place.name, place.lat, place.lon, year, period)
        output = ["-o", f"{folder.as_posix()}/accuratum.{kind}"] if kind != "png" else []
        argv = [*place.argv(), "--year", str(year), "--period", str(period), *before, *output, *after]
        if (folder / PROJECT_FILE).exists():
            if not _yes(ask, say, f"{folder} already holds a sundial. Replace it?", False):
                raise _Cancelled
            argv.append("--force")
        argvs.append(argv)
    return argvs


def run_wizard(ask: Ask = input, say: Say = print, run: Callable[[list[str]], int] | None = None) -> int:
    """Run the wizard: ask, print the equivalent command, then run it if the user agrees.

    Args:
        ask: Shows a prompt and returns the answer, like ``input``.
        say: Prints a line, like ``print``.
        run: Runs one CLI argv and returns its exit status; defaults to
            :func:`accuratum.cli.main`.

    Returns:
        The exit status: 0, or 1 when cancelled (Ctrl-C, end of input, or
        an existing folder not replaced). Nothing is created when cancelled.
    """
    run = run or cli.main
    say("Accuratum wizard: a few questions, Enter accepts the [default]. Ctrl-C quits.")
    try:
        argvs = build_argvs(ask, say)
        say("")
        say("The same, without the wizard:")
        for argv in argvs:
            say("  " + shlex.join(["accuratum", *argv]))
        if not _yes(ask, say, "Draw it now?", True):
            say("Run the command above when you're ready.")
            return 0
    except (EOFError, KeyboardInterrupt, _Cancelled):
        say("")
        say("Cancelled; nothing was created.")
        return 1
    for argv in argvs:
        status = run(argv)
        if status:
            return status
    return 0


__all__ = ["HOURLINE_SPACINGS", "build_argvs", "run_wizard"]
