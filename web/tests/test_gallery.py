import json
import math
import re
from collections import Counter
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

import pytest
from timezonefinder import timezone_at

from accuratum.core.hints import LINE_STYLES
from accuratum.core.spec import (
    DAY_STEP_RANGE,
    DEFAULT_ORIENTATION,
    HORIZON_DEGREES_RANGE,
    MAX_LATITUDE,
    ORIENTATIONS,
    TIME_STEP_MINUTES_CHOICES,
    GridConfig,
)
from accuratum.defaults.overlays import ACCURATUM_LOGO, COMPASS_IMAGES, resolve_image_path
from accuratum_web import gallery
from accuratum_web.gallery import (
    BRASILIA_LOGO,
    BRASILIA_STYLE,
    DAYLINE_DAYS,
    GALLERY_DIR,
    HOURLINE_MINUTES,
    ONE_HUE,
    PALETTES,
    PLACES,
    Style,
    draw_styles,
    generate,
    half_year,
    job_for,
    max_sun_altitude,
)
from accuratum_web.sundial import COLOR, DESIGNS, GRID, SITE_ADDRESS

FAST_GRID = GridConfig(dayline_day_step_days=30, line_points=20, hourline_day_step_days=10, time_step_minutes=60)
SEEDS = range(300)
OTHERS = [p for p in PLACES if p.name != "Brasília"]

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
    [("Brasília", "21/06 → 21/12"), ("Tokyo", "21/06 → 22/12")],
)
def test_subtitles_are_written_the_way_the_website_writes_them_in_portuguese(name, expected):
    # The site's default subtitle kind, its solstices, with each place's own dates (issue #21):
    # December 2027's solstice is on the 21st in Brasília and the 22nd in Tokyo.
    place = next(p for p in PLACES if p.name == name)
    assert job_for(place, BRASILIA_STYLE, 2027, 1).texts.subtitle == expected


# --- the styles (issue #75) ---------------------------------------------------------


def test_brasilia_is_the_site_default_in_black_and_grey_with_unbs_black_logo():
    # The owner's choice: the site's "grey" design and UnB's black logo; nothing else changes.
    grey = DESIGNS["grey"]
    assert (grey.hourline_color, grey.dayline_color) == ("#000000", "#666666")
    assert BRASILIA_STYLE == Style(
        palette="grey",
        dayline_color=grey.dayline_color,
        hourline_color=grey.hourline_color,
        dayline_style=grey.dayline_style,
        hourline_minutes=GRID.time_step_minutes,
        dayline_days=GRID.dayline_day_step_days,
        min_sun_altitude=GRID.horizon_degrees,
        orientation=DEFAULT_ORIENTATION,
        labels=True,
        logo=BRASILIA_LOGO,
    )
    assert BRASILIA_LOGO == "accuratum:fig/unb_basic_black.jpg"
    assert Path(resolve_image_path(BRASILIA_LOGO)).is_file()


@pytest.mark.parametrize("seed", [0, 1, 75, 123456])
def test_brasilia_always_gets_its_fixed_style(seed):
    styles = dict(zip([p.name for p in PLACES], draw_styles(PLACES, seed), strict=True))
    assert styles["Brasília"] == BRASILIA_STYLE


def test_the_same_seed_draws_the_same_styles_and_another_seed_others():
    assert draw_styles(PLACES, 75) == draw_styles(PLACES, 75)
    assert draw_styles(PLACES, 75) != draw_styles(PLACES, 76)


def _drawn() -> list[tuple]:
    """Every (place, style) of many runs, Brasília left out."""
    return [(p, s) for seed in SEEDS for p, s in zip(PLACES, draw_styles(PLACES, seed)) if p.name != "Brasília"]


def test_every_drawn_style_is_one_the_library_accepts():
    for place, style in _drawn():
        assert style.hourline_minutes in HOURLINE_MINUTES
        assert style.dayline_days in DAYLINE_DAYS
        assert HORIZON_DEGREES_RANGE[0] <= style.min_sun_altitude <= max_sun_altitude(place.lat)
        assert (style.dayline_color, style.hourline_color) == PALETTES[style.palette]
        assert COLOR.fullmatch(style.dayline_color) and COLOR.fullmatch(style.hourline_color)
        assert style.dayline_style in LINE_STYLES
        assert style.orientation in ORIENTATIONS
        assert style.logo == ACCURATUM_LOGO
        style.grid(GRID)  # GridConfig checks every bound
    assert set(HOURLINE_MINUTES) <= set(TIME_STEP_MINUTES_CHOICES)
    assert all(DAY_STEP_RANGE[0] <= days <= DAY_STEP_RANGE[1] for days in DAYLINE_DAYS)


def test_a_one_hue_palette_never_gets_solid_day_lines():
    # With both families in one color, or two shades of it, only the day lines' dashes tell them apart.
    assert ONE_HUE <= PALETTES.keys()
    assert {name for name, (day, hour) in PALETTES.items() if day == hour} <= ONE_HUE
    for _, style in _drawn():
        if style.palette in ONE_HUE:
            assert style.dayline_style != "solid"
    assert any(style.dayline_style == "solid" for _, style in _drawn())


@pytest.mark.parametrize("seed", range(20))
def test_one_run_deals_the_palettes_out_evenly(seed):
    # A shuffled deck, not a draw per place: no run with four black dials out of 18.
    counts = Counter(style.palette for style in draw_styles(PLACES, seed)[1:])
    assert max(counts.values()) <= math.ceil(len(OTHERS) / len(PALETTES))
    assert len(counts) == min(len(OTHERS), len(PALETTES))


def test_every_palette_is_legible_on_white_paper():
    # No light colors: each line color is at least 3:1 against white (WCAG's floor for graphics).
    def luminance(color: str) -> float:
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    for name, colors in PALETTES.items():
        for color in colors:
            assert COLOR.fullmatch(color), name
            assert 1.05 / (luminance(color) + 0.05) >= 3.0, (name, color)
    # The site's designs are among them, under the same names.
    assert {name: (d.dayline_color, d.hourline_color) for name, d in DESIGNS.items()}.items() <= PALETTES.items()


def test_high_latitudes_keep_a_moderate_horizon_cut():
    # A 30° cut at 59° N would leave a few weeks of the half-year: the dial nearly empty.
    assert max_sun_altitude(-15.76) == max_sun_altitude(43.66) == HORIZON_DEGREES_RANGE[1]
    assert max_sun_altitude(48.85) == 20
    assert max_sun_altitude(59.33) == max_sun_altitude(-62.08) == 15
    for place, style in _drawn():
        if abs(place.lat) >= 55:
            assert style.min_sun_altitude <= 15, place.name


def test_some_drawings_have_no_labels_and_most_do():
    labels = [style.labels for _, style in _drawn()]
    assert 0.15 < labels.count(False) / len(labels) < 0.35


def test_the_styles_vary_over_every_choice():
    drawn = [style for _, style in _drawn()]
    assert {s.palette for s in drawn} == set(PALETTES)
    assert {s.hourline_minutes for s in drawn} == set(HOURLINE_MINUTES)
    assert {s.dayline_days for s in drawn} == set(DAYLINE_DAYS)
    assert {s.dayline_style for s in drawn} == set(LINE_STYLES)
    assert {s.orientation for s in drawn} == set(ORIENTATIONS)
    assert {s.min_sun_altitude for s in drawn} == {10, 15, 20, 25, 30}


def test_a_job_draws_the_style_on_the_sites_page():
    # Through the site's own path (title, subtitle, footer, compass), with the style on top.
    place = next(p for p in PLACES if p.name == "Paris")
    style = Style(
        palette="purple-green",
        dayline_color=PALETTES["purple-green"][0],
        hourline_color=PALETTES["purple-green"][1],
        dayline_style="dotted",
        hourline_minutes=30,
        dayline_days=10,
        min_sun_altitude=20,
        orientation="north_up",
        labels=False,
        logo=ACCURATUM_LOGO,
    )
    job = job_for(place, style, 2026, 1, grid=FAST_GRID)
    grid = job.spec.grid
    assert (grid.time_step_minutes, grid.dayline_day_step_days, grid.horizon_degrees) == (30, 10, 20)
    assert (grid.line_points, grid.hourline_day_step_days) == (FAST_GRID.line_points, FAST_GRID.hourline_day_step_days)
    assert job.spec.orientation == "north_up"
    assert (job.hints.dayline_color, job.hints.hourline_color) == PALETTES["purple-green"]
    assert job.hints.dayline_style == "dotted"
    assert job.hints.footer == SITE_ADDRESS
    overlays = {o.name: o.image_path for o in job.hints.overlays}
    assert overlays == {
        "logo": resolve_image_path(ACCURATUM_LOGO),
        "compass": resolve_image_path(COMPASS_IMAGES["north_up"]),  # N up over a north-up dial
    }
    assert (job.texts.title, job.lang) == ("Paris", "pt-BR")


def test_brasilias_job_has_the_grey_lines_and_the_black_logo():
    job = job_for(PLACES[0], BRASILIA_STYLE, 2026, 1)
    assert job.spec.grid == GRID
    assert (job.hints.dayline_color, job.hints.hourline_color) == ("#666666", "#000000")
    assert {o.name: o.image_path for o in job.hints.overlays}["logo"] == resolve_image_path(BRASILIA_LOGO)


def test_generate_writes_one_image_per_place_and_an_index(tmp_path, monkeypatch):
    drawn, hints_drawn = [], []
    render = gallery.render
    monkeypatch.setattr(
        gallery, "render", lambda plot, hints: drawn.append(plot) or hints_drawn.append(hints) or render(plot, hints)
    )
    bare = replace(BRASILIA_STYLE, palette="classic", dayline_color="#d55e00", hourline_color="#0072b2", labels=False)
    styles = [BRASILIA_STYLE, replace(bare, logo=ACCURATUM_LOGO)]

    entries = generate(tmp_path, date(2026, 9, 30), styles, grid=FAST_GRID, places=PLACES[:2])

    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert index == entries
    assert [e["name"] for e in index] == ["Brasília", "Toronto"]
    for entry, style in zip(index, styles, strict=True):
        assert (tmp_path / entry["image"]).read_bytes().startswith(b"\x89PNG")
        assert entry["subtitle"] == "21/06 → 21/12"
        assert entry["style"] == asdict(style)  # what each image was drawn with, for the maintainer
    assert [(p.title, p.subtitle) for p in drawn] == [(e["name"], e["subtitle"]) for e in index]
    # Date labels in Portuguese, like the subtitle: 21/9, not Sep 21.
    shown = [label.text for label in drawn[0].labels if not label.hidden]
    dates = [text for text in shown if "/" in text or " " in text]
    assert dates and all(re.fullmatch(r"\d{1,2}/\d{1,2}", text) for text in dates)
    # Toronto's style has no labels: every date and hour label hidden.
    assert drawn[1].labels and all(label.hidden for label in drawn[1].labels)
    # The site's address under every drawing (issue #38), as on the site.
    assert [hints.footer for hints in hints_drawn] == [SITE_ADDRESS] * 2


def test_the_command_reproduces_a_seed_and_prints_it(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(gallery, "generate", lambda out_dir, today, styles: calls.append((out_dir, styles)))

    gallery.main([str(tmp_path), "--seed", "75"])

    assert calls == [(tmp_path, draw_styles(PLACES, 75))]
    assert "--seed 75" in capsys.readouterr().err


def test_without_a_seed_the_command_draws_a_fresh_one_and_prints_it(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(gallery, "generate", lambda out_dir, today, styles: calls.append(styles))

    gallery.main([str(tmp_path)])
    gallery.main([str(tmp_path)])

    seeds = [int(seed) for seed in re.findall(r"--seed (\d+)", capsys.readouterr().err)]
    assert len(seeds) == 2 and seeds[0] != seeds[1]
    assert calls == [draw_styles(PLACES, seed) for seed in seeds]


def test_the_command_writes_into_the_gallery_folder_by_default(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(gallery, "generate", lambda out_dir, today, styles: calls.append(out_dir))
    gallery.main(["--seed", "1"])
    assert calls == [GALLERY_DIR]


def test_images_are_titled_with_the_place():
    from accuratum_web.gallery import title_for

    assert [title_for(p) for p in PLACES] == ISSUE_22_PLACES


def test_the_accuratum_logo_except_at_brasilia():
    # Brasília keeps UnB's logo, now the black one (issue #75), as when the gallery showed campuses.
    logos = {p.name: s.logo for p, s in zip(PLACES, draw_styles(PLACES, 75), strict=True)}
    assert logos.pop("Brasília") == BRASILIA_LOGO
    assert set(logos.values()) == {ACCURATUM_LOGO}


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
    # Each image says how it was drawn (issue #75); Brasília in its fixed style.
    styles = {e["name"]: Style(**e["style"]) for e in index}
    assert styles["Brasília"] == BRASILIA_STYLE
    for place in PLACES:
        styles[place.name].grid(GRID)  # within the library's bounds
        assert styles[place.name].min_sun_altitude <= max_sun_altitude(place.lat), place.name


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
