"""Sundial specification — the JSON-roundtrippable input to ``build_plot``.

A ``SundialSpec`` is pure data: location, timeframe and knobs. It
contains no astropy or matplotlib objects. Only :func:`solstice_timeframe`
and the half-year helpers ask astropy, for the solstice instants.

JSON-roundtrip is provided by :func:`spec_to_dict` and :func:`spec_from_dict`;
the latter rebuilds the nested dataclasses, which re-check every bound.

Rendering concerns (overlay images, canvas size, fonts) live in
:mod:`accuratum.core.hints`, not here: they don't change the geometry, so
they stay out of :func:`spec_hash`. A saved project keeps both (see
:mod:`accuratum.core.project`).
"""

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from accuratum.core.astronomy import solstice_instant

# Past ~75.5° the summer sun stays above a 10° horizon cut nearly all day,
# and the hour lines of one clock hour start to repeat. Up to here the dial
# is only shortened: the winter weeks with the sun below the cut drop out.
MAX_LATITUDE = 75.0

# Input bounds. Specs come from project files and web requests, so each
# value is checked: one spec must not be able to exhaust a server.
MIN_YEAR, MAX_YEAR = 1901, 2100  # ERFA's Earth ephemeris (epv00) covers 1900-2100
MAX_TIMEFRAME_DAYS = 366
LINE_POINTS_RANGE = (2, 10_000)
# Hour-line spacings: the divisors of 60, then whole hours up to 4. Rows sit
# on whole multiples of the step after standard-time midnight, so only these
# put a row exactly on each labelled hour; 45 would label the 09:45 line
# "10h" (issue #47, docs/adr/0012-hourline-spacing-divides-the-hour.md).
TIME_STEP_MINUTES_CHOICES = (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60, 120, 180, 240)
DAY_STEP_RANGE = (1, 183)
# The horizon cut (issue #40, docs/adr/0015-horizon-cut-from-10-to-30-degrees.md):
# never under 10° (shadows past 5.7 plumb lengths, blurred and blocked by
# terrain), and at most 30°, so that at MAX_LATITUDE the summer-solstice sun
# (38.4° high at noon) still clears it for weeks in either half-year.
HORIZON_DEGREES_RANGE = (10.0, 30.0)
# Which way the drawing faces (issue #51). Both are the ground seen from
# above, turned so that south or north is up; north up is south up turned
# 180°, never a mirror (docs/adr/0013-north-up-is-south-up-turned-180.md).
ORIENTATIONS = ("south_up", "north_up")
DEFAULT_ORIENTATION = "south_up"


def _check_int(name: str, value: Any, low: int, high: int) -> None:
    """Raise ``ValueError`` unless *value* is an int (not a bool) in ``[low, high]``."""
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}, got {value!r}.")


def _check_choice(name: str, value: Any, choices: tuple[int, ...]) -> None:
    """Raise ``ValueError`` unless *value* is an int (not a bool) in *choices*."""
    if not isinstance(value, int) or isinstance(value, bool) or value not in choices:
        allowed = ", ".join(map(str, choices))
        raise ValueError(f"{name} must be one of {allowed}, got {value!r}.")


def _check_number(name: str, value: Any, low: float = -math.inf, high: float = math.inf) -> None:
    """Raise ``ValueError`` unless *value* is a finite int or float (not a bool) in ``[low, high]``."""
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if not ok or not low <= value <= high:
        raise ValueError(f"{name} must be a finite number from {low:g} to {high:g}, got {value!r}.")


@dataclass(frozen=True)
class Location:
    """Where the dial stands.

    Attributes:
        lat: Latitude in degrees, north positive, at most :data:`MAX_LATITUDE` from the equator.
        lon: Longitude in degrees, east positive, in ``[-180, 180]``.
        timezone: IANA time zone name (``America/Sao_Paulo``); the hour lines follow its
            standard time.
        name: Display name for the title. Left out of :func:`spec_hash`.

    Raises:
        ValueError: On construction, if a field is out of range or the zone is unknown.
    """

    lat: float
    lon: float
    timezone: str
    name: str | None = None

    def __post_init__(self) -> None:
        """Check the coordinates against their bounds and the zone against the IANA database."""
        _check_number("lat", self.lat)
        if abs(self.lat) > MAX_LATITUDE:
            raise ValueError(f"latitude {self.lat:g}° is outside the supported range ±{MAX_LATITUDE:g}°.")
        _check_number("lon", self.lon, -180.0, 180.0)
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            raise ValueError(f"timezone {self.timezone!r} is not a known IANA time zone.") from None


@dataclass(frozen=True)
class TimeFrame:
    """Closed interval ``[start, end]`` as timezone-aware datetimes.

    The grids use only the local dates of both ends (see :mod:`accuratum.core.timegrid`).

    Raises:
        ValueError: On construction, if an end is naive, or *end* is not after *start*
            by at most :data:`MAX_TIMEFRAME_DAYS` days.
    """

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        """Check that both ends are aware and the frame is at most :data:`MAX_TIMEFRAME_DAYS` days long."""
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("TimeFrame.start and TimeFrame.end must be timezone-aware.")
        days = (self.end - self.start).total_seconds() / 86400
        if not 0 < days <= MAX_TIMEFRAME_DAYS:
            raise ValueError(f"timeframe end must come after its start, at most {MAX_TIMEFRAME_DAYS} days later.")


@dataclass(frozen=True)
class GridConfig:
    """How densely the day and hour lines are sampled, and where the horizon cut is.

    The CLI flags have clearer names (``docs/adr/0011-cli-grid-flags-name-what-they-space.md``),
    given in brackets.

    Attributes:
        dayline_day_step_days: Days between two day lines; the frame's last date always gets
            one (``--dayline-spacing``).
        line_points: Samples along each day line, sunrise to sunset (``--dayline-points``).
        hourline_day_step_days: Days between two samples along each hour line
            (``--hourline-sampling``).
        time_step_minutes: Minutes between two hour lines, one of
            :data:`TIME_STEP_MINUTES_CHOICES` (a divisor of 60, or 120, 180, 240) so that a
            line falls on every labelled hour; 20 gives three per hour (``--hourline-spacing``).
        horizon_degrees: Solar altitude, in degrees, below which nothing is drawn: the
            horizon cut, from 10° (the default) to 30° (:data:`HORIZON_DEGREES_RANGE`). A higher
            cut gives shorter shadows, so a smaller panel, and drops more of the early and late
            hours and of the high-latitude winter (``--min-sun-altitude``; see
            ``docs/adr/0015-horizon-cut-from-10-to-30-degrees.md``).

    Raises:
        ValueError: On construction, if a field is outside its ``*_RANGE`` bounds, or
            *time_step_minutes* is not in :data:`TIME_STEP_MINUTES_CHOICES`.
    """

    dayline_day_step_days: int = 7
    line_points: int = 500
    hourline_day_step_days: int = 1
    time_step_minutes: int = 20
    horizon_degrees: float = 10.0

    def __post_init__(self) -> None:
        """Check every field against its ``*_RANGE`` bounds or its choices."""
        _check_int("dayline_day_step_days", self.dayline_day_step_days, *DAY_STEP_RANGE)
        _check_int("line_points", self.line_points, *LINE_POINTS_RANGE)
        _check_int("hourline_day_step_days", self.hourline_day_step_days, *DAY_STEP_RANGE)
        _check_choice("time_step_minutes", self.time_step_minutes, TIME_STEP_MINUTES_CHOICES)
        _check_number("horizon_degrees", self.horizon_degrees, *HORIZON_DEGREES_RANGE)


@dataclass
class SundialSpec:
    """Everything needed to compute the sundial's geometry.

    ``timeframe`` is what the computation uses. ``year`` and ``period`` are
    the CLI options that produced it (``None`` for a hand-built timeframe).

    Attributes:
        location: Where the dial stands.
        timeframe: The dates the day lines cover.
        plumb_length: Height of the plumb (gnomon); the drawing's coordinates are in the same
            unit, so 1.0 gives coordinates in plumb lengths.
        grid: Sampling and horizon settings.
        sundial_type: Name of the projection; only ``"accuratum"`` exists.
        year: The ``--year`` that produced *timeframe*, from :data:`MIN_YEAR` to :data:`MAX_YEAR`.
        period: The ``--period`` (0: Dec→Jun, 1: Jun→Dec) that produced *timeframe*.
        orientation: One of :data:`ORIENTATIONS`: ``"south_up"`` (south up, west right) or
            ``"north_up"`` (the same drawing turned 180°: north up, east right). At its
            default it is left out of :func:`spec_hash`, so older projects keep their hash.

    Raises:
        ValueError: On construction, if *plumb_length* is not positive, *year* is out of
            range, *period* is not 0, 1 or ``None``, or *orientation* is unknown.
    """

    location: Location
    timeframe: TimeFrame
    plumb_length: float = 1.0
    grid: GridConfig = field(default_factory=GridConfig)
    sundial_type: str = "accuratum"
    year: int | None = None
    period: int | None = None
    orientation: str = DEFAULT_ORIENTATION

    def __post_init__(self) -> None:
        """Check the plumb length, year, period and orientation."""
        _check_number("plumb_length", self.plumb_length)
        if self.plumb_length <= 0:
            raise ValueError(f"plumb_length must be positive, got {self.plumb_length!r}.")
        if self.year is not None:
            _check_int("year", self.year, MIN_YEAR, MAX_YEAR)
        if self.period not in (None, 0, 1) or isinstance(self.period, bool):
            raise ValueError(f"period must be 0 or 1, got {self.period!r}.")
        if not isinstance(self.orientation, str) or self.orientation not in ORIENTATIONS:
            raise ValueError(f"orientation must be one of {', '.join(ORIENTATIONS)}, got {self.orientation!r}.")


def solstice_date(year: int, month: int, tz: tzinfo) -> date:
    """The local date, in *tz*, of the June (*month* 6) or December (12) solstice of *year*.

    One solstice instant can fall on two dates: 22 Dec 2027 02:42 UTC is
    still the 21st in Brasília.
    """
    return solstice_instant(year, month).astimezone(tz).date()


def solstice_timeframe(year: int, period: int, tz: tzinfo) -> TimeFrame:
    """The solstice-to-solstice frame: period 0 is Dec(year-1)→Jun(year), 1 is Jun→Dec(year).

    Each end is local midnight of the solstice's local date in *tz* (the
    grids use only the dates), so both frames of a year share their June day.

    Raises:
        ValueError: If *period* is not 0 or 1.
    """
    if period not in (0, 1):
        raise ValueError(f"period must be 0 or 1, got {period!r}.")

    def midnight(y: int, month: int) -> datetime:
        """Local midnight, in *tz*, of the local date of solstice ``(y, month)``."""
        return datetime.combine(solstice_date(y, month, tz), time(), tzinfo=tz)

    if period == 0:
        return TimeFrame(start=midnight(year - 1, 12), end=midnight(year, 6))
    return TimeFrame(start=midnight(year, 6), end=midnight(year, 12))


def half_year_on(day: date, tz: tzinfo) -> tuple[int, int]:
    """The ``(year, period)`` in progress on the local date *day* in *tz*.

    A solstice's own date starts the new half-year: on it, the dial to print
    is the one that begins there.
    """
    if day < solstice_date(day.year, 6, tz):
        return day.year, 0
    if day < solstice_date(day.year, 12, tz):
        return day.year, 1
    return day.year + 1, 0


def next_half_year(year: int, period: int) -> tuple[int, int]:
    """The half-year after ``(year, period)``: Jun→Dec follows Dec→Jun, then next year's Dec→Jun."""
    return (year, 1) if period == 0 else (year + 1, 0)


# --- JSON-roundtrip helpers --------------------------------------------------


def spec_to_dict(spec: SundialSpec) -> dict[str, Any]:
    """Convert *spec* to a JSON-ready dict (datetimes as ISO strings)."""
    data = asdict(spec)
    data["timeframe"]["start"] = spec.timeframe.start.isoformat()
    data["timeframe"]["end"] = spec.timeframe.end.isoformat()
    return data


def spec_from_dict(data: dict[str, Any]) -> SundialSpec:
    """Inverse of :func:`spec_to_dict`: rebuild the frozen subobjects and check every value.

    Missing optional keys take the dataclass defaults.

    Raises:
        ValueError: For any bad input, malformed or out of bounds.
    """
    try:
        loc = Location(**data["location"])
        tf = TimeFrame(
            start=datetime.fromisoformat(data["timeframe"]["start"]),
            end=datetime.fromisoformat(data["timeframe"]["end"]),
        )
        grid = GridConfig(**data.get("grid", {}))
        return SundialSpec(
            location=loc,
            timeframe=tf,
            plumb_length=data.get("plumb_length", 1.0),
            grid=grid,
            sundial_type=data.get("sundial_type", "accuratum"),
            year=data.get("year"),
            period=data.get("period"),
            orientation=data.get("orientation", DEFAULT_ORIENTATION),
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"malformed spec: {exc!r}") from exc


def spec_hash(spec: SundialSpec) -> str:
    """SHA-256 hex digest of *spec*'s canonical JSON.

    ``location.name`` is left out: it doesn't change the geometry, so
    renaming a place never invalidates a saved dataset. So is the default
    ``orientation`` (south up): the field came in 0.5.3 (issue #51), and a
    south-up spec keeps the hash it had before, so no saved project turns
    stale.
    """
    data = spec_to_dict(spec)
    data["location"].pop("name", None)
    if data["orientation"] == DEFAULT_ORIENTATION:
        del data["orientation"]
    blob = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
