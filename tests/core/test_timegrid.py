from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from accuratum.core.spec import GridConfig, Location, TimeFrame
from accuratum.core.timegrid import dayline_grid, hourline_grid

TZ_SP = ZoneInfo("America/Sao_Paulo")
PLANALTINA = Location(lat=-15.6006489, lon=-47.6580608, timezone="America/Sao_Paulo")
TIMEFRAME = TimeFrame(
    start=datetime(2025, 12, 21, tzinfo=TZ_SP),
    end=datetime(2026, 6, 21, tzinfo=TZ_SP),
)
# Coarse grid for fast tests
FAST_GRID = GridConfig(
    dayline_day_step_days=30,
    line_points=20,
    hourline_day_step_days=30,
    time_step_minutes=120,
    horizon_degrees=10.0,
)


def test_dayline_grid_shape_and_dtype():
    grid = dayline_grid(TIMEFRAME, PLANALTINA, FAST_GRID)
    assert grid.dtype == np.dtype("datetime64[s]")
    assert grid.shape[1] == FAST_GRID.line_points
    assert grid.shape[0] > 0


def test_dayline_grid_rows_are_strictly_increasing():
    grid = dayline_grid(TIMEFRAME, PLANALTINA, FAST_GRID)
    diffs = np.diff(grid.astype(np.int64), axis=1)
    assert np.all(diffs > 0)


def test_hourline_grid_shape_and_dtype():
    grid = hourline_grid(TIMEFRAME, PLANALTINA, FAST_GRID)
    assert grid.dtype == np.dtype("datetime64[s]")
    assert grid.shape[0] > 0
    assert grid.shape[1] > 0


def test_hourline_grid_masks_out_of_window_with_nat():
    grid = hourline_grid(TIMEFRAME, PLANALTINA, FAST_GRID)
    assert np.isnat(grid).any()


# 62° S in its winter: some days never have the sun above the 10° cut.
FERRAZ = Location(lat=-62.08, lon=-58.39, timezone="America/Punta_Arenas")
WINTER_FRAME = TimeFrame(
    start=datetime(2026, 4, 21, tzinfo=TZ_SP),
    end=datetime(2026, 7, 21, tzinfo=TZ_SP),
)
WEEKLY_GRID = GridConfig(
    dayline_day_step_days=7,
    line_points=20,
    hourline_day_step_days=7,
    time_step_minutes=60,
    horizon_degrees=10.0,
)


def test_dayline_grid_rows_without_sun_are_all_nat():
    grid = dayline_grid(WINTER_FRAME, FERRAZ, WEEKLY_GRID)
    dark = np.isnat(grid).all(axis=1)
    assert dark.any() and not dark.all()
    assert not np.isnat(grid[~dark]).any()


def test_hourline_grid_skips_days_without_sun():
    grid = hourline_grid(WINTER_FRAME, FERRAZ, WEEKLY_GRID)
    assert grid.shape[0] > 0
    assert (~np.isnat(grid)).any()


def test_hourline_grid_has_no_rows_when_the_sun_never_clears_the_cut():
    # Issue #40: a frame in the polar night, or under a high cut, has no hour to draw.
    utc = ZoneInfo("UTC")
    polar_night = TimeFrame(start=datetime(2026, 12, 1, tzinfo=utc), end=datetime(2026, 12, 31, tzinfo=utc))
    grid = hourline_grid(polar_night, Location(lat=70.0, lon=20.0, timezone="UTC"), WEEKLY_GRID)
    assert grid.dtype == np.dtype("datetime64[s]")
    assert grid.shape[0] == 0


@pytest.mark.parametrize("lon", [-170.0, -120.0, 120.0, 170.0])
def test_hourline_grid_where_the_local_day_straddles_utc_midnight(lon):
    """Sunsets after 00 UTC used to wrap to the next date and empty the grid."""
    greenwich = hourline_grid(TIMEFRAME, Location(lat=0.0, lon=0.0, timezone="UTC"), WEEKLY_GRID)
    grid = hourline_grid(TIMEFRAME, Location(lat=0.0, lon=lon, timezone="UTC"), WEEKLY_GRID)
    lit = (~np.isnat(grid)).sum()
    # Rows snap to whole hours, so their phase against the sun differs from
    # Greenwich's: each day may gain or lose one sample, no more.
    assert abs(lit - (~np.isnat(greenwich)).sum()) <= grid.shape[1]
    # No row repeats another's time of day, i.e. the window spans under a day.
    assert grid.shape[0] * WEEKLY_GRID.time_step_minutes < 24 * 60


# Hour-line rows sit on whole standard-time hours (issue #13). Anchoring them
# at the earliest sunrise left every labelled line up to ±10 min off its hour,
# and twin rows (hh:50 and hh:10) both took the label in some frames.
SNAP_GRID = GridConfig(
    dayline_day_step_days=30,
    line_points=20,
    hourline_day_step_days=30,
    time_step_minutes=20,
    horizon_degrees=10.0,
)


def _standard_minutes_of_day(grid: np.ndarray, tz_name: str, when: datetime) -> np.ndarray:
    """Minutes after standard-time midnight of every lit sample in *grid*."""
    local = when.astimezone(ZoneInfo(tz_name))
    std_offset = local.utcoffset() - local.dst()
    lit = grid[~np.isnat(grid)]
    std = lit + np.timedelta64(int(std_offset.total_seconds()), "s")
    return ((std - std.astype("datetime64[D]")).astype("timedelta64[s]").astype(int)) / 60


@pytest.mark.parametrize(
    "lat, lon, tz_name",
    [
        (-15.78, -47.92, "America/Sao_Paulo"),  # Brasília: no DST
        (40.71, -74.01, "America/New_York"),  # DST in the northern summer
        (28.61, 77.21, "Asia/Kolkata"),  # half-hour standard offset
        (-43.53, 170.0, "Pacific/Auckland"),  # local day straddles 00 UTC, DST in the southern summer
        (-14.28, -170.0, "Pacific/Pago_Pago"),
    ],
)
@pytest.mark.parametrize("start, end", [((2025, 12, 21), (2026, 6, 21)), ((2026, 6, 21), (2026, 12, 21))])
def test_hourline_rows_sit_on_whole_standard_time_hours(lat, lon, tz_name, start, end):
    tz = ZoneInfo(tz_name)
    frame = TimeFrame(start=datetime(*start, tzinfo=tz), end=datetime(*end, tzinfo=tz))
    grid = hourline_grid(frame, Location(lat=lat, lon=lon, timezone=tz_name), SNAP_GRID)
    minutes = _standard_minutes_of_day(grid, tz_name, frame.start)
    assert minutes.size
    assert np.all(minutes % SNAP_GRID.time_step_minutes == 0)
    # Each row keeps one standard time of day across the whole frame.
    for row in grid:
        lit = row[~np.isnat(row)]
        if lit.size:
            assert np.unique(_standard_minutes_of_day(lit, tz_name, frame.start)).size == 1


def _local_days(grid: np.ndarray) -> np.ndarray:
    """Each dayline's local date in Planaltina (UTC-3): that of its sunrise."""
    return (grid[:, 0] - np.timedelta64(3, "h")).astype("datetime64[D]")


@pytest.mark.parametrize("days", [181, 182, 183, 184, 186])
def test_the_daylines_run_from_the_frame_start_to_its_end(days):
    """The solstice curves bound the dial, so the last one is drawn even when
    the frame isn't a whole number of weeks (21 Jun → 21 Dec 2026 is 183 days)."""
    start = datetime(2026, 6, 21, tzinfo=TZ_SP)
    frame = TimeFrame(start=start, end=start + timedelta(days=days))
    lines = _local_days(dayline_grid(frame, PLANALTINA, WEEKLY_GRID))
    assert lines[0] == np.datetime64("2026-06-21")
    assert lines[-1] == np.datetime64((start + timedelta(days=days)).date())
    # No line crowds the next: lines a day apart would overlap near a solstice.
    gaps = np.diff(lines).astype(int)
    assert gaps.min() * 2 >= WEEKLY_GRID.dayline_day_step_days
    assert gaps.max() * 2 <= 3 * WEEKLY_GRID.dayline_day_step_days


def test_hourline_grid_raises_no_numpy_deprecation_warning():
    # numpy 2.5 deprecates the generic-unit NaT; it will become an error.
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        hourline_grid(TIMEFRAME, PLANALTINA, FAST_GRID)
