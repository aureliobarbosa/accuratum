import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from timezonefinder import timezone_at

from accuratum.core.spec import MAX_LATITUDE, GridConfig
from accuratum_web import gallery
from accuratum_web.gallery import GALLERY_DIR, PLACES, generate, half_year
from accuratum_web.sundial import DEFAULT_LOGO, SITE_ADDRESS, SundialRequest, page_jobs

FAST_GRID = GridConfig(dayline_day_step_days=30, line_points=20, hourline_day_step_days=10, time_step_minutes=60)

# Issue #22, in the owner's order: spread across the globe, Alaska to Antarctica.
ISSUE_22_PLACES = [
    "Brasília",
    "Toronto",
    "Juneau",
    "New York",
    "Santiago",
    "Caracas",
    "Buenos Aires",
    "Lisbon",
    "Paris",
    "Moscow",
    "Stockholm",
    "Cairo",
    "Luanda",
    "Johannesburg",
    "New Delhi",
    "Tokyo",
    "Beijing",
    "Sydney",
    "Estação Antártica Comandante Ferraz",
]


@pytest.mark.parametrize(
    "today, expected",
    [
        (date(2026, 1, 5), (2026, 0)),
        (date(2026, 6, 20), (2026, 0)),
        (date(2026, 6, 21), (2026, 1)),
        (date(2026, 9, 30), (2026, 1)),
        (date(2026, 12, 20), (2026, 1)),
        (date(2026, 12, 21), (2027, 0)),
        # The exact solstices (UTC dates): December 2027's is on the 22nd.
        (date(2027, 12, 21), (2027, 1)),
        (date(2027, 12, 22), (2028, 0)),
    ],
)
def test_half_year_in_progress(today, expected):
    assert half_year(today) == expected


def test_the_places_of_issue_22_in_its_order():
    assert [p.name for p in PLACES] == ISSUE_22_PLACES


def test_places_are_within_the_supported_latitudes():
    for place in PLACES:
        assert abs(place.lat) <= MAX_LATITUDE, place.name
        assert -180 <= place.lon <= 180, place.name


@pytest.mark.parametrize(
    "name, zone",
    [
        ("Brasília", "America/Sao_Paulo"),
        ("Toronto", "America/Toronto"),
        ("Juneau", "America/Juneau"),
        ("New York", "America/New_York"),
        ("Santiago", "America/Santiago"),
        ("Caracas", "America/Caracas"),
        ("Buenos Aires", "America/Argentina/Buenos_Aires"),
        ("Lisbon", "Europe/Lisbon"),
        ("Paris", "Europe/Paris"),
        ("Moscow", "Europe/Moscow"),
        ("Stockholm", "Europe/Stockholm"),
        ("Cairo", "Africa/Cairo"),
        ("Luanda", "Africa/Luanda"),
        ("Johannesburg", "Africa/Johannesburg"),
        ("New Delhi", "Asia/Kolkata"),
        ("Tokyo", "Asia/Tokyo"),
        ("Beijing", "Asia/Shanghai"),
        ("Sydney", "Australia/Sydney"),
        # King George Island has no zone of its own; the website would pick the same one.
        ("Estação Antártica Comandante Ferraz", "America/Argentina/Ushuaia"),
    ],
)
def test_each_place_lies_in_its_own_time_zone(name, zone):
    # Catches a flipped sign or a slipped digit in the coordinates.
    place = next(p for p in PLACES if p.name == name)
    assert timezone_at(lat=place.lat, lng=place.lon) == zone


@pytest.mark.parametrize(
    "name, expected",
    [("Brasília", "21/06/2027 → 21/12/2027"), ("Tokyo", "21/06/2027 → 22/12/2027")],
)
def test_subtitles_are_written_the_way_the_website_writes_them_in_portuguese(name, expected):
    # The site's default subtitle kind, its solstices, with each place's own dates (issue #21):
    # December 2027's solstice is on the 21st in Brasília and the 22nd in Tokyo.
    place = next(p for p in PLACES if p.name == name)
    (job, _) = page_jobs(gallery.request_for(place, 2027, 1))
    assert job.texts.subtitle == expected


def test_each_image_is_what_the_site_draws_by_default():
    # Issue #50: the gallery shows what a visitor gets without changing a
    # setting (design, subtitle kind, compass, orientation, footer), in Portuguese.
    place = PLACES[1]
    request = gallery.request_for(place, 2026, 1)
    site_default = SundialRequest(lat=place.lat, lon=place.lon, year=2026, period=1)
    assert request == replace(site_default, title=place.name, lang="pt-BR", logo_choice="accuratum")


def test_generate_writes_one_image_per_place_and_an_index(tmp_path, monkeypatch):
    drawn, hints_drawn = [], []
    render = gallery.render
    monkeypatch.setattr(
        gallery, "render", lambda plot, hints: drawn.append(plot) or hints_drawn.append(hints) or render(plot, hints)
    )

    entries = generate(tmp_path, date(2026, 9, 30), grid=FAST_GRID, places=PLACES[:2])

    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert index == entries
    assert [e["name"] for e in index] == ["Brasília", "Toronto"]
    for entry in index:
        assert (tmp_path / entry["image"]).read_bytes().startswith(b"\x89PNG")
        assert entry["subtitle"] == "21/06/2026 → 21/12/2026"
    assert [(p.title, p.subtitle) for p in drawn] == [(e["name"], e["subtitle"]) for e in index]
    # Date labels in Portuguese, like the subtitle: 21/9, not Sep 21.
    dates = [label.text for plot in drawn for label in plot.labels if "/" in label.text or " " in label.text]
    assert dates and all(re.fullmatch(r"\d{1,2}/\d{1,2}", text) for text in dates)
    # The site's address under every drawing (issue #38), as on the site.
    assert [hints.footer for hints in hints_drawn] == [SITE_ADDRESS] * 2


def test_images_are_titled_with_the_place():
    from accuratum_web.gallery import title_for

    assert [title_for(p) for p in PLACES] == ISSUE_22_PLACES


def test_the_accuratum_logo_except_at_brasilia():
    # Brasília keeps the UnB logo (the site's default), as when the gallery showed campuses.
    from accuratum_web.gallery import logo_for

    logos = {p.name: logo_for(p) for p in PLACES}
    assert logos.pop("Brasília") == DEFAULT_LOGO == "unb"
    assert set(logos.values()) == {"accuratum"}


def test_the_published_gallery_is_complete():
    index_file = Path(GALLERY_DIR) / "index.json"
    if not index_file.exists():
        pytest.skip("gallery not generated yet")
    index = json.loads(index_file.read_text(encoding="utf-8"))
    assert [e["name"] for e in index] == [p.name for p in PLACES]
    for entry in index:
        assert (Path(GALLERY_DIR) / entry["image"]).is_file()
    # No image of a place that left the list is still shipped.
    assert sorted(p.name for p in Path(GALLERY_DIR).glob("*.png")) == sorted(e["image"] for e in index)


@pytest.mark.parametrize(
    "name, file",
    [
        ("Brasília", "brasilia"),  # both READMEs link gallery/brasilia.png by absolute URL
        ("New York", "new-york"),
        ("Estação Antártica Comandante Ferraz", "estacao-antartica-comandante-ferraz"),
    ],
)
def test_image_names_keep_accented_letters(name, file):
    from accuratum_web.gallery import _slug

    assert _slug(name) == file
