import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from accuratum.core.spec import (
    MAX_LATITUDE,
    ORIENTATIONS,
    TIME_STEP_MINUTES_CHOICES,
    GridConfig,
    Location,
    SundialSpec,
    TimeFrame,
    spec_from_dict,
    spec_hash,
    spec_to_dict,
)

TZ_SP = ZoneInfo("America/Sao_Paulo")


def _sample_spec() -> SundialSpec:
    return SundialSpec(
        location=Location(lat=-15.78, lon=-47.92, timezone="America/Sao_Paulo", name="Brasilia"),
        timeframe=TimeFrame(
            start=datetime(2025, 12, 21, tzinfo=TZ_SP),
            end=datetime(2026, 6, 21, tzinfo=TZ_SP),
        ),
        plumb_length=1.5,
        grid=GridConfig(dayline_day_step_days=7, time_step_minutes=20),
    )


def test_timeframe_rejects_naive_datetimes():
    naive = datetime(2026, 1, 1)
    with pytest.raises(ValueError):
        TimeFrame(start=naive, end=naive)


def test_spec_dict_roundtrip_preserves_all_fields():
    original = _sample_spec()
    data = spec_to_dict(original)
    restored = spec_from_dict(data)

    assert restored.location == original.location
    assert restored.timeframe == original.timeframe
    assert restored.plumb_length == original.plumb_length
    assert restored.grid == original.grid
    assert restored.sundial_type == original.sundial_type


def test_spec_json_roundtrip_via_dumps_loads():
    original = _sample_spec()
    blob = json.dumps(spec_to_dict(original))
    restored = spec_from_dict(json.loads(blob))
    assert restored.timeframe == original.timeframe
    assert restored.location == original.location


def test_timeframe_iso_strings_carry_timezone():
    spec = _sample_spec()
    data = spec_to_dict(spec)
    assert "-03:00" in data["timeframe"]["start"]
    assert "-03:00" in data["timeframe"]["end"]


def test_year_and_period_roundtrip():
    spec = _sample_spec()
    spec.year, spec.period = 2026, 0
    restored = spec_from_dict(spec_to_dict(spec))
    assert (restored.year, restored.period) == (2026, 0)


def test_spec_hash_ignores_location_name():
    a = _sample_spec()
    b = spec_from_dict(spec_to_dict(a))
    b.location = Location(lat=a.location.lat, lon=a.location.lon, timezone=a.location.timezone, name="Other")
    assert spec_hash(a) == spec_hash(b)


def test_spec_hash_changes_with_any_geometry_input():
    a = _sample_spec()
    b = spec_from_dict(spec_to_dict(a))
    b.plumb_length = 2.0
    c = spec_from_dict(spec_to_dict(a))
    c.grid = GridConfig(time_step_minutes=10)
    assert len({spec_hash(a), spec_hash(b), spec_hash(c)}) == 3


# --- orientation (issue #51) --------------------------------------------------

# _sample_spec()'s hash before the orientation field existed (0.5.2). A
# south-up spec must keep it, so no saved project turns stale.
SAMPLE_SPEC_HASH_0_5_2 = "5f97ec09d7184162d14d2225c2d4df0504321979b20cee96bdbda3adc37032c5"


def test_orientations_are_south_up_then_north_up():
    assert ORIENTATIONS == ("south_up", "north_up")
    assert _sample_spec().orientation == "south_up"


def test_south_up_spec_keeps_its_hash_from_before_the_orientation_field():
    assert spec_hash(_sample_spec()) == SAMPLE_SPEC_HASH_0_5_2


def test_spec_dict_without_orientation_loads_as_south_up_with_the_same_hash():
    data = spec_to_dict(_sample_spec())
    data.pop("orientation")
    restored = spec_from_dict(data)
    assert restored.orientation == "south_up"
    assert spec_hash(restored) == SAMPLE_SPEC_HASH_0_5_2


def test_orientation_is_written_and_round_trips():
    spec = _sample_spec()
    spec.orientation = "north_up"
    data = spec_to_dict(spec)
    assert data["orientation"] == "north_up"
    assert spec_from_dict(json.loads(json.dumps(data))).orientation == "north_up"


def test_north_up_changes_the_hash():
    spec = _sample_spec()
    spec.orientation = "north_up"
    assert spec_hash(spec) != SAMPLE_SPEC_HASH_0_5_2


@pytest.mark.parametrize("value", ["north", "NORTH_UP", "", None, 1])
def test_unknown_orientation_is_rejected(value):
    with pytest.raises(ValueError, match="orientation"):
        spec_from_dict(_dict_with("orientation", value))


@pytest.mark.parametrize("lat", [MAX_LATITUDE, -MAX_LATITUDE, 0.0])
def test_location_accepts_latitudes_in_range(lat):
    assert Location(lat=lat, lon=0.0, timezone="UTC").lat == lat


@pytest.mark.parametrize("lat", [MAX_LATITUDE + 0.01, -MAX_LATITUDE - 0.01, 90.0])
def test_location_rejects_latitudes_out_of_range(lat):
    with pytest.raises(ValueError, match=f"±{MAX_LATITUDE:g}°"):
        Location(lat=lat, lon=0.0, timezone="UTC")


# --- solstice timeframe ------------------------------------------------------


TZ_TOKYO = ZoneInfo("Asia/Tokyo")
TZ_LISBON = ZoneInfo("Europe/Lisbon")


def _frame(tz, start, end):
    return TimeFrame(start=datetime(*start, tzinfo=tz), end=datetime(*end, tzinfo=tz))


@pytest.mark.parametrize(
    "year, period, tz, frame",
    [
        # The 2025 December solstice is 21 Dec 15:03 UTC, the 2026 June one
        # 21 Jun 08:24 UTC and the December one 21 Dec 20:50 UTC.
        (2026, 0, TZ_SP, ((2025, 12, 21), (2026, 6, 21))),
        (2026, 1, TZ_SP, ((2026, 6, 21), (2026, 12, 21))),
        # In Tokyo (UTC+9) both December solstices fall on the 22nd.
        (2026, 0, TZ_TOKYO, ((2025, 12, 22), (2026, 6, 21))),
        (2026, 1, TZ_TOKYO, ((2026, 6, 21), (2026, 12, 22))),
        # 22 Dec 2027 02:42 UTC is still the 21st in Brasília, the 22nd in Lisbon.
        (2027, 1, TZ_SP, ((2027, 6, 21), (2027, 12, 21))),
        (2027, 1, TZ_LISBON, ((2027, 6, 21), (2027, 12, 22))),
    ],
)
def test_solstice_timeframe_runs_between_the_local_dates_of_the_exact_solstices(year, period, tz, frame):
    from accuratum.core.spec import solstice_timeframe

    assert solstice_timeframe(year, period, tz) == _frame(tz, *frame)


def test_solstice_timeframe_starts_and_ends_at_local_midnight():
    from accuratum.core.spec import solstice_timeframe

    frame = solstice_timeframe(2026, 1, TZ_TOKYO)
    for end in (frame.start, frame.end):
        assert end.tzinfo is TZ_TOKYO
        assert (end.hour, end.minute, end.second) == (0, 0, 0)


@pytest.mark.parametrize(
    "day, tz, expected",
    [
        (date(2026, 1, 5), TZ_SP, (2026, 0)),
        (date(2026, 6, 20), TZ_SP, (2026, 0)),
        (date(2026, 6, 21), TZ_SP, (2026, 1)),  # a solstice's date starts the new half-year
        (date(2026, 12, 20), TZ_SP, (2026, 1)),
        (date(2026, 12, 21), TZ_SP, (2027, 0)),
        (date(2026, 12, 21), TZ_TOKYO, (2026, 1)),  # Tokyo's solstice is on the 22nd
        (date(2026, 12, 22), TZ_TOKYO, (2027, 0)),
    ],
)
def test_half_year_on_a_local_date(day, tz, expected):
    from accuratum.core.spec import half_year_on

    assert half_year_on(day, tz) == expected


@pytest.mark.parametrize("current, following", [((2026, 0), (2026, 1)), ((2026, 1), (2027, 0))])
def test_next_half_year(current, following):
    from accuratum.core.spec import next_half_year

    assert next_half_year(*current) == following


def test_solstice_timeframe_rejects_an_unknown_period():
    from accuratum.core.spec import solstice_timeframe

    with pytest.raises(ValueError, match="period"):
        solstice_timeframe(2026, 2, TZ_SP)


# --- input validation --------------------------------------------------------
# Specs arrive from project files and, later, from web requests: reject
# anything that isn't a sane sundial, so one request can't exhaust a server.

NAN, INF = float("nan"), float("inf")


def _dict_with(path: str, value) -> dict:
    """``_sample_spec()`` as a dict, with the dotted *path* set to *value*."""
    data = spec_to_dict(_sample_spec())
    *parents, key = path.split(".")
    target = data
    for parent in parents:
        target = target[parent]
    target[key] = value
    return data


INVALID = [
    ("location.lat", NAN),
    ("location.lat", INF),
    ("location.lon", NAN),
    ("location.lon", 180.01),
    ("location.lon", -180.01),
    ("location.timezone", "Mars/Olympus_Mons"),
    ("location.timezone", "../../etc/passwd"),
    ("timeframe.end", "2025-12-20T00:00:00-03:00"),  # before the start
    ("timeframe.end", "2027-12-22T00:00:00-03:00"),  # longer than a year
    ("grid.line_points", 1),
    ("grid.line_points", 10_001),
    ("grid.line_points", 500.5),
    ("grid.line_points", True),
    ("grid.time_step_minutes", 0),
    ("grid.time_step_minutes", 241),
    ("grid.time_step_minutes", 45),  # doesn't divide the hour (issue #47)
    ("grid.dayline_day_step_days", 0),
    ("grid.dayline_day_step_days", 184),
    ("grid.hourline_day_step_days", 0),
    ("grid.hourline_day_step_days", 184),
    ("grid.horizon_degrees", NAN),
    ("grid.horizon_degrees", -1.0),
    ("grid.horizon_degrees", 0),
    ("grid.horizon_degrees", 9.9),  # 10° is the floor (issue #40)
    ("grid.horizon_degrees", 30.1),
    ("grid.horizon_degrees", 46.0),
    ("plumb_length", 0.0),
    ("plumb_length", -1.0),
    ("plumb_length", NAN),
    ("plumb_length", INF),
    ("year", 1900),
    ("year", 2101),
    ("year", 2026.0),
    ("period", 2),
]


@pytest.mark.parametrize("path, value", INVALID)
def test_spec_from_dict_rejects_invalid_inputs(path, value):
    with pytest.raises(ValueError, match=path.split(".")[-1]):
        spec_from_dict(_dict_with(path, value))


@pytest.mark.parametrize(
    "path, value",
    [
        ("location.lon", 180.0),
        ("location.lon", -180.0),
        ("grid.line_points", 2),
        ("grid.line_points", 10_000),
        ("grid.time_step_minutes", 240),
        ("grid.horizon_degrees", 10),
        ("grid.horizon_degrees", 30),
        ("grid.horizon_degrees", 22.5),
        ("plumb_length", 3),
        ("year", 1901),
        ("year", 2100),
        ("period", 1),
        ("period", None),
    ],
)
def test_spec_from_dict_accepts_inputs_at_the_bounds(path, value):
    spec_from_dict(_dict_with(path, value))


# Issue #47: an hour-line spacing that doesn't divide the hour puts the
# "Hh" label on a line off the hour (45 min: "10h" on the 09:45 line).
def test_hourline_spacings_divide_the_hour_or_are_whole_hours():
    assert all(60 % m == 0 or m % 60 == 0 for m in TIME_STEP_MINUTES_CHOICES)
    assert {15, 20, 30, 60} <= set(TIME_STEP_MINUTES_CHOICES)
    assert GridConfig().time_step_minutes in TIME_STEP_MINUTES_CHOICES


@pytest.mark.parametrize("minutes", TIME_STEP_MINUTES_CHOICES)
def test_every_allowed_hourline_spacing_is_accepted(minutes):
    assert GridConfig(time_step_minutes=minutes).time_step_minutes == minutes


@pytest.mark.parametrize("minutes", [7, 25, 45, 90, 150])
def test_hourline_spacing_off_the_hour_is_rejected(minutes):
    with pytest.raises(ValueError, match=rf"time_step_minutes must be one of 1, .*15, 20, 30, 60.*got {minutes}"):
        GridConfig(time_step_minutes=minutes)


def test_nan_latitude_is_rejected_when_built_directly():
    with pytest.raises(ValueError, match="lat"):
        Location(lat=NAN, lon=0.0, timezone="UTC")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("location"),
        lambda d: d["grid"].update(unknown_knob=1),
        lambda d: d["timeframe"].update(start=12345),
        lambda d: d.update(location="Brasilia"),
    ],
)
def test_spec_from_dict_reports_malformed_data_as_value_error(mutate):
    data = spec_to_dict(_sample_spec())
    mutate(data)
    with pytest.raises(ValueError, match="spec"):
        spec_from_dict(data)


# --- the horizon cut (issue #40) --------------------------------------------------


def test_the_horizon_cut_defaults_to_10_degrees_from_10_to_30():
    from accuratum.core.spec import HORIZON_DEGREES_RANGE

    assert GridConfig().horizon_degrees == 10.0
    assert HORIZON_DEGREES_RANGE == (10.0, 30.0)


def test_a_spec_without_a_horizon_cut_loads_as_10_degrees_with_the_same_hash():
    data = _dict_with("grid.horizon_degrees", 10.0)
    del data["grid"]["horizon_degrees"]
    spec = spec_from_dict(data)
    assert spec.grid.horizon_degrees == 10.0
    assert spec_hash(spec) == spec_hash(spec_from_dict(_dict_with("grid.horizon_degrees", 10.0)))


def test_a_higher_horizon_cut_changes_the_hash():
    assert spec_hash(spec_from_dict(_dict_with("grid.horizon_degrees", 20.0))) != spec_hash(
        spec_from_dict(_dict_with("grid.horizon_degrees", 10.0))
    )
