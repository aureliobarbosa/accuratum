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


def test_the_subtitle_kinds_are_location_months_solstice_dates_and_none():
    assert SUBTITLE_KINDS == ("location", "months", "solstices", "none")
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
        ("pt-BR", "21/12 → 21/06"),
        ("en", "Dec 21 → Jun 21"),
        ("es", "21/12 → 21/06"),
        ("fr", "21/12 → 21/06"),
    ],
)
def test_the_solstices_subtitle_writes_both_dates_the_local_way_without_the_year(lang, expected):
    # The site's subtitle since issue #19: the solstices' local dates, joined by an
    # arrow. The owner dropped the year (issue #50); English names the month, as
    # the date labels do.
    assert subtitle_text(_spec(), "solstices", lang) == expected


def test_the_solstices_subtitle_keeps_each_places_own_day():
    # December 2026's solstice is on the 22nd in Tokyo (issue #21).
    tz = ZoneInfo("Asia/Tokyo")
    frame = TimeFrame(start=datetime(2026, 6, 21, tzinfo=tz), end=datetime(2026, 12, 22, tzinfo=tz))
    spec = SundialSpec(location=Location(lat=35.68, lon=139.69, timezone="Asia/Tokyo"), timeframe=frame)
    assert subtitle_text(spec, "solstices", "pt-BR") == "21/06 → 22/12"
    assert subtitle_text(spec, "solstices", "en") == "Jun 21 → Dec 22"


@pytest.mark.parametrize("lang", ["pt-BR", "en", "es", "fr"])
def test_the_none_subtitle_is_empty_so_nothing_is_drawn(lang):
    assert subtitle_text(_spec(), "none", lang) == ""


@pytest.mark.parametrize(("kind", "lang"), [("dates", "en"), ("location", "de"), ("", "en")])
def test_an_unknown_subtitle_kind_or_language_is_refused(kind, lang):
    with pytest.raises(ValueError):
        subtitle_text(_spec(), kind, lang)


def test_coordinates_text_is_the_titles_fallback():
    assert coordinates_text(-15.6, -47.65) == default_title(_spec()) == "15.60° S, 47.65° W"
