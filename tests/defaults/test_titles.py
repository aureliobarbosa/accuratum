from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from accuratum.core.spec import Location, SundialSpec, TimeFrame
from accuratum.defaults.titles import (
    DEFAULT_SUBTITLE_KIND,
    SUBTITLE_KINDS,
    coordinates_text,
    default_subtitle,
    default_title,
    subtitle_text,
)

TZ_SP = ZoneInfo("America/Sao_Paulo")
FRAME = TimeFrame(start=datetime(2025, 12, 21, tzinfo=TZ_SP), end=datetime(2026, 6, 21, tzinfo=TZ_SP))


def _spec(lat=-15.6, lon=-47.65, name=None) -> SundialSpec:
    return SundialSpec(location=Location(lat=lat, lon=lon, timezone="America/Sao_Paulo", name=name), timeframe=FRAME)


def test_title_is_the_location_name():
    assert default_title(_spec(name="Planaltina, DF")) == "Planaltina, DF"


@pytest.mark.parametrize(
    "lat, lon, expected",
    [(-15.6, -47.65, "15.60° S, 47.65° W"), (55.95, 3.19, "55.95° N, 3.19° E"), (0.0, 0.0, "0.00° N, 0.00° E")],
)
def test_title_falls_back_to_coordinates(lat, lon, expected):
    assert default_title(_spec(lat, lon)) == expected


def test_subtitle_is_the_timeframe():
    assert default_subtitle(_spec()) == "2025-12-21 / 2026-06-21"


# --- subtitle kinds (issue #50) -------------------------------------------------

JUNE_FRAME = TimeFrame(start=datetime(2026, 6, 21, tzinfo=TZ_SP), end=datetime(2026, 12, 21, tzinfo=TZ_SP))


def _june_spec() -> SundialSpec:
    return SundialSpec(location=Location(lat=-15.78, lon=-47.92, timezone="America/Sao_Paulo"), timeframe=JUNE_FRAME)


def test_the_subtitle_kinds_are_location_months_and_solstice_dates():
    assert SUBTITLE_KINDS == ("location", "months", "solstices")
    assert DEFAULT_SUBTITLE_KIND == "solstices"


@pytest.mark.parametrize("lang", ["pt-BR", "en", "es", "fr"])
def test_the_location_subtitle_is_the_coordinates_in_every_language(lang):
    assert subtitle_text(_spec(name="Planaltina, DF"), "location", lang) == "15.60° S, 47.65° W"


@pytest.mark.parametrize(
    ("lang", "dec_jun", "jun_dec"),
    [
        ("pt-BR", "Dezembro → junho", "Junho → dezembro"),
        ("en", "December → June", "June → December"),
        ("es", "Diciembre → junio", "Junio → diciembre"),
        ("fr", "Décembre → juin", "Juin → décembre"),
    ],
)
def test_the_months_subtitle_names_the_half_years_months(lang, dec_jun, jun_dec):
    assert subtitle_text(_spec(), "months", lang) == dec_jun
    assert subtitle_text(_june_spec(), "months", lang) == jun_dec


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("pt-BR", "21/12/2025 → 21/06/2026"),
        ("en", "12/21/2025 → 06/21/2026"),
        ("es", "21/12/2025 → 21/06/2026"),
        ("fr", "21/12/2025 → 21/06/2026"),
    ],
)
def test_the_solstices_subtitle_writes_both_dates_the_local_way(lang, expected):
    # The site's subtitle since issue #19: the solstices' local dates, joined by an arrow.
    assert subtitle_text(_spec(), "solstices", lang) == expected


@pytest.mark.parametrize(("kind", "lang"), [("dates", "en"), ("location", "de"), ("", "en")])
def test_an_unknown_subtitle_kind_or_language_is_refused(kind, lang):
    with pytest.raises(ValueError):
        subtitle_text(_spec(), kind, lang)


def test_coordinates_text_is_the_titles_fallback():
    assert coordinates_text(-15.6, -47.65) == default_title(_spec()) == "15.60° S, 47.65° W"
