import warnings
from datetime import datetime, timezone

import numpy as np
import pytest
from astropy.coordinates import AltAz
from astropy.time import Time
from erfa import ErfaWarning

from accuratum.core.astronomy import (
    build_altaz_frame,
    get_sun_altaz,
    get_sunrises_and_sunsets,
    silence_expected_warnings,
    solstice_instant,
    utc_time,
)

LAT = -15.6006489  # FUP Planaltina
LON = -47.6580608


def test_build_altaz_frame_pressure_is_zero():
    frame = build_altaz_frame(LAT, LON)
    assert isinstance(frame, AltAz)
    assert frame.pressure.value == 0


def test_get_sun_altaz_at_local_noon_is_above_horizon():
    # 2026-03-21 (equinox) at solar noon UTC -> sun should be high in the sky
    times = np.array(["2026-03-21T15:00:00"], dtype="datetime64[s]")
    frame = build_altaz_frame(LAT, LON)
    alt, az = get_sun_altaz(times, frame)
    assert alt.shape == (1,)
    assert az.shape == (1,)
    assert alt[0] > 30.0  # comfortably above horizon at -15° lat


@pytest.mark.parametrize("unit", ["s", "ms"])
def test_utc_time_matches_astropys_own_datetime64_parsing(unit):
    """utc_time builds astropy Times from numbers instead of strings, but
    must land on the same instants, also on a leap-second day (2016-12-31
    had 86401 s, which plain Unix seconds would smear)."""
    times = np.array(
        [
            "1972-06-30T23:59:59",
            "2016-12-31T12:00:00.250",
            "2016-12-31T23:59:59",
            "2017-01-01T00:00:00",
            "2026-06-21T08:24:00.999",
            "2027-12-31T23:59:59.5",
        ],
        dtype=f"datetime64[{unit}]",
    )
    fast, exact = utc_time(times), Time(times, scale="utc")
    assert fast.scale == "utc"
    assert np.all(fast.jd1 + fast.jd2 == exact.jd1 + exact.jd2)
    assert np.all(np.abs((fast - exact).sec) < 1e-6)


def test_the_sun_is_interpolated_with_the_astrometry(mocker):
    """Under an ErfaAstromInterpolator, get_sun runs only on the grid's
    hours, and the sun lands within 0.01 arcsecond of the exact one."""
    import astropy.units as u
    from astropy.coordinates.erfa_astrom import ErfaAstromInterpolator, erfa_astrom

    from accuratum.core import astronomy

    times = np.arange(np.datetime64("2026-06-21T10:00"), np.datetime64("2026-06-21T20:00"), np.timedelta64(1, "m"))
    frame = build_altaz_frame(LAT, LON)
    exact_alt, exact_az = get_sun_altaz(times, frame)
    spy = mocker.spy(astronomy, "get_sun")
    with erfa_astrom.set(ErfaAstromInterpolator(1 * u.h)):
        alt, az = get_sun_altaz(times, frame)
    assert spy.call_args.args[0].size <= 11
    assert np.max(np.abs(alt - exact_alt)) * 3600 < 0.01
    assert np.max(np.abs(az - exact_az)) * 3600 < 0.01


@pytest.fixture(scope="module")
def sun_times():
    dates = np.array(["2026-06-21", "2026-09-21", "2026-12-21"], dtype="datetime64[D]")
    return get_sunrises_and_sunsets(dates, lat=LAT, lon=LON)


def test_get_sunrises_and_sunsets_shape_and_dtype(sun_times):
    rises, sets = sun_times
    assert rises.shape == (3,)
    assert sets.shape == (3,)
    assert rises.dtype == np.dtype("datetime64[s]")
    assert sets.dtype == np.dtype("datetime64[s]")


def test_sunsets_after_sunrises(sun_times):
    rises, sets = sun_times
    assert np.all(sets.astype(np.int64) > rises.astype(np.int64))


def test_horizon_shifts_rise_and_set():
    dates = np.array(["2026-06-21", "2026-09-21", "2026-12-21"], dtype="datetime64[D]")
    rises_0, sets_0 = get_sunrises_and_sunsets(dates, lat=LAT, lon=LON, horizon_deg=0.0)
    rises_10, sets_10 = get_sunrises_and_sunsets(dates, lat=LAT, lon=LON, horizon_deg=10.0)
    assert np.all(rises_10.astype(np.int64) > rises_0.astype(np.int64))
    assert np.all(sets_10.astype(np.int64) < sets_0.astype(np.int64))


def test_days_without_the_sun_above_the_horizon_are_nat():
    # At 62° N the winter-solstice noon altitude is ~4.6°, below a 10° cut.
    dates = np.array(["2026-11-01", "2026-12-21"], dtype="datetime64[D]")
    rises, sets = get_sunrises_and_sunsets(dates, lat=62.0, lon=-47.92, horizon_deg=10.0)
    assert rises.dtype == np.dtype("datetime64[s]")
    assert list(np.isnat(rises)) == [False, True]
    assert list(np.isnat(sets)) == [False, True]
    assert sets[0] > rises[0]


RISE_SET_PLACES = [(0.0, 0.0), (-15.78, -47.92), (45.0, 170.0), (-45.0, -170.0), (65.0, 10.0), (-75.0, 120.0)]


@pytest.mark.parametrize("lat, lon", RISE_SET_PLACES)
@pytest.mark.parametrize("horizon_deg", [0.0, 10.0])
def test_the_sun_crosses_the_cut_at_each_rise_and_set(lat, lon, horizon_deg):
    """Within a second of each instant the sun crosses *horizon_deg*:
    upwards at sunrise, downwards at sunset."""
    dates = np.arange(np.datetime64("2026-01-01"), np.datetime64("2027-01-01"), np.timedelta64(9, "D"))
    rises, sets = get_sunrises_and_sunsets(dates, lat, lon, horizon_deg)
    lit = ~np.isnat(rises)
    assert lit.sum() > len(dates) // 3  # 75° S has polar days and nights
    assert np.array_equal(lit, ~np.isnat(sets))
    frame = build_altaz_frame(lat, lon)
    second = np.timedelta64(1, "s")
    for instants, sign in [(rises[lit], 1), (sets[lit], -1)]:
        before, _ = get_sun_altaz(instants - second, frame)
        after, _ = get_sun_altaz(instants + second, frame)
        assert np.all(sign * (before - horizon_deg) < 0)
        assert np.all(sign * (after - horizon_deg) > 0)


def test_days_when_the_sun_never_rises_or_never_sets_are_nat():
    """At 70° N the December sun stays below a 10° cut; at 75° N the June
    sun never sets below the horizon. Neither day has a sunrise and a
    sunset in it."""
    december = np.array(["2026-12-21"], dtype="datetime64[D]")
    june = np.array(["2026-06-21"], dtype="datetime64[D]")
    for dates, lat, horizon_deg in [(december, 70.0, 10.0), (june, 75.0, 0.0)]:
        rises, sets = get_sunrises_and_sunsets(dates, lat, 10.0, horizon_deg)
        assert np.isnat(rises[0]) and np.isnat(sets[0])


@pytest.mark.parametrize("lon", [-170.0, 170.0])
def test_rise_and_set_fall_on_the_local_day(lon):
    """The search starts at local mean midnight, so rise and set are the
    same local day's, whatever the longitude."""
    dates = np.array(["2026-03-21"], dtype="datetime64[D]")
    rises, sets = get_sunrises_and_sunsets(dates, lat=0.0, lon=lon)
    local_midnight = dates.astype("datetime64[s]") - np.timedelta64(round(lon * 4), "m")
    hours_after = (rises - local_midnight).astype("timedelta64[m]").astype(int) / 60
    assert 5 < hours_after[0] < 7
    assert 11 < (sets - rises).astype("timedelta64[m]").astype(int)[0] / 60 < 13


# USNO's solstices (aa.usno.navy.mil/api/seasons, UT rounded to the minute),
# fetched 2026-12-04. In 2100, UT depends on a predicted ΔT (TT - UT): astropy
# keeps today's leap seconds, USNO assumes the Earth slows more, so allow 90 s.
USNO_SOLSTICES = [
    ((1901, 6), datetime(1901, 6, 22, 3, 28), 60),
    ((1901, 12), datetime(1901, 12, 22, 12, 36), 60),
    ((2000, 6), datetime(2000, 6, 21, 1, 48), 60),
    ((2000, 12), datetime(2000, 12, 21, 13, 37), 60),
    ((2026, 6), datetime(2026, 6, 21, 8, 24), 60),
    ((2026, 12), datetime(2026, 12, 21, 20, 50), 60),
    ((2027, 12), datetime(2027, 12, 22, 2, 42), 60),
    ((2100, 6), datetime(2100, 6, 21, 5, 33), 90),
    ((2100, 12), datetime(2100, 12, 21, 19, 52), 90),
]


@pytest.mark.parametrize("year_month, usno, tolerance_s", USNO_SOLSTICES)
def test_solstice_instants_match_usno(year_month, usno, tolerance_s):
    instant = solstice_instant(*year_month)
    assert instant.tzinfo is not None
    assert abs((instant - usno.replace(tzinfo=timezone.utc)).total_seconds()) <= tolerance_s


def test_solstice_instant_rejects_other_months():
    with pytest.raises(ValueError, match="month"):
        solstice_instant(2026, 3)


def test_sun_positions_need_no_download(tmp_path):
    # A new server instance has an empty cache and must not fetch IERS or
    # leap-second tables at run time: it uses the ones bundled with astropy.
    import os
    import subprocess
    import sys

    script = """
import socket, warnings

def offline(*args, **kwargs):
    raise OSError("network access attempted")

socket.socket.connect = offline
socket.create_connection = offline
warnings.simplefilter("error")  # a failed download only warns

import numpy as np
from accuratum.core.astronomy import (
    build_altaz_frame,
    get_sun_altaz,
    get_sunrises_and_sunsets,
    solstice_instant,
    utc_time,
)

times = np.array(["2026-03-21T15:00:00"], dtype="datetime64[s]")
get_sun_altaz(times, build_altaz_frame(-15.6, -47.66))
get_sunrises_and_sunsets(np.array(["2026-03-21"], dtype="datetime64[D]"), -15.6, -47.66)
solstice_instant(2026, 12)
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
    env["HOME"] = str(tmp_path)  # astropy's cache lives in ~/.astropy
    result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[-2000:]


# Years at both ends of the spec's range: 1901 is before UTC (1960) and the
# IERS tables, 2100 is past the leap-second table, the IERS tables and
# epv00's range. astropy warns about each, and none matters on a sundial.
FAR_YEARS = [1901, 2100]


@pytest.mark.parametrize("year", FAR_YEARS)
def test_far_years_raise_none_of_the_expected_warnings(year):
    times = np.array([f"{year}-06-21T15:00:00", f"{year}-12-21T15:00:00"], dtype="datetime64[s]")
    dates = np.array([f"{year}-06-21", f"{year}-12-21"], dtype="datetime64[D]")
    solstice_instant.cache_clear()  # cached: a warning would only show on the first call
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        solstice_instant(year, 6)
        solstice_instant(year, 12)
        get_sun_altaz(times, build_altaz_frame(LAT, LON))
        get_sunrises_and_sunsets(dates, LAT, LON, horizon_deg=10.0)
        utc_time(times)


def test_expected_warnings_are_silenced_by_message_only():
    with silence_expected_warnings():
        warnings.warn('ERFA function "taiutc" yielded 1 of "dubious year (Note 4)"', ErfaWarning)
        with pytest.warns(ErfaWarning, match="something else"):
            warnings.warn('ERFA function "taiutc" yielded 1 of "something else"', ErfaWarning)
        with pytest.warns(UserWarning, match="dubious year"):
            warnings.warn("dubious year", UserWarning)
