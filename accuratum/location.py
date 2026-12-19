"""Geocoding: a place name to coordinates, through OpenStreetMap's Nominatim.

Nominatim allows one request per second; tests mock it (see CLAUDE.md § Traps).
"""

from typing import Tuple

from geopy.exc import (
    GeocoderParseError,
    GeocoderQueryError,
    GeocoderServiceError,
    GeocoderTimedOut,
    GeocoderUnavailable,
)
from geopy.geocoders import Nominatim

_GEO_SERVICE_ERRORS = (
    GeocoderParseError,
    GeocoderServiceError,
    GeocoderTimedOut,
    GeocoderUnavailable,
)


def find_place(
    location_string: str, user: str = "Anonymous", project: str = "Accuratum"
) -> Tuple[float, float, str] | None:
    """Look up *location_string* with Nominatim; also return the name it found.

    The wizard shows that name so the user can confirm the match. Needs the
    network. Error messages are also printed to stdout.

    Args:
        location_string: A free-form place, e.g. ``"Praça do Cruzeiro, Brasília, Brazil"``.
        user: Second part of the HTTP user agent, ``<project>-<user>``.
        project: First part of the HTTP user agent.

    Returns:
        ``(latitude, longitude, address)``, degrees and Nominatim's full
        name of the place, or ``None`` if nothing matches.

    Raises:
        ValueError: If Nominatim rejects the query as malformed.
        geopy.exc.GeopyError: The parse, service, timeout or unavailable
            error, re-raised as is.
    """
    user_agent = f"{project}-{user}"
    geolocator = Nominatim(user_agent=user_agent)

    try:
        location = geolocator.geocode(location_string)

        if location is not None:
            return location.latitude, location.longitude, location.address
        else:
            return None
    except GeocoderQueryError as e:
        print(f"AccuratumError: the string '{location_string}' is possibly malformed!")
        print("An error been catched and will be raised again. Check backtrace for more information.")
        print("Geopy Error Message:\n", e)
        raise ValueError(f"Package geopy could not identify the string: ''{location_string}")
    except _GEO_SERVICE_ERRORS as e:
        print("AccuratumError: a service problem has occurred and has been catched by geopy.")
        print("An error been catched and will be raised again. Check backtrace for more information.")
        raise e


def location_to_latitude_longitude(
    location_string: str, user: str = "Anonymous", project: str = "Accuratum"
) -> Tuple[float, float] | None:
    """Look up *location_string* with Nominatim and return its coordinates.

    Needs the network. Error messages are also printed to stdout.

    Args:
        location_string: A free-form place, e.g. ``"Praça do Cruzeiro, Brasília, Brazil"``.
        user: Second part of the HTTP user agent, ``<project>-<user>``.
        project: First part of the HTTP user agent.

    Returns:
        ``(latitude, longitude)`` in degrees, or ``None`` if nothing matches.

    Raises:
        ValueError: If Nominatim rejects the query as malformed.
        geopy.exc.GeopyError: The parse, service, timeout or unavailable
            error, re-raised as is.
    """
    place = find_place(location_string, user=user, project=project)
    return None if place is None else place[:2]
