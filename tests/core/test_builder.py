from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from accuratum.core.builder import build_plot
from accuratum.core.spec import (
    MAX_LATITUDE,
    GridConfig,
    Location,
    SundialSpec,
    TimeFrame,
)

TZ_SP = ZoneInfo("America/Sao_Paulo")
PLANALTINA = Location(lat=-15.6006489, lon=-47.6580608, timezone="America/Sao_Paulo")
LONDON = Location(lat=51.5, lon=-0.13, timezone="Europe/London")

# Coarse grid for fast tests
FAST_GRID = GridConfig(
    dayline_day_step_days=30,
    line_points=20,
    hourline_day_step_days=30,
    time_step_minutes=120,
    horizon_degrees=10.0,
)
FAST_FRAME = TimeFrame(
    start=datetime(2025, 12, 21, tzinfo=TZ_SP),
    end=datetime(2026, 6, 21, tzinfo=TZ_SP),
)

LONDON_FRAME = TimeFrame(
    start=datetime(2026, 6, 21, tzinfo=ZoneInfo("Europe/London")),
    end=datetime(2026, 12, 21, tzinfo=ZoneInfo("Europe/London")),
)


@pytest.fixture(scope="module")
def plot():
    spec = SundialSpec(
        location=PLANALTINA,
        timeframe=FAST_FRAME,
        plumb_length=1.0,
        grid=FAST_GRID,
    )
    return build_plot(spec)


def test_plot_has_polylines_of_both_kinds(plot):
    kinds = {p.kind for p in plot.polylines}
    assert "dayline" in kinds
    assert "hourline" in kinds


def test_dayline_polylines_carry_date_metadata(plot):
    dl = [p for p in plot.polylines if p.kind == "dayline" and p.xs.size]
    assert dl
    for p in dl:
        assert p.metadata["kind"] == "dayline"
        assert isinstance(p.metadata["date"], str)
        # local-tz YYYY-MM-DD
        datetime.strptime(p.metadata["date"], "%Y-%m-%d")


def test_hourline_polylines_carry_hour_metadata(plot):
    hl = [p for p in plot.polylines if p.kind == "hourline" and p.xs.size]
    assert hl
    for p in hl:
        assert p.metadata["kind"] == "hourline"
        assert 0 <= p.metadata["hour"] < 24
        assert -30 <= p.metadata["minute_offset"] <= 30


def test_plot_produces_some_labels(plot):
    assert len(plot.labels) > 0
    kinds = {lbl.kind for lbl in plot.labels}
    assert "dayline" in kinds or "hourline" in kinds


def test_dayline_labels_are_day_month_format_without_leading_zeros_by_default(plot):
    # Issue #18: Portuguese is the default label language.
    dates = [lbl.text for lbl in plot.labels if lbl.kind == "dayline"]
    assert "21/12" in dates
    for text in dates:
        day, month = text.split("/")
        assert month == str(int(month)) and day == str(int(day))


def test_dayline_labels_follow_the_label_language():
    spec = SundialSpec(location=PLANALTINA, timeframe=FAST_FRAME, plumb_length=1.0, grid=FAST_GRID)
    plot = build_plot(spec, label_lang="en")
    dates = [lbl.text for lbl in plot.labels if lbl.kind == "dayline"]
    assert "Dec 21" in dates
    hours = [lbl.text for lbl in plot.labels if lbl.kind == "hourline"]
    assert hours and all(text.endswith("h") for text in hours)


def test_unknown_label_language_fails_before_computing():
    spec = SundialSpec(location=PLANALTINA, timeframe=FAST_FRAME, plumb_length=1.0, grid=FAST_GRID)
    with patch("accuratum.core.builder.dayline_grid", side_effect=AssertionError("computed")):
        with pytest.raises(ValueError, match="label_lang"):
            build_plot(spec, label_lang="de")


def test_hourline_labels_are_h_format_without_leading_zero(plot):
    for lbl in plot.labels:
        if lbl.kind == "hourline":
            assert lbl.text.endswith("h")
            hour = lbl.text[:-1]
            assert hour == str(int(hour))


def test_labels_carry_metadata_selectors(plot):
    for lbl in plot.labels:
        assert "kind" in lbl.selector
        if lbl.kind == "dayline":
            assert "date" in lbl.selector
        if lbl.kind == "hourline":
            assert "hour" in lbl.selector


def test_plot_has_the_default_title_and_subtitle(plot):
    assert plot.title == "15.60° S, 47.66° W"
    assert plot.subtitle == "2025-12-21 / 2026-06-21"


def test_plot_carries_the_plumb_length_for_the_scale_bars():
    spec = SundialSpec(location=PLANALTINA, timeframe=FAST_FRAME, plumb_length=0.3, grid=FAST_GRID)
    assert build_plot(spec).plumb_length == 0.3


def test_data_extent_is_positive(plot):
    assert plot.data_extent > 0


def test_polylines_have_finite_xy(plot):
    for p in plot.polylines:
        if p.xs.size:
            assert np.all(np.isfinite(p.xs))
            assert np.all(np.isfinite(p.ys))


def test_each_label_has_a_unique_selector(plot):
    keys = [tuple(sorted(lbl.selector.items())) for lbl in plot.labels]
    assert len(keys) == len(set(keys))


def test_unsupported_sundial_type_raises():
    spec = SundialSpec(
        location=PLANALTINA,
        timeframe=FAST_FRAME,
        grid=FAST_GRID,
        sundial_type="not-a-real-type",
    )
    with pytest.raises(ValueError):
        build_plot(spec)


# --- daylight saving time -----------------------------------------------------

TZ_LON = ZoneInfo("Europe/London")
EDINBURGH = Location(lat=55.95, lon=-3.19, timezone="Europe/London")


def test_standard_time_ignores_daylight_saving():
    from accuratum.core.builder import _utc_dt64_to_standard_time

    # 29 March 2026 is the switch to BST; both sides read the same standard hour.
    before = _utc_dt64_to_standard_time(np.datetime64("2026-03-25T14:04"), TZ_LON)
    after = _utc_dt64_to_standard_time(np.datetime64("2026-04-03T14:04"), TZ_LON)
    assert (before.hour, before.minute) == (after.hour, after.minute) == (14, 4)


def test_standard_time_keeps_zones_without_dst():
    from accuratum.core.builder import _utc_dt64_to_standard_time

    local = _utc_dt64_to_standard_time(np.datetime64("2026-01-15T15:00"), TZ_SP)
    assert local.hour == 12


def test_hour_lines_are_unique_and_consecutive_across_dst():
    spec = SundialSpec(
        location=EDINBURGH,
        timeframe=TimeFrame(start=datetime(2025, 12, 21, tzinfo=TZ_LON), end=datetime(2026, 6, 21, tzinfo=TZ_LON)),
        grid=GridConfig(
            dayline_day_step_days=30,
            line_points=20,
            hourline_day_step_days=7,
            time_step_minutes=20,
            horizon_degrees=10.0,
        ),
    )
    plot = build_plot(spec)
    hours = [lab.selector["hour"] for lab in plot.labels if lab.kind == "hourline" and lab.selector["end"] == "start"]
    assert len(hours) == len(set(hours))
    assert hours == list(range(hours[0], hours[0] + len(hours)))


@pytest.mark.parametrize("lat", [62.0, -62.0, MAX_LATITUDE, -MAX_LATITUDE])
@pytest.mark.parametrize("start, end", [((2025, 12, 21), (2026, 6, 21)), ((2026, 6, 21), (2026, 12, 21))])
def test_build_plot_at_the_edges_of_the_latitude_range(lat, start, end):
    """±62° (Ferraz station) and the range's edges have winter days with the
    sun below the 10° cut; past the edge, summer days never drop below it."""
    tz = ZoneInfo("UTC")
    spec = SundialSpec(
        location=Location(lat=lat, lon=-58.39, timezone="UTC"),
        timeframe=TimeFrame(start=datetime(*start, tzinfo=tz), end=datetime(*end, tzinfo=tz)),
        grid=GridConfig(dayline_day_step_days=7, line_points=20, hourline_day_step_days=7, time_step_minutes=60),
    )
    plot = build_plot(spec)
    assert {p.kind for p in plot.polylines} == {"dayline", "hourline"}
    for poly in plot.polylines:
        assert poly.xs.size > 0
        assert np.all(np.isfinite(poly.xs)) and np.all(np.isfinite(poly.ys))
    assert any(not label.hidden for label in plot.labels)
    selectors = [str(label.selector) for label in plot.labels]
    assert len(selectors) == len(set(selectors))


def test_frame_days_are_local_dates_east_of_greenwich():
    """21 Jun 00:00 in Sydney is still 20 Jun in UTC; the dial starts on the 21st."""
    tz = ZoneInfo("Australia/Sydney")
    spec = SundialSpec(
        location=Location(lat=-33.87, lon=151.21, timezone="Australia/Sydney"),
        timeframe=TimeFrame(start=datetime(2026, 6, 21, tzinfo=tz), end=datetime(2026, 12, 21, tzinfo=tz)),
        grid=FAST_GRID,
    )
    dates = [p.metadata["date"] for p in build_plot(spec).polylines if p.kind == "dayline"]
    assert dates[0] == "2026-06-21"


# --- hour lines on exact hours (issue #13) -------------------------------------

HOURLY_GRID = GridConfig(
    dayline_day_step_days=30, line_points=20, hourline_day_step_days=14, time_step_minutes=20, horizon_degrees=10.0
)


def test_new_york_jun_dec_has_one_line_and_one_label_pair_per_hour():
    """Rows anchored at the earliest sunrise sat at hh:50 and hh:10 in this
    frame, and both took the same ``Hh`` label and selector."""
    tz = ZoneInfo("America/New_York")
    spec = SundialSpec(
        location=Location(lat=40.71, lon=-74.01, timezone="America/New_York"),
        timeframe=TimeFrame(start=datetime(2026, 6, 21, tzinfo=tz), end=datetime(2026, 12, 21, tzinfo=tz)),
        grid=HOURLY_GRID,
    )
    plot = build_plot(spec)
    hourlines = [p for p in plot.polylines if p.kind == "hourline"]
    assert {p.metadata["minute_offset"] for p in hourlines} == {-20, 0, 20}
    hours = [lab.selector["hour"] for lab in plot.labels if lab.kind == "hourline"]
    assert sorted(hours) == sorted(2 * list(set(hours)))
    selectors = [str(lab.selector) for lab in plot.labels]
    assert len(selectors) == len(set(selectors))


@pytest.mark.parametrize(
    "lat, lon, tz_name", [(-43.53, 170.0, "Pacific/Auckland"), (-14.28, -170.0, "Pacific/Pago_Pago")]
)
def test_hour_lines_and_labels_exist_where_the_local_day_straddles_utc_midnight(lat, lon, tz_name):
    tz = ZoneInfo(tz_name)
    spec = SundialSpec(
        location=Location(lat=lat, lon=lon, timezone=tz_name),
        timeframe=TimeFrame(start=datetime(2025, 12, 21, tzinfo=tz), end=datetime(2026, 6, 21, tzinfo=tz)),
        grid=HOURLY_GRID,
    )
    plot = build_plot(spec)
    assert sum(p.kind == "hourline" for p in plot.polylines) > 20
    assert {p.metadata["minute_offset"] for p in plot.polylines if p.kind == "hourline"} == {-20, 0, 20}
    assert any(lab.kind == "hourline" and not lab.hidden for lab in plot.labels)


@pytest.mark.parametrize(
    "lat, lon, tz_name", [(-15.78, -47.92, "America/Sao_Paulo"), (10.49, -66.88, "America/Caracas")]
)
@pytest.mark.parametrize("start, end", [((2025, 12, 21), (2026, 6, 21)), ((2026, 6, 21), (2026, 12, 21))])
def test_tropical_dials_label_an_hour_between_9h_and_15h(lat, lon, tz_name, start, end):
    """The plumb-exclusion disk (12 % of the drawing) used to cover every
    mid-day line end in the tropics (issue #13)."""
    tz = ZoneInfo(tz_name)
    spec = SundialSpec(
        location=Location(lat=lat, lon=lon, timezone=tz_name),
        timeframe=TimeFrame(start=datetime(*start, tzinfo=tz), end=datetime(*end, tzinfo=tz)),
        grid=HOURLY_GRID,
    )
    shown = {lab.selector["hour"] for lab in build_plot(spec).labels if lab.kind == "hourline" and not lab.hidden}
    assert shown & set(range(10, 15))


@pytest.mark.parametrize(
    "lat, lon, tz_name, period",
    [(-15.78, -47.92, "America/Sao_Paulo", 1), (60.0, 10.0, "Europe/Oslo", 0), (0.0, 170.0, "Pacific/Tarawa", 1)],
)
def test_interpolated_astrometry_matches_the_exact_geometry(lat, lon, tz_name, period):
    """build_plot interpolates erfa's slow per-instant astrometry (Earth's
    position, precession-nutation) on a coarse time grid; the drawing must
    not move by more than 1e-5 plumb lengths."""
    from astropy import units as u

    from accuratum.core.builder import ASTROM_INTERPOLATION, _polylines
    from accuratum.core.spec import solstice_timeframe

    spec = SundialSpec(
        location=Location(lat=lat, lon=lon, timezone=tz_name),
        timeframe=solstice_timeframe(2026, period, ZoneInfo(tz_name)),
        grid=GridConfig(dayline_day_step_days=30, line_points=50, hourline_day_step_days=15, time_step_minutes=60),
    )
    assert ASTROM_INTERPOLATION >= 1 * u.h
    fast = _polylines(spec, ASTROM_INTERPOLATION)
    exact = _polylines(spec, None)
    assert [p.metadata for p in fast] == [p.metadata for p in exact]
    for f, e in zip(fast, exact, strict=True):
        assert np.max(np.hypot(f.xs - e.xs, f.ys - e.ys)) < 1e-5 * spec.plumb_length


# --- hour lines broken where the sun dips below the cut (issue #28) -------------


@pytest.mark.parametrize("lat, lon, tz_name", [(-8.84, 13.23, "Africa/Luanda"), (10.49, -66.88, "America/Caracas")])
def test_an_hour_line_breaks_where_the_sun_dips_below_the_cut_mid_frame(lat, lon, tz_name):
    """Near the equator, the hour line nearest sunset drops below the 10°
    cut for about two months in Jun → Dec, then comes back: the equation of
    time moves sunset back and forth more than the declination does. The
    drawing joined the two parts with a straight segment."""
    from accuratum.core.spec import solstice_timeframe
    from accuratum.core.timegrid import hourline_grid

    spec = SundialSpec(
        location=Location(lat=lat, lon=lon, timezone=tz_name),
        timeframe=solstice_timeframe(2026, 1, ZoneInfo(tz_name)),
        grid=GridConfig(dayline_day_step_days=30, line_points=20, hourline_day_step_days=7, time_step_minutes=20),
    )
    rows = [row for row in hourline_grid(spec.timeframe, spec.location, spec.grid) if (~np.isnat(row)).any()]
    hourlines = [p for p in build_plot(spec).polylines if p.kind == "hourline"]
    assert len(hourlines) == len(rows)

    gapped = 0
    for row, poly in zip(rows, hourlines, strict=True):
        lit = np.flatnonzero(~np.isnat(row))
        runs = 1 + int(np.count_nonzero(np.diff(lit) > 1))
        gapped += runs > 1
        # One NaN between runs: matplotlib lifts the pen there, and the ends stay finite for the labels.
        assert np.isnan(poly.xs).sum() == np.isnan(poly.ys).sum() == runs - 1
        assert np.isfinite(poly.xs).sum() == lit.size
        assert np.isfinite([poly.xs[0], poly.xs[-1], poly.ys[0], poly.ys[-1]]).all()
    assert gapped == 1


@pytest.mark.parametrize("minutes", [15, 30, 60, 180])
def test_labelled_hour_lines_sit_on_the_hour_for_each_spacing(minutes):
    """Issue #47: with any allowed spacing, an ``Hh`` label marks the line at exactly ``H:00``."""
    grid = GridConfig(dayline_day_step_days=30, line_points=20, hourline_day_step_days=30, time_step_minutes=minutes)
    plot = build_plot(SundialSpec(location=PLANALTINA, timeframe=FAST_FRAME, grid=grid))
    hourlines = [p for p in plot.polylines if p.kind == "hourline"]
    labelled = {label.text for label in plot.labels if label.kind == "hourline"}
    on_the_hour = {f"{p.metadata['hour']}h" for p in hourlines if p.metadata["minute_offset"] == 0}
    assert labelled == on_the_hour
    assert len(hourlines) == len({(p.metadata["hour"], p.metadata["minute_offset"]) for p in hourlines})


# --- north up (issue #51) ------------------------------------------------------
# North up is the south-up drawing turned 180° about the plumb. The label
# heuristic reads sides from the geometry (ADR-0006), so every label turns
# with it: same text, same hidden flag, opposite anchor and alignment.

FLIPPED = {"left": "right", "right": "left", "top": "bottom", "bottom": "top", "center": "center"}


@pytest.fixture(scope="module", params=[(PLANALTINA, FAST_FRAME), (LONDON, LONDON_FRAME)], ids=["planaltina", "london"])
def both_orientations(request):
    location, frame = request.param
    south = SundialSpec(location=location, timeframe=frame, grid=FAST_GRID)
    north = SundialSpec(location=location, timeframe=frame, grid=FAST_GRID, orientation="north_up")
    return build_plot(south), build_plot(north)


def test_north_up_lines_are_the_south_up_lines_turned_180_degrees(both_orientations):
    south, north = both_orientations
    assert len(north.polylines) == len(south.polylines)
    for s, n in zip(south.polylines, north.polylines, strict=True):
        assert n.metadata == s.metadata
        np.testing.assert_allclose(n.xs, -s.xs)
        np.testing.assert_allclose(n.ys, -s.ys)
    assert north.data_extent == pytest.approx(south.data_extent)
    assert north.plumb_xy == south.plumb_xy == (0.0, 0.0)


def _one_sample_line(plot, selector) -> bool:
    """Whether the label *selector* names a line of one sample, which has no direction."""
    key = {k: v for k, v in selector.items() if k != "end"}
    return any(p.xs.size == 1 and all(p.metadata.get(k) == v for k, v in key.items()) for p in plot.polylines)


def test_north_up_labels_turn_with_the_drawing(both_orientations):
    south, north = both_orientations
    assert len(north.labels) == len(south.labels)
    for s, n in zip(south.labels, north.labels, strict=True):
        assert (n.text, n.selector, n.hidden) == (s.text, s.selector, s.hidden)
        if _one_sample_line(south, s.selector):
            # A one-point line has no start or end side: its two labels go
            # below and above the point either way, so only the pair turns.
            continue
        assert (n.x, n.y) == pytest.approx((-s.x, -s.y), abs=1e-9)
        assert (n.ha, n.va) == (FLIPPED[s.ha], FLIPPED[s.va])


def test_north_up_keeps_the_title_and_subtitle(both_orientations):
    south, north = both_orientations
    assert (north.title, north.subtitle) == (south.title, south.subtitle)


# --- the horizon cut is a parameter (issue #40) -----------------------------------


@pytest.mark.parametrize("cut", [10.0, 20.0, 30.0])
def test_no_shadow_is_longer_than_the_horizon_cut_allows(cut):
    from dataclasses import replace

    spec = SundialSpec(location=LONDON, timeframe=LONDON_FRAME, grid=replace(FAST_GRID, horizon_degrees=cut))
    plot = build_plot(spec)
    radii = np.concatenate([np.hypot(p.xs, p.ys) for p in plot.polylines])
    radii = radii[np.isfinite(radii)]
    # The sunrise/sunset search and astropy's altitude differ by a few arcseconds.
    assert radii.max() <= 1.0 / np.tan(np.radians(cut)) * (1 + 1e-3)
    assert {p.kind for p in plot.polylines} == {"dayline", "hourline"}


def test_a_higher_cut_drops_more_winter_days_at_london():
    from dataclasses import replace

    def dates(cut):
        spec = SundialSpec(location=LONDON, timeframe=LONDON_FRAME, grid=replace(FAST_GRID, horizon_degrees=cut))
        return [p.metadata["date"] for p in build_plot(spec).polylines if p.kind == "dayline"]

    # Noon at the December solstice is 15° high in London: under a 20° cut.
    assert "2026-12-21" in dates(10.0)
    assert "2026-12-21" not in dates(20.0)


def test_a_frame_with_the_sun_always_under_the_cut_is_a_clear_error():
    """A hand-made polar-night frame leaves nothing to draw."""
    tz = ZoneInfo("UTC")
    spec = SundialSpec(
        location=Location(lat=70.0, lon=20.0, timezone="UTC"),
        timeframe=TimeFrame(start=datetime(2026, 12, 1, tzinfo=tz), end=datetime(2026, 12, 31, tzinfo=tz)),
        grid=FAST_GRID,
    )
    with pytest.raises(ValueError, match="10° horizon cut"):
        build_plot(spec)


@pytest.mark.parametrize("lat", [MAX_LATITUDE, -MAX_LATITUDE])
@pytest.mark.parametrize("start, end", [((2025, 12, 21), (2026, 6, 21)), ((2026, 6, 21), (2026, 12, 21))])
def test_the_highest_cut_still_draws_both_half_years_at_the_latitude_limit(lat, start, end):
    """At ±75° the summer-solstice sun peaks at 38.4°, so a 30° cut keeps weeks around it."""
    from dataclasses import replace

    tz = ZoneInfo("UTC")
    spec = SundialSpec(
        location=Location(lat=lat, lon=0.0, timezone="UTC"),
        timeframe=TimeFrame(start=datetime(*start, tzinfo=tz), end=datetime(*end, tzinfo=tz)),
        grid=replace(FAST_GRID, dayline_day_step_days=7, hourline_day_step_days=7, horizon_degrees=30.0),
    )
    plot = build_plot(spec)
    assert {p.kind for p in plot.polylines} == {"dayline", "hourline"}
