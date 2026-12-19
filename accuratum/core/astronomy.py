"""Solar geometry — Sun position, sunrise/sunset and solstice queries.

This is the bottom of the core stack. It knows about astropy,
but nothing about sundial types, grids, or rendering.
"""

import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import numpy as np
from astropy.coordinates import (
    GCRS,
    AltAz,
    CartesianRepresentation,
    EarthLocation,
    GeocentricTrueEcliptic,
    HADec,
    SkyCoord,
    get_sun,
)
from astropy.coordinates.erfa_astrom import ErfaAstrom, ErfaAstromInterpolator, erfa_astrom
from astropy.time import Time
from astropy.units import day, deg
from astropy.utils import iers
from astropy.utils.exceptions import AstropyWarning
from erfa import ErfaWarning

# Use the IERS and leap-second tables bundled with astropy (astropy-iers-data,
# pinned by uv.lock) instead of downloading fresh ones at run time. A server
# instance then needs no network, no writable home and no IERS server. The
# cost is up to ~0.9 s of UT1-UTC error, invisible on a sundial.
iers.conf.auto_download = False
iers.conf.auto_max_age = None

# The warnings astropy gives for years the spec allows (1901-2100), none of
# which matters on a sundial: (category, regex matched at the message's start).
EXPECTED_WARNINGS = (
    # Before 1960 (no UTC yet) or past the leap-second table: the count of
    # leap seconds is taken as constant, an error of seconds at most.
    (ErfaWarning, r'ERFA function "\w+" yielded \d+ of "dubious year'),
    # 2100 is at the edge of the Earth ephemeris' range (J2000 ± 100 years).
    (ErfaWarning, r'ERFA function "epv00" yielded \d+ of "warning: date outside'),
    # Before or past the bundled IERS tables: mean polar motion is used, at
    # most 0.06 mm of shadow with a 1 m plumb.
    (AstropyWarning, r"Tried to get polar motions for times (before|after) IERS data is valid"),
)


@contextmanager
def silence_expected_warnings() -> Iterator[None]:
    """Hide the :data:`EXPECTED_WARNINGS` inside the block; every other warning shows.

    Each filter matches a category *and* a message, so a new warning from
    astropy or erfa still reaches the user. Also usable as a decorator.
    The public functions of this module run under it: the CLI printed a
    screenful of "dubious year" for any year past the leap-second table.

    ``warnings.catch_warnings`` swaps the process-wide filters, so threads
    that enter it at once may leak or lose one of these filters. Both are
    harmless: the filters only hide warnings that don't matter.
    """
    with warnings.catch_warnings():
        for category, message in EXPECTED_WARNINGS:
            warnings.filterwarnings("ignore", message=message, category=category)
        yield


# The sun's apparent ecliptic longitude at each solstice, and its mean motion.
SOLSTICE_LONGITUDES = {6: 90.0, 12: 270.0}
MEAN_SUN_DEG_PER_DAY = 360 / 365.2422

SOLAR_DAY_S = 86400
# Newton steps for sunrise and sunset. The analytic first guess is seconds
# to a minute off (up to ~13 min on days next to a polar day), and each step
# cuts the error ~100-fold: two steps at mid-latitudes, five at 75°.
RISE_SET_MAX_STEPS = 8
RISE_SET_TOLERANCE_S = 0.05


def build_altaz_frame(lat: float, lon: float) -> AltAz:
    """Local AltAz frame at *(lat, lon)*. Pressure = 0 skips refraction."""
    location = EarthLocation(lat=lat * deg, lon=lon * deg)
    return AltAz(location=location, pressure=0)


@silence_expected_warnings()
def utc_time(times: np.ndarray) -> Time:
    """``Time(times, scale="utc")`` for a ``datetime64`` array, without strings.

    astropy turns ``datetime64`` into ISO strings and parses them back, a
    third of a second per 20k instants. Calendar fields go through the same
    erfa routine (``dtf2d``) without the round trip, so leap-second days
    stay exact (Unix seconds would spread the extra second over the day).
    """
    days = times.astype("datetime64[D]")
    months = days.astype("datetime64[M]")
    seconds = (times - days) / np.timedelta64(1, "s")
    hours, seconds = np.divmod(seconds, 3600)
    minutes, seconds = np.divmod(seconds, 60)
    fields = {
        "year": months.astype("datetime64[Y]").astype(int) + 1970,
        "month": months.astype(int) % 12 + 1,
        "day": (days - months).astype(int) + 1,
        "hour": hours.astype(int),
        "minute": minutes.astype(int),
        "second": seconds,
    }
    return Time(fields, format="ymdhms", scale="utc")


@silence_expected_warnings()
def get_sun_altaz(times: np.ndarray, frame: AltAz) -> tuple[np.ndarray, np.ndarray]:
    """Solar ``(alt_deg, az_deg)`` for each UTC ``datetime64`` in *times*.

    Azimuth is astropy's: degrees east of north. No refraction if *frame*
    comes from :func:`build_altaz_frame`.

    Under an ``ErfaAstromInterpolator`` (see :mod:`astropy.coordinates.erfa_astrom`)
    the sun's geocentric position is interpolated on the same time grid.
    """
    obstime = utc_time(times)
    astrom = erfa_astrom.get()
    if isinstance(astrom, ErfaAstromInterpolator):
        sun = _interpolated_sun(obstime, astrom.mjd_resolution)
    else:
        sun = get_sun(obstime)
    sun = sun.transform_to(frame)
    return sun.alt.value, sun.az.value  # type: ignore[return-value]


def _interpolated_sun(obstime: Time, step_days: float) -> SkyCoord:
    """``get_sun(obstime)``, interpolated linearly between multiples of *step_days*.

    The sun is computed exactly only at the multiples of *step_days* (in
    days, on the MJD scale) either side of each instant.

    get_sun runs erfa's Earth ephemeris (``epv00``) and a TDB conversion per
    instant. Over an hour the sun's geocentric position bends from a
    straight line by ~10 km in 1.5e8 km, under 0.02 arcsecond.
    """
    mjd = obstime.mjd
    scaled = mjd / step_days
    support = np.unique(np.concatenate([np.floor(scaled), np.ceil(scaled)])) * step_days
    xyz = get_sun(Time(support, format="mjd", scale=obstime.scale)).cartesian.xyz
    x, y, z = (np.interp(mjd, support, axis) for axis in xyz.value)
    return SkyCoord(CartesianRepresentation(x, y, z, unit=xyz.unit), frame=GCRS(obstime=obstime))


def local_mean_midnights(dates: np.ndarray, lon: float) -> np.ndarray:
    """Local mean midnight of each date, as UTC ``datetime64[s]``.

    That is 00 UTC shifted by the longitude (4 min per degree, rounded to
    the minute). Anchoring days at 00 UTC instead splits the local day in
    two wherever it straddles 00 UTC (the Americas' west, Asia, Oceania).
    """
    return dates.astype("datetime64[D]").astype("datetime64[s]") - np.timedelta64(round(lon * 4), "m")


@silence_expected_warnings()
def get_sunrises_and_sunsets(
    dates: np.ndarray,
    lat: float,
    lon: float,
    horizon_deg: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """``(sunrises, sunsets)`` as ``datetime64[s]`` arrays for each date in *dates*.

    *dates* is an array of ``datetime64`` (any time-of-day component is
    ignored). Each date is the local day that starts at its local mean
    midnight (see :func:`local_mean_midnights`), so rise and set belong to
    the same local day at any longitude. *horizon_deg* is the altitude in
    degrees that defines rise/set; ``0`` is the geometric horizon. Days
    when the sun never climbs above it (high-latitude winters), or never
    drops below it (polar days), are ``NaT`` in both arrays.

    The first guess is analytic: the hour angle at which the sun of that
    day's declination reaches the cut, either side of its transit. Newton
    steps on the exact altitude then reach the crossing to well under a
    second, all days at once (one astropy call per step).
    """
    midnights = local_mean_midnights(dates, lon)
    noons = midnights + np.timedelta64(12, "h")
    location = EarthLocation(lat=lat * deg, lon=lon * deg)
    frame = AltAz(location=location, pressure=0)
    phi = np.deg2rad(lat)
    h0 = np.deg2rad(horizon_deg)
    with erfa_astrom.set(ErfaAstrom()):  # exact: an interpolator would cost more here than it saves
        noon_times = utc_time(noons)
        sun = get_sun(noon_times).transform_to(HADec(location=location, obstime=noon_times, pressure=0))
        transit_s = -sun.ha.wrap_at(180 * deg).hour * 3600  # seconds after local mean noon
        dec = sun.dec.rad
        cos_h0 = (np.sin(h0) - np.sin(phi) * np.sin(dec)) / (np.cos(phi) * np.cos(dec))
        lit = np.abs(cos_h0) < 1  # > 1: never up; < -1: never down
        sunrises = np.full(len(dates), np.datetime64("NaT", "s"))
        sunsets = sunrises.copy()
        if not lit.any():
            return sunrises, sunsets
        half_day_s = np.arccos(np.clip(cos_h0, -1, 1)) / (2 * np.pi) * SOLAR_DAY_S
        # Seconds after local mean noon: the rises, then the sets.
        offsets = np.concatenate([transit_s - half_day_s, transit_s + half_day_s])[np.tile(lit, 2)]
        anchors = np.concatenate([noons[lit], noons[lit]]).astype("datetime64[ms]")
        converged = np.zeros_like(offsets, dtype=bool)
        for _ in range(RISE_SET_MAX_STEPS):
            instants = anchors + np.round(offsets * 1000).astype("timedelta64[ms]")
            alt, az = get_sun_altaz(instants, frame)
            # The sun's altitude changes at ω cos φ sin(azimuth), ω its hour-angle rate.
            rate = (360 / SOLAR_DAY_S) * np.cos(phi) * np.sin(np.deg2rad(az))
            step = np.clip((horizon_deg - alt) / rate, -3600, 3600)
            offsets += step
            converged = np.abs(step) < RISE_SET_TOLERANCE_S
            if converged.all():
                break
    rounded = anchors.astype("datetime64[s]") + np.round(offsets).astype("timedelta64[s]")
    rounded = np.where(converged, rounded, np.datetime64("NaT", "s"))
    sunrises[lit], sunsets[lit] = np.split(rounded, 2)
    unpaired = np.isnat(sunrises) | np.isnat(sunsets) | (sunsets <= sunrises)
    sunrises[unpaired] = sunsets[unpaired] = np.datetime64("NaT", "s")
    return sunrises, sunsets


@lru_cache(maxsize=None)
@silence_expected_warnings()
def solstice_instant(year: int, month: int) -> datetime:
    """The June (*month* 6) or December (12) solstice of *year*, as an aware UTC datetime.

    That is the instant the sun's apparent geocentric ecliptic longitude
    reaches 90° or 270°, as the almanacs (USNO) define it. astropy has no
    function for it, so Newton's method finds it from the 21st, with the
    sun's mean motion as the slope. The true motion is within 3 % of it, so
    each step cuts the error about 30-fold: five steps (about 10 ms each)
    reach 0.1 s. Cached: the website asks on every request.
    """
    if month not in SOLSTICE_LONGITUDES:
        raise ValueError(f"a solstice month is 6 or 12, got {month!r}.")
    target = SOLSTICE_LONGITUDES[month]
    t = Time(datetime(year, month, 21, 12), scale="tt")
    for _ in range(20):
        longitude = get_sun(t).transform_to(GeocentricTrueEcliptic(equinox=t)).lon.deg
        step_days = ((longitude - target + 180) % 360 - 180) / MEAN_SUN_DEG_PER_DAY
        t = t - step_days * day
        if abs(step_days) * 86400 < 0.1:
            break
    instant = t.utc.to_datetime(timezone=timezone.utc)
    return (instant + timedelta(microseconds=500_000)).replace(microsecond=0)
