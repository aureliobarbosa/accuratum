"""``build_plot`` — orchestrates the Spec → Plot pipeline.

Pure top of the core stack: given a :class:`SundialSpec`, generate the
time grids, project them through the sundial type's projection, attach
metadata, select and place the default labels, add the default title and
subtitle, and return a :class:`Plot`.

No I/O, no matplotlib. The renderer consumes the returned ``Plot``.
"""

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
from astropy import units as u
from astropy.coordinates.erfa_astrom import ErfaAstromInterpolator, erfa_astrom

from accuratum.core.astronomy import build_altaz_frame, get_sun_altaz
from accuratum.core.plot import Plot, Polyline, data_extent
from accuratum.core.spec import SundialSpec
from accuratum.core.timegrid import dayline_grid, hourline_grid
from accuratum.defaults.labels import (
    DEFAULT_LABEL_LANG,
    check_label_lang,
    select_dayline_labels,
    select_hourline_labels,
)
from accuratum.defaults.placement import place_labels
from accuratum.defaults.titles import default_subtitle, default_title
from accuratum.projections.accuratum import project as project_accuratum


def build_plot(spec: SundialSpec, label_lang: str = DEFAULT_LABEL_LANG) -> Plot:
    """Compute the day and hour lines of *spec* and lay out their default labels.

    Pure function (no I/O). The plumb stands at the origin and coordinates
    are in the unit of ``spec.plumb_length``.

    Args:
        spec: What to draw.
        label_lang: Language of the date labels, one of
            :data:`~accuratum.defaults.labels.LABEL_LANGUAGES`. It shapes the
            labels only, so it is not part of the spec.

    Returns:
        The day lines then the hour lines, their placed labels (suppressed
        ones ``hidden``), and the default title and subtitle.

    Raises:
        ValueError: If ``spec.sundial_type`` is not ``"accuratum"`` or
            *label_lang* is unknown (checked before the slow part), or if
            the sun never clears ``spec.grid.horizon_degrees`` in the
            timeframe.
    """
    if spec.sundial_type != "accuratum":
        raise ValueError(f"unsupported sundial_type: {spec.sundial_type!r}")
    check_label_lang(label_lang)  # before the slow part

    polylines = _polylines(spec, ASTROM_INTERPOLATION)
    extent = data_extent(polylines)

    dl_labels = select_dayline_labels(polylines, label_lang)
    hl_labels = select_hourline_labels(polylines, spec.grid.time_step_minutes)

    labels = place_labels(
        polylines,
        dl_labels,
        hl_labels,
        data_extent=extent,
        plumb_length=spec.plumb_length,
    )

    return Plot(
        polylines=polylines,
        labels=labels,
        plumb_xy=(0.0, 0.0),
        data_extent=extent,
        plumb_length=spec.plumb_length,
        title=default_title(spec),
        subtitle=default_subtitle(spec),
    )


# --- internals ---------------------------------------------------------------

# erfa computes the Earth's position and the precession-nutation matrix for
# every instant, and that is most of the run time. Interpolating them, and
# the sun's position (see get_sun_altaz), over a grid this coarse moves the
# drawing by ~1e-8 plumb lengths: the Earth's interpolation errors cancel
# between the two (alone, either moves it by ~4e-6).
ASTROM_INTERPOLATION = 1 * u.h


def _polylines(spec: SundialSpec, interpolation: u.Quantity | None) -> list[Polyline]:
    """The dial's day and hour lines, in that order.

    With *interpolation* (a time step), erfa's astrometry of the drawn
    points is interpolated on that grid; ``None`` computes it exactly at
    every point. Rows with no sun above the horizon cut are dropped, and a
    gap inside a row becomes a NaN (see :func:`_breaks`).

    Raises:
        ValueError: If no row has the sun above the cut: nothing to draw.
    """
    tz = ZoneInfo(spec.location.timezone)
    frame = build_altaz_frame(spec.location.lat, spec.location.lon)
    dl_grid = dayline_grid(spec.timeframe, spec.location, spec.grid)
    hl_grid = hourline_grid(spec.timeframe, spec.location, spec.grid)
    # One astropy call for every point: the per-call overhead is large, and
    # the interpolator shares its grid between neighbouring rows.
    rows = [row[~np.isnat(row)] for row in [*dl_grid, *hl_grid]]
    if not any(row.size for row in rows):
        raise ValueError(
            f"the sun never clears the {spec.grid.horizon_degrees:g}° horizon cut in this timeframe: nothing to draw."
        )
    astrom = erfa_astrom.set(ErfaAstromInterpolator(interpolation)) if interpolation is not None else nullcontext()
    with astrom:
        alt, az = get_sun_altaz(np.concatenate(rows), frame)
    xs, ys = project_accuratum(alt, az, spec.plumb_length, north_up=spec.orientation == "north_up")
    bounds = np.cumsum([row.size for row in rows])[:-1]
    breaks = [_breaks(row) for row in [*dl_grid, *hl_grid]]
    points = zip(rows, breaks, np.split(xs, bounds), np.split(ys, bounds), strict=True)

    polylines = []
    for i, (row, row_breaks, row_xs, row_ys) in enumerate(points):
        # Rows with no sun above the horizon cut (high-latitude winter days) are empty.
        if row.size == 0:
            continue
        row_xs = np.insert(row_xs, row_breaks, np.nan)
        row_ys = np.insert(row_ys, row_breaks, np.nan)
        if i < len(dl_grid):
            polylines.append(_dayline(row, row_xs, row_ys, tz))
        else:
            polylines.append(_hourline(row, row_xs, row_ys, tz))
    return polylines


def _breaks(row: np.ndarray) -> np.ndarray:
    """Where a run of NaT inside *row* was dropped, as positions in its kept samples.

    A NaN goes there, so the line stops instead of joining its two parts
    straight across the gap (issue #28).

    An hour line near sunrise or sunset can dip below the horizon cut for
    weeks in the middle of the frame and come back. Near the equator the
    equation of time moves sunset more than the declination does.
    """
    lit = np.flatnonzero(~np.isnat(row))
    return np.flatnonzero(np.diff(lit) > 1) + 1


def _dayline(valid: np.ndarray, xs: np.ndarray, ys: np.ndarray, tz: ZoneInfo) -> Polyline:
    """A day line, dated by the local civil date of its first lit instant in *valid*."""
    local = _utc_dt64_to_local_datetime(valid[0], tz)
    return Polyline(
        kind="dayline",
        xs=xs,
        ys=ys,
        metadata={"kind": "dayline", "date": local.strftime("%Y-%m-%d")},
    )


def _hourline(valid: np.ndarray, xs: np.ndarray, ys: np.ndarray, tz: ZoneInfo) -> Polyline:
    """An hour line, tagged with the standard-time hour nearest to its middle instant in *valid*."""
    local = _utc_dt64_to_standard_time(valid[valid.size // 2], tz)
    target_hour, minute_offset = _canonical_hour(local.hour, local.minute)
    return Polyline(
        kind="hourline",
        xs=xs,
        ys=ys,
        metadata={"kind": "hourline", "hour": target_hour, "minute_offset": minute_offset},
    )


def _utc_dt64_to_local_datetime(dt64: np.datetime64, tz: ZoneInfo) -> datetime:
    """The aware civil time in *tz* (DST included) of the UTC instant *dt64*."""
    utc_dt = dt64.astype("datetime64[s]").astype(datetime).replace(tzinfo=timezone.utc)
    return utc_dt.astimezone(tz)


def _utc_dt64_to_standard_time(dt64: np.datetime64, tz: ZoneInfo) -> datetime:
    """Local *standard* time (DST removed) of *dt64*.

    An hour line is one fixed UTC time of day across the frame, so it can
    carry only one clock reading; a DST switch mid-frame would otherwise
    label neighbouring lines with different clocks. Sundials read standard
    time.
    """
    local = _utc_dt64_to_local_datetime(dt64, tz)
    return local - (local.dst() or timedelta(0))


def _canonical_hour(hour: int, minute: int) -> tuple[int, int]:
    """Snap a clock reading to the nearest whole hour.

    Returns:
        ``(target_hour, signed_offset_min)``: 10:20 gives ``(10, 20)``,
        10:40 gives ``(11, -20)``; half past stays with the hour before.
    """
    if minute <= 30:
        return hour, minute
    return (hour + 1) % 24, minute - 60
