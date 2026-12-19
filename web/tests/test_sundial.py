import io
import re
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from multiprocessing import get_context

import pytest
from PIL import Image
from pypdf import PdfReader

from accuratum.core.spec import GridConfig
from accuratum.defaults.overlays import ACCURATUM_LOGO, COMPASS_IMAGES, DEFAULT_OVERLAYS, resolve_image_path
from accuratum.renderers.matplotlib_backend import PAPER_SIZES_MM
from accuratum_web.sundial import (
    COLOR,
    COMPASSES,
    DEFAULT_PAPER,
    DESIGNS,
    LOGOS,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_PIXELS,
    MAX_IMAGE_SIDE,
    MAX_TEXT_LENGTH,
    PAPERS,
    PNG_DPI,
    SITE_ADDRESS,
    SundialRequest,
    build_pages,
    make_page,
    make_sundial,
    page_jobs,
    sanitize_image,
    upcoming_half_years,
)

FIRST_PAGE = "21/12 → 21/06"  # the default subtitle of each page: its solstices
SECOND_PAGE = "21/06 → 21/12"
FAST_GRID = GridConfig(dayline_day_step_days=30, line_points=20, hourline_day_step_days=10, time_step_minutes=60)


def _png(width: int = 40, height: int = 20, fmt: str = "PNG", mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, (width, height), (200, 30, 30) if mode == "RGB" else 0).save(buf, format=fmt)
    return buf.getvalue()


def _request(**changes) -> SundialRequest:
    values = dict(
        lat=-15.78,
        lon=-47.92,
        year=2026,
        period=0,
        title="UnB",
    )
    values.update(changes)
    return SundialRequest(**values)


# --- the request -------------------------------------------------------------


def test_the_designs_are_a_short_list_of_presets_classic_first():
    # Issue #50: a few chosen designs instead of two free color pickers.
    assert list(DESIGNS) == ["classic", "earth", "grey", "black"]
    assert _request().design == "classic"
    classic = DESIGNS["classic"]
    assert (classic.dayline_color, classic.hourline_color, classic.dayline_style) == ("#d55e00", "#0072b2", "dashed")


def test_every_design_is_rrggbb_colors_and_a_known_line_style():
    from accuratum.core.hints import LINE_STYLES

    for design in DESIGNS.values():
        assert COLOR.fullmatch(design.dayline_color) and COLOR.fullmatch(design.hourline_color)
        assert design.dayline_style in LINE_STYLES


@pytest.mark.parametrize("design", ["", "Classic", "#d55e00", "red", None])
def test_design_must_be_one_of_the_presets(design):
    with pytest.raises(ValueError, match="design"):
        _request(design=design)


@pytest.mark.parametrize("name", ["classic", "earth", "grey", "black"])
def test_the_design_sets_the_line_colors_style_and_label_colors(name):
    from accuratum_web.sundial import _hints

    hints, design = _hints(_request(design=name), None), DESIGNS[name]
    assert (hints.dayline_color, hints.hourline_color) == (design.dayline_color, design.hourline_color)
    assert hints.dayline_style == design.dayline_style
    assert hints.label_color_from_line is design.label_color_from_line


def test_the_title_is_capped():
    with pytest.raises(ValueError, match="title"):
        _request(title="x" * (MAX_TEXT_LENGTH + 1))


@pytest.mark.parametrize("kind", ["", "dates", "free text", None])
def test_subtitle_kind_must_be_one_of_the_librarys(kind):
    with pytest.raises(ValueError, match="subtitle"):
        _request(subtitle_kind=kind)


@pytest.mark.parametrize("orientation", ["", "north-up", "north", None])
def test_orientation_must_be_one_of_the_librarys(orientation):
    with pytest.raises(ValueError, match="orientation"):
        _request(orientation=orientation)


def test_the_image_choices():
    assert LOGOS == ("unb", "accuratum", "custom", "none")
    assert COMPASSES == ("standard", "custom", "none")
    assert (_request().logo_choice, _request().compass_choice) == ("unb", "standard")


@pytest.mark.parametrize(("field", "value"), [("logo_choice", "mine"), ("compass_choice", "unb"), ("logo_choice", "")])
def test_an_image_choice_must_be_one_of_the_sites(field, value):
    with pytest.raises(ValueError, match=field):
        _request(**{field: value})


@pytest.mark.parametrize("name", ["logo", "compass"])
def test_a_custom_image_needs_its_upload_and_only_it_has_one(name):
    with pytest.raises(ValueError, match=name):
        _request(**{f"{name}_choice": "custom"})
    with pytest.raises(ValueError, match=name):
        _request(**{name: _png()})  # an upload without the custom choice
    assert _request(**{f"{name}_choice": "custom", name: _png()})


def test_date_labels_are_portuguese_unless_a_language_is_given():
    assert _request().lang == "pt-BR"


@pytest.mark.parametrize("lang", ["de", "", "EN", "pt-br", "en "])
def test_language_must_be_one_of_the_sites(lang):
    with pytest.raises(ValueError, match="lang"):
        _request(lang=lang)


@pytest.mark.parametrize("period", [2, -1, True, "1"])
def test_period_must_be_0_or_1(period):
    with pytest.raises(ValueError, match="period"):
        _request(period=period)


@pytest.mark.parametrize("year, period", [(1900, 1), (2101, 0), (2100, 1)])
def test_both_half_years_must_be_within_the_supported_years(year, period):
    # (2100, 1) is in range, but the page after it, Dec 2100 → Jun 2101, is not.
    with pytest.raises(ValueError, match="1901"):
        _request(year=year, period=period)


@pytest.mark.parametrize(
    "year, period, expected",
    [(2026, 0, ((2026, 0), (2026, 1))), (2026, 1, ((2026, 1), (2027, 0))), (2100, 0, ((2100, 0), (2100, 1)))],
)
def test_the_chosen_half_year_and_the_next_one(year, period, expected):
    assert _request(year=year, period=period).half_years == expected


# --- the pages ---------------------------------------------------------------


def test_both_pages_share_the_title_and_each_gets_its_own_subtitle_of_the_kind():
    (plot0, hints0), (plot1, hints1) = build_pages(_request(subtitle_kind="months"), grid=FAST_GRID)
    assert (plot0.title, plot0.subtitle) == ("UnB", "Dezembro → junho")
    assert (plot1.title, plot1.subtitle) == ("UnB", "Junho → dezembro")
    assert hints0.dayline_color == "#d55e00" and hints1.hourline_color == "#0072b2"


@pytest.mark.parametrize(
    ("kind", "lang", "subtitles"),
    [
        ("solstices", "pt-BR", ("21/12 → 21/06", "21/06 → 21/12")),
        ("solstices", "en", ("Dec 21 → Jun 21", "Jun 21 → Dec 21")),
        ("location", "fr", ("15.78° S, 47.92° W", "15.78° S, 47.92° W")),
        ("months", "en", ("December → June", "June → December")),
        ("none", "es", ("", "")),
    ],
)
def test_the_subtitles_are_written_by_the_library_in_the_pages_language(kind, lang, subtitles):
    pages = build_pages(_request(subtitle_kind=kind, lang=lang), grid=FAST_GRID)
    assert tuple(plot.subtitle for plot, _ in pages) == subtitles


def test_the_default_subtitle_is_the_solstice_dates():
    assert _request().subtitle_kind == "solstices"


def test_an_empty_title_leaves_it_out():
    (plot, _), _ = build_pages(_request(title=""), grid=FAST_GRID)
    assert plot.title == ""


def test_dollar_signs_are_shown_not_parsed_as_math():
    pages = build_pages(_request(title="$x^2$"), grid=FAST_GRID)
    assert pages[0][0].title == r"\$x^2\$"


def test_north_up_turns_the_spec_and_picks_the_north_up_compass():
    jobs = page_jobs(_request(orientation="north_up"), grid=FAST_GRID)
    assert [job.spec.orientation for job in jobs] == ["north_up", "north_up"]
    compass = next(o for o in jobs[0].hints.overlays if o.name == "compass")
    assert compass.image_path == resolve_image_path(COMPASS_IMAGES["north_up"])


def test_south_up_is_the_default_with_the_south_up_compass():
    jobs = page_jobs(_request(), grid=FAST_GRID)
    assert jobs[0].spec.orientation == "south_up"
    compass = next(o for o in jobs[0].hints.overlays if o.name == "compass")
    assert compass.image_path == resolve_image_path(COMPASS_IMAGES["south_up"])


@pytest.mark.parametrize(
    ("choice", "image"), [("unb", DEFAULT_OVERLAYS["logo"].image_path), ("accuratum", ACCURATUM_LOGO)]
)
def test_the_institutional_logos_are_the_packages(choice, image):
    (_, hints), _ = build_pages(_request(logo_choice=choice), grid=FAST_GRID)
    logo = next(o for o in hints.overlays if o.name == "logo")
    assert logo.image_path == resolve_image_path(image)


def test_no_logo_and_no_compass_leave_the_header_without_images():
    (_, hints), _ = build_pages(_request(logo_choice="none"), grid=FAST_GRID)
    assert [o.name for o in hints.overlays] == ["compass"]
    (_, hints), _ = build_pages(_request(compass_choice="none"), grid=FAST_GRID)
    assert [o.name for o in hints.overlays] == ["logo"]
    (_, hints), _ = build_pages(_request(logo_choice="none", compass_choice="none"), grid=FAST_GRID)
    assert hints.overlays == []


def test_a_sundial_without_images_still_draws():
    result = make_sundial(_request(logo_choice="none", compass_choice="none"), grid=FAST_GRID)
    assert all(png.startswith(b"\x89PNG") for png in result.pngs)


def test_latitude_out_of_range_is_rejected():
    with pytest.raises(ValueError, match="latitude"):
        build_pages(_request(lat=80.0), grid=FAST_GRID)


def test_default_overlays_unless_an_image_is_given(tmp_path):
    (_, hints), _ = build_pages(_request(), grid=FAST_GRID)
    assert {o.name for o in hints.overlays} == {"logo", "compass"}

    (_, hints), _ = build_pages(_request(logo_choice="custom", logo=_png()), grid=FAST_GRID, image_dir=tmp_path)
    logo = next(o for o in hints.overlays if o.name == "logo")
    assert logo.image_path.startswith(str(tmp_path))


def test_labels_take_the_color_of_their_lines():
    """Issue #20: the site takes the library default; there is no form field for it."""
    from accuratum_web.sundial import _hints

    assert _hints(_request(), None).label_color_from_line is True


def test_date_labels_are_written_in_the_requested_language():
    """Issue #18: the visitor's language, e.g. December 21 as "Dec 21" in English."""
    (plot0, _), (plot1, _) = build_pages(_request(lang="en"), grid=FAST_GRID)
    assert "Dec 21" in {lbl.text for lbl in plot0.labels if lbl.kind == "dayline"}
    assert "Jun 21" in {lbl.text for lbl in plot1.labels if lbl.kind == "dayline"}


# --- the files ---------------------------------------------------------------


def test_every_page_carries_the_site_address_as_its_footer(tmp_path):
    """Issue #38: the address goes under the scale bars of every preview, PDF page and SVG."""
    assert SITE_ADDRESS == "accuratum.web.app"
    jobs = page_jobs(_request(logo_choice="custom", logo=_png()), grid=FAST_GRID, image_dir=tmp_path)
    assert [job.hints.footer for job in jobs] == [SITE_ADDRESS, SITE_ADDRESS]


def test_the_visitor_cannot_change_the_footer():
    from dataclasses import fields

    assert "footer" not in {f.name for f in fields(SundialRequest)}


def test_the_site_address_is_printed_on_both_pdf_pages_and_svgs():
    result = make_sundial(_request(), grid=FAST_GRID)
    assert all(SITE_ADDRESS in page.extract_text() for page in PdfReader(io.BytesIO(result.pdf)).pages)
    with zipfile.ZipFile(io.BytesIO(result.svg_zip)) as archive:
        assert all(SITE_ADDRESS in archive.read(name).decode("utf-8") for name in archive.namelist())


def test_make_sundial_returns_two_pngs_and_a_two_page_pdf():
    result = make_sundial(_request(logo_choice="custom", logo=_png()), grid=FAST_GRID)
    assert len(result.pngs) == 2
    assert all(png.startswith(b"\x89PNG") for png in result.pngs)
    assert result.pdf.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page\b", result.pdf)) == 2


PT_PER_MM = 72 / 25.4


def _page_sizes(pdf: bytes) -> list[tuple[float, float]]:
    pages = PdfReader(io.BytesIO(pdf)).pages
    return [(round(float(page.mediabox.width), 2), round(float(page.mediabox.height), 2)) for page in pages]


@pytest.mark.parametrize("lat, lon", [(-15.78, -47.92), (51.5, -0.12)])
def test_both_pdf_pages_are_one_a4_sheet_by_default(lat, lon):
    # Issue #37: each page was cropped to its own drawing, so the sizes differed.
    sizes = _page_sizes(make_sundial(_request(lat=lat, lon=lon), grid=FAST_GRID).pdf)
    assert sizes == [(round(297 * PT_PER_MM, 2), round(210 * PT_PER_MM, 2))] * 2


def test_the_site_offers_a4_a3_a2_and_letter_a4_first():
    # The owner's #37 review notes on issue #50: A2 was missing.
    assert PAPERS == ("a4", "a3", "a2", "letter")
    assert DEFAULT_PAPER == PAPERS[0]


def test_every_paper_gets_its_own_two_page_pdf_in_one_request():
    # Issue #50: the paper is chosen at the download step, after the drawing,
    # so one request draws the PDF on every sheet the site offers.
    result = make_sundial(_request(), grid=FAST_GRID)
    assert list(result.pdfs) == list(PAPERS)
    for paper, pdf in result.pdfs.items():
        width, height = PAPER_SIZES_MM[paper]
        landscape = (round(max(width, height) * PT_PER_MM, 2), round(min(width, height) * PT_PER_MM, 2))
        assert _page_sizes(pdf) == [landscape] * 2, paper
    assert result.pdf == result.pdfs[DEFAULT_PAPER]


def test_a_request_has_no_paper_any_more():
    with pytest.raises(TypeError):
        _request(paper="a4")


def test_the_png_preview_stays_cropped_to_the_drawing():
    """Only the PDF goes on paper: the previews show the drawing, not a sheet's margins."""
    with Image.open(io.BytesIO(make_sundial(_request(), grid=FAST_GRID).pngs[0])) as img:
        assert img.width < 297 / 25.4 * PNG_DPI * 0.9


def test_make_sundial_zips_one_svg_per_half_year_named_by_its_months():
    # Issue #33: an SVG has one page, so the two half-years travel as a ZIP.
    result = make_sundial(_request(title="UnB", logo_choice="custom", logo=_png()), grid=FAST_GRID)
    with zipfile.ZipFile(io.BytesIO(result.svg_zip)) as archive:
        names = archive.namelist()
        svgs = [archive.read(name).decode("utf-8") for name in names]
    # Brasília's local solstices: Dec 2025 → Jun 2026, then Jun → Dec 2026.
    assert names == ["accuratum-2025-12-2026-06.svg", "accuratum-2026-06-2026-12.svg"]
    assert all(svg.startswith("<?xml") and "<svg" in svg for svg in svgs)
    assert FIRST_PAGE in svgs[0] and FIRST_PAGE not in svgs[1]
    assert all("data:image/png;base64" in svg for svg in svgs)  # the logo and compass are embedded


def test_make_page_renders_one_half_year_to_png_svg_and_a_one_page_pdf():
    # Issue #34: each worker draws its own page, so the two pages render in parallel.
    job = page_jobs(_request(), grid=FAST_GRID)[0]
    files = make_page(job)
    assert files.png.startswith(b"\x89PNG")
    assert files.svg.startswith(b"<?xml") and FIRST_PAGE.encode() in files.svg
    assert list(files.pdfs) == list(PAPERS)  # one page on each sheet
    for pdf in files.pdfs.values():
        assert pdf.startswith(b"%PDF")
        assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1


def test_make_sundial_draws_each_page_through_the_given_map():
    calls = []

    def recording_map(fn, jobs):
        jobs = list(jobs)
        calls.append([job.spec.period for job in jobs])
        return map(fn, jobs)

    make_sundial(_request(), grid=FAST_GRID, map_fn=recording_map)
    assert calls == [[0, 1]]


def test_make_sundial_in_worker_processes_keeps_the_pages_in_order():
    # The site's pool: spawned processes read the uploaded logo from the
    # request's temporary folder, and the two one-page PDFs become one.
    with ProcessPoolExecutor(max_workers=2, mp_context=get_context("spawn")) as pool:
        result = make_sundial(_request(logo_choice="custom", logo=_png()), grid=FAST_GRID, map_fn=pool.map)
    assert len(result.pngs) == 2 and all(png.startswith(b"\x89PNG") for png in result.pngs)
    pdf = PdfReader(io.BytesIO(result.pdf))
    assert len(pdf.pages) == 2
    assert FIRST_PAGE in pdf.pages[0].extract_text() and SECOND_PAGE in pdf.pages[1].extract_text()
    with zipfile.ZipFile(io.BytesIO(result.svg_zip)) as archive:
        svgs = [archive.read(name).decode("utf-8") for name in archive.namelist()]
    assert FIRST_PAGE in svgs[0] and SECOND_PAGE in svgs[1]
    assert all("data:image/png;base64" in svg for svg in svgs)


def test_the_pages_are_the_chosen_half_year_then_the_next():
    specs = [job.spec for job in page_jobs(_request(period=1), grid=FAST_GRID)]
    assert [(s.year, s.period) for s in specs] == [(2026, 1), (2027, 0)]
    assert specs[0].timeframe.end == specs[1].timeframe.start  # the December 2026 solstice


# --- the half-years to choose from ----------------------------------------------


def _dates(choices):
    return [{k: c[k] for k in ("year", "period", "start", "end")} for c in choices]


def test_upcoming_half_years_start_with_the_one_in_progress():
    choices = upcoming_half_years(-15.78, -47.92, today=date(2026, 12, 4))
    assert len(choices) == 3  # two to choose from (issue #36), each with the next one's dates
    assert _dates(choices[:2]) == [
        {"year": 2026, "period": 1, "start": "2026-06-21", "end": "2026-12-21"},
        {"year": 2027, "period": 0, "start": "2026-12-21", "end": "2027-06-21"},
    ]
    for before, after in zip(choices, choices[1:]):
        assert before["end"] == after["start"]


def test_upcoming_half_years_use_the_local_solstice_dates():
    # Tokyo (UTC+9): the December 2026 solstice, 20:50 UTC on the 21st, is on the 22nd.
    choices = upcoming_half_years(35.71, 139.76, today=date(2026, 12, 21))
    assert _dates(choices)[0] == {"year": 2026, "period": 1, "start": "2026-06-21", "end": "2026-12-22"}


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        (
            "pt-BR",
            {"location": "15.78° S, 47.92° W", "months": "Junho → dezembro", "solstices": "21/06 → 21/12", "none": ""},
        ),
        (
            "en",
            {"location": "15.78° S, 47.92° W", "months": "June → December", "solstices": "Jun 21 → Dec 21", "none": ""},
        ),
    ],
)
def test_upcoming_half_years_carry_each_kind_of_subtitle_in_the_pages_language(lang, expected):
    # Issue #50: the page shows the subtitle the server will write, so it writes none of its own.
    choices = upcoming_half_years(-15.78, -47.92, today=date(2026, 12, 4), lang=lang)
    assert choices[0]["subtitles"] == expected


def test_upcoming_half_years_refuse_an_unknown_language():
    with pytest.raises(ValueError, match="lang"):
        upcoming_half_years(-15.78, -47.92, today=date(2026, 12, 4), lang="de")


def test_upcoming_half_years_stop_at_the_end_of_the_supported_years():
    # The page then offers only Dec 2099 → Jun 2100, the one followed by another.
    choices = upcoming_half_years(-15.78, -47.92, today=date(2099, 12, 25))
    assert [(c["year"], c["period"]) for c in choices] == [(2100, 0), (2100, 1)]


def test_upcoming_half_years_reject_a_place_out_of_range():
    with pytest.raises(ValueError, match="latitude"):
        upcoming_half_years(80.0, 0.0, today=date(2026, 12, 4))


# --- uploaded images ---------------------------------------------------------


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_png_and_jpeg_are_re_encoded_as_png(fmt):
    out = sanitize_image(_png(fmt=fmt))
    assert out.startswith(b"\x89PNG")
    assert Image.open(io.BytesIO(out)).size == (40, 20)


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_a_large_image_is_shrunk_instead_of_rejected(fmt):
    # Issue #39: a 3840 x 3876 compass (the size of the site's own default) was refused.
    out = Image.open(io.BytesIO(sanitize_image(_png(3840, 3876, fmt=fmt))))
    assert max(out.size) == MAX_IMAGE_SIDE
    assert out.size[0] / out.size[1] == pytest.approx(3840 / 3876, rel=0.01)


@pytest.mark.parametrize(
    "data",
    [
        b"not an image",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        _png(fmt="GIF"),
        _png(MAX_IMAGE_PIXELS // 10 + 1, 10, mode="1"),  # a few kB that would decode to a huge image
        b"\x89PNG" + b"0" * MAX_IMAGE_BYTES,
    ],
    ids=["text", "svg", "gif", "too-many-pixels", "too-big"],
)
def test_other_uploads_are_rejected(data):
    with pytest.raises(ValueError, match="image"):
        sanitize_image(data)
