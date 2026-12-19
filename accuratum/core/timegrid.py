"""Time-grid builders — Spec-driven datetime64 arrays for daylines and hourlines.

These functions take :class:`SundialSpec` components (``TimeFrame``,
``Location``, ``GridConfig``) and return the 2-D ``datetime64`` grids that
the projection layer turns into shadow polylines.

Knowing about astronomy (rise/set times) is fine; knowing about projection
or rendering is not.
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

import numpy as np

from accuratum.core.astronomy import get_sunrises_and_sunsets, local_mean_midnights
from accuratum.core.spec import GridConfig, Location, TimeFrame


def _frame_days(timeframe: TimeFrame) -> tuple[np.datetime64, np.datetime64]:
    """First and last *local* dates of the frame, as ``datetime64[D]``.

    Each date stands for a local day starting at local mean midnight (see
    :func:`~accuratum.core.astronomy.local_mean_midnights`). UTC dates would
    start a frame a day early east of Greenwich (21 Jun 00:00 in Sydney is
    20 Jun in UTC).
    """
    return np.datetime64(timeframe.start.date(), "D"), np.datetime64(timeframe.end.date(), "D")


def _dayline_days(first: np.datetime64, last: np.datetime64, step: np.timedelta64) -> np.ndarray:
    """One dayline every *step* days from *first*, and always one on *last*.

    The frame's ends are solstices, whose curves bound the dial, but a
    half-year is rarely a whole number of steps (21 Jun → 21 Dec 2026 is
    183 days). A last gap under half a step moves the line before it to
    *last* instead of adding one: near a solstice, lines a day apart overlap.
    """
    days = np.arange(first, last + np.timedelta64(1, "D"), step)
    if days[-1] == last:
        return days
    if len(days) > 1 and 2 * (last - days[-1]) < step:
        days[-1] = last
        return days
    return np.append(days, last)


def dayline_grid(timeframe: TimeFrame, location: Location, grid: GridConfig) -> np.ndarray:
    """2-D UTC ``datetime64[s]`` grid (rows = days, cols = within-day samples).

    Rows are the dates from :func:`_dayline_days`. Each row spans that
    day's sun-up window bounded by ``grid.horizon_degrees``, sampled at
    ``grid.line_points`` evenly-spaced instants. A day when the sun never
    clears the cut is a row of ``NaT``.
    """
    days = _dayline_days(*_frame_days(timeframe), np.timedelta64(grid.dayline_day_step_days, "D"))

    rises, sets = get_sunrises_and_sunsets(days, location.lat, location.lon, horizon_deg=grid.horizon_degrees)
    alphas = np.linspace(0, 1, grid.line_points)
    rises_s = rises[:, None]
    spans_s = (sets - rises)[:, None]
    return rises_s + spans_s * alphas


def hourline_grid(timeframe: TimeFrame, location: Location, grid: GridConfig) -> np.ndarray:
    """2-D UTC ``datetime64[s]`` grid (rows = times-of-day, cols = days).

    Rows sit at whole multiples of ``grid.time_step_minutes`` after midnight
    in the location's *standard* time (DST removed, see
    :func:`_standard_utc_offset`), so with a step that divides 60 every whole
    hour has a row exactly on it. Rows span the frame's sun-up window, which
    is measured from local mean midnight so that it never straddles a day
    boundary.

    Out-of-window samples (before sunrise / after sunset on a given day,
    relative to ``grid.horizon_degrees``) are masked as ``NaT`` so callers
    can drop them per row. So are whole days when the sun stays below it.
    With no day above the cut, the grid has no rows.
    """
    first, last = _frame_days(timeframe)
    day_step = np.timedelta64(grid.hourline_day_step_days, "D")
    days = np.arange(first, last + np.timedelta64(1, "D"), day_step)

    rises, sets = get_sunrises_and_sunsets(days, location.lat, location.lon, horizon_deg=grid.horizon_degrees)
    rises = rises.reshape(1, -1)
    sets = sets.reshape(1, -1)
    midnights = local_mean_midnights(days, location.lon)

    # Minutes after local mean midnight. Days without sun above the cut are
    # NaT; they'd poison min/max.
    lit = ~np.isnat(rises.ravel())
    if not lit.any():
        return np.empty((0, days.size), dtype="datetime64[s]")
    sunrise_min = (rises.ravel()[lit] - midnights[lit]).astype("timedelta64[m]").astype(int) + 1
    sunset_min = (sets.ravel()[lit] - midnights[lit]).astype("timedelta64[m]").astype(int) - 1

    # Standard-time midnight, in minutes after local mean midnight, modulo the step.
    step = grid.time_step_minutes
    standard_midnight = days[0].astype("datetime64[s]") - _standard_utc_offset(timeframe, location.timezone)
    phase = int((standard_midnight - midnights[0]).astype("timedelta64[m]").astype(int)) % step
    start = int(sunrise_min.min())
    start += (phase - start) % step
    times = np.arange(start, int(sunset_min.max()) + 1, step).astype("timedelta64[m]")

    grid_times, grid_days = np.meshgrid(times, midnights, indexing="ij")
    raw = grid_days + grid_times

    mask = (rises <= raw) & (raw <= sets)
    return np.where(mask, raw, np.datetime64("NaT", "s")).astype("datetime64[s]")


def _standard_utc_offset(timeframe: TimeFrame, timezone: str) -> np.timedelta64:
    """The zone's standard UTC offset (``utcoffset − dst``) at mid-frame.

    An hour line is one UTC time of day across the frame, so it can follow
    only one clock; sundials read standard time (see ``_utc_dt64_to_standard_time``
    in :mod:`accuratum.core.builder`, which labels the lines the same way).
    """
    mid = timeframe.start + (timeframe.end - timeframe.start) / 2
    local = mid.astimezone(ZoneInfo(timezone))
    offset = local.utcoffset() - (local.dst() or timedelta(0))  # type: ignore[operator]
    return np.timedelta64(int(offset.total_seconds()), "s")
