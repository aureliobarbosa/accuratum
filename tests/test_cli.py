import json
import shutil
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from accuratum.cli import build_parser, parse_lat_long, parse_rect, resolve_location
from accuratum.core.project_io import DATASET_FILE, PROJECT_FILE, load_project

# Coarse grid args for end-to-end CLI tests — keep the astropy work small.
# Larger day steps reduce how many days get a sunrise, a sunset and a dayline.
FAST_GRID_ARGS = [
    "--dayline-points",
    "20",
    "--hourline-spacing",
    "120",
    "--dayline-spacing",
    "30",
    "--hourline-sampling",
    "30",
]


TZ_SP = ZoneInfo("America/Sao_Paulo")


@pytest.fixture(autouse=True)
def _in_tmp_dir(tmp_path, monkeypatch):
    """Generating runs write a project folder into the current directory."""
    monkeypatch.chdir(tmp_path)


# --- parse_lat_long -----------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        ("10.5,-20.25", (10.5, -20.25)),
        ("(10.5,-20.25)", (10.5, -20.25)),
        (" 10.5 , -20.25 ", (10.5, -20.25)),
        ("(-15.78, -47.92)", (-15.78, -47.92)),
    ],
)
def test_parse_lat_long_accepts_formats(value, expected):
    lat, lon = parse_lat_long(value)
    assert lat == pytest.approx(expected[0])
    assert lon == pytest.approx(expected[1])


@pytest.mark.parametrize("value", ["not-a-pair", "10.5", "a,b", "1,2,3"])
def test_parse_lat_long_rejects_invalid(value):
    with pytest.raises(ValueError):
        parse_lat_long(value)


# --- argument parser ----------------------------------------------------------


def test_parser_accepts_location_positional():
    parser = build_parser()
    args = parser.parse_args(["belem, brazil"])
    assert args.location == "belem, brazil"
    assert args.lat_long is None


def test_parser_accepts_lat_long():
    parser = build_parser()
    args = parser.parse_args(["--lat-long=-15.78,-47.92"])
    assert args.location is None
    assert args.lat_long == (-15.78, -47.92)


def test_parser_accepts_positive_lat_long_without_equals():
    parser = build_parser()
    args = parser.parse_args(["--lat-long", "15.78,47.92"])
    assert args.lat_long == (15.78, 47.92)


def test_parser_rejects_both_location_sources():
    with pytest.raises(SystemExit):
        # Parsing alone is not enough — we enforce mutual exclusion via parser.error
        # in _parse_args; call the top-level entry point that triggers it.
        from accuratum.cli import _parse_args

        _parse_args(["belem", "--lat-long=1,2"])


def test_parser_default_output_is_none_so_it_goes_in_the_project_folder():
    parser = build_parser()
    args = parser.parse_args(["--lat-long=0,0"])
    assert args.output is None


def test_parser_custom_output():
    parser = build_parser()
    args = parser.parse_args(["--lat-long=0,0", "--output", "out.pdf"])
    assert args.output == "out.pdf"


def test_parser_plumb_length_and_period_defaults():
    parser = build_parser()
    args = parser.parse_args(["--lat-long=0,0"])
    assert args.plumb_length == 1.0
    assert (args.year, args.period) == (None, None)  # the half-year in progress


# --- which half-year (issue #5) -------------------------------------------------


def _half_year(now: datetime, *flags: str) -> tuple[int, int, str]:
    """(year, period, default folder) for a run at *now* in Brasília."""
    from accuratum.cli import _default_project_dir, _parse_args, _spec_from_args

    with (
        patch("accuratum.cli.timezone_at", return_value="America/Sao_Paulo"),
        patch("accuratum.cli._now", return_value=now) as clock,
    ):
        spec = _spec_from_args(_parse_args(["--lat-long=-15.6,-47.65", *flags]))
    if "--year" in flags:
        clock.assert_not_called()
    else:
        assert clock.call_args.args == (TZ_SP,)  # the location's clock
    return spec.year, spec.period, str(_default_project_dir(spec))


@pytest.mark.parametrize(
    "now, expected",
    [
        (datetime(2026, 12, 4, 9, tzinfo=TZ_SP), (2026, 1)),  # Jun 2026 → Dec 2026
        (datetime(2026, 12, 21, 1, tzinfo=TZ_SP), (2027, 0)),  # the solstice's date starts the next one
        (datetime(2027, 3, 1, tzinfo=TZ_SP), (2027, 0)),
        (datetime(2027, 6, 21, tzinfo=TZ_SP), (2027, 1)),
    ],
)
def test_without_year_or_period_the_half_year_in_progress(now, expected):
    year, period, folder = _half_year(now)
    assert (year, period) == expected
    assert folder == f"lat-15.60_lon-47.65_{year}_p{period}"


def test_year_alone_keeps_the_december_to_june_half():
    assert _half_year(datetime(2026, 12, 4, tzinfo=TZ_SP), "--year", "2030")[:2] == (2030, 0)


def test_period_alone_is_this_years():
    assert _half_year(datetime(2026, 12, 4, tzinfo=TZ_SP), "--period", "0")[:2] == (2026, 0)


def test_year_and_period_together():
    assert _half_year(datetime(2026, 12, 4, tzinfo=TZ_SP), "--year", "2030", "--period", "1")[:2] == (2030, 1)


def test_parser_grid_defaults_are_the_library_defaults():
    from accuratum.core.spec import GridConfig

    args = build_parser().parse_args(["--lat-long=0,0"])
    grid = GridConfig()
    assert args.dayline_spacing == grid.dayline_day_step_days
    assert args.dayline_points == grid.line_points
    assert args.hourline_spacing == grid.time_step_minutes
    assert args.hourline_sampling == grid.hourline_day_step_days


def test_parser_grid_overrides():
    args = build_parser().parse_args(["--lat-long=0,0", *FAST_GRID_ARGS])
    assert args.dayline_points == 20
    assert args.hourline_spacing == 120
    assert args.dayline_spacing == 30
    assert args.hourline_sampling == 30


# Issue #48: the old names keep working, hidden from --help, with a warning.
DEPRECATED_GRID_FLAGS = [
    ("--line-points", "--dayline-points", "dayline_points"),
    ("--time-step", "--hourline-spacing", "hourline_spacing"),
    ("--dayline-day-step", "--dayline-spacing", "dayline_spacing"),
    ("--hourline-day-step", "--hourline-sampling", "hourline_sampling"),
]


@pytest.mark.parametrize("old,new,dest", DEPRECATED_GRID_FLAGS)
def test_deprecated_grid_flag_still_works(capsys, old, new, dest):
    args = build_parser().parse_args(["--lat-long=0,0", old, "30"])  # valid for every grid flag
    assert getattr(args, dest) == 30
    err = capsys.readouterr().err
    assert old in err and new in err and "deprecated" in err


@pytest.mark.parametrize("old,new,dest", DEPRECATED_GRID_FLAGS)
def test_deprecated_grid_flag_is_hidden_from_help(old, new, dest):
    help_text = build_parser().format_help()
    assert new in help_text
    assert old not in help_text


def test_new_grid_flags_reach_the_spec(tmp_path):
    """Each flag lands in the GridConfig field it names (the library keeps its names)."""
    from accuratum.core.spec import GridConfig

    _generate()
    assert load_project(tmp_path / AUTO_DIR).spec.grid == GridConfig(
        dayline_day_step_days=30, line_points=20, hourline_day_step_days=30, time_step_minutes=120
    )


def test_every_option_has_help():
    """Issue #41: --help describes every argument, positional included."""
    import argparse

    missing = [
        action.option_strings or action.dest
        for action in build_parser()._actions
        if action.help is not argparse.SUPPRESS and not (action.help or "").strip()
    ]
    assert missing == []


OPTION_GROUPS = {
    "Location and time": {"--wizard", "location", "--lat-long", "--year", "--period", "--timezone"},
    "Output": {"--output", "--paper"},
    "Project folders": {"--project-dir", "--force", "--project", "--regenerate"},
    "Texts": {"--title", "--subtitle", "--footer"},
    "Design": {
        "--dayline-color",
        "--hourline-color",
        "--dayline-style",
        "--label-line-color",
        "--label-fontsize",
        "--label-lang",
    },
    "Images": {"--logo", "--logo-rect", "--compass", "--compass-rect"},
    "Geometry and grid": {
        "--plumb-length",
        "--dayline-spacing",
        "--dayline-points",
        "--hourline-spacing",
        "--hourline-sampling",
        "--min-sun-altitude",
        "--orientation",
    },
}


def test_options_are_grouped_by_topic():
    """Issue #46: every argument but --help and --version sits in a named group, in this order."""
    import argparse

    parser = build_parser()
    named = [g for g in parser._action_groups if g.title in OPTION_GROUPS]
    assert [g.title for g in named] == list(OPTION_GROUPS)
    for group in named:
        visible = {
            (a.option_strings[0] if a.option_strings else a.dest)
            for a in group._group_actions
            if a.help is not argparse.SUPPRESS
        }
        assert visible == OPTION_GROUPS[group.title]
    grouped = {id(a) for g in named for a in g._group_actions}
    ungrouped = [a.dest for a in parser._actions if id(a) not in grouped and a.dest not in ("help", "version")]
    assert ungrouped == []


def test_version_prints_the_installed_version_and_exits_0(capsys):
    """Issue #74: `accuratum --version` -> `accuratum X.Y.Z`, from the package metadata."""
    from importlib.metadata import version

    from accuratum.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out == f"accuratum {version('accuratum')}\n"


def test_version_on_a_terminal_does_not_start_the_wizard(capsys):
    """ADR-0014 starts the wizard on a bare run only; --version needs no location either."""
    from accuratum.cli import main

    with (
        patch("accuratum.cli._interactive", return_value=True),
        patch("accuratum.wizard.run_wizard") as wizard,
        patch("accuratum.cli.location_to_latitude_longitude") as geocoder,
        pytest.raises(SystemExit) as exc,
    ):
        main(["--version"])
    assert exc.value.code == 0
    wizard.assert_not_called()
    geocoder.assert_not_called()
    assert capsys.readouterr().out.startswith("accuratum ")


def test_version_sits_beside_help_in_the_top_level_options():
    parser = build_parser()
    (top,) = [g for g in parser._action_groups if g.title == "options"]
    assert {o for a in top._group_actions for o in a.option_strings} == {"-h", "--help", "--version"}


def test_help_ends_with_examples():
    help_text = build_parser().format_help()
    examples = help_text[help_text.index("examples:") :]
    assert 'accuratum "belem, brazil"' in examples
    assert "accuratum --lat-long=-15.78,-47.92" in examples
    assert "--project" in examples
    assert "accuratum --wizard" in examples


# --- resolve_location --------------------------------------------------------


def test_resolve_location_from_lat_long():
    parser = build_parser()
    args = parser.parse_args(["--lat-long=12.5,-34.25"])
    lat, lon = resolve_location(args)
    assert lat == pytest.approx(12.5)
    assert lon == pytest.approx(-34.25)


def test_resolve_location_from_string_uses_geocoder():
    parser = build_parser()
    args = parser.parse_args(["somewhere"])
    with patch(
        "accuratum.cli.location_to_latitude_longitude",
        return_value=(1.1, 2.2),
    ) as mocked:
        lat, lon = resolve_location(args)
    mocked.assert_called_once()
    assert (lat, lon) == (1.1, 2.2)


def test_resolve_location_raises_when_geocoder_returns_none():
    parser = build_parser()
    args = parser.parse_args(["nowhere"])
    with patch("accuratum.cli.location_to_latitude_longitude", return_value=None):
        with pytest.raises(SystemExit):
            resolve_location(args)


def test_resolve_location_requires_any_input():
    parser = build_parser()
    args = parser.parse_args([])
    with pytest.raises(SystemExit):
        resolve_location(args)


# --- timezone resolution -----------------------------------------------------


def test_main_uses_timezonefinder_when_timezone_omitted(tmp_path):
    from accuratum.cli import main

    out = tmp_path / "clock.png"
    with patch("accuratum.cli.timezone_at", return_value="America/Sao_Paulo") as tzf:
        exit_code = main(["--lat-long=-15.6,-47.65", "--output", str(out), *FAST_GRID_ARGS])
    assert exit_code == 0
    tzf.assert_called_once_with(lat=-15.6, lng=-47.65)


def test_main_respects_explicit_timezone_over_timezonefinder(tmp_path):
    from accuratum.cli import main

    out = tmp_path / "clock.png"
    with patch("accuratum.cli.timezone_at") as tzf:
        exit_code = main(
            [
                "--lat-long=-15.6,-47.65",
                "--timezone",
                "UTC",
                "--output",
                str(out),
                *FAST_GRID_ARGS,
            ]
        )
    assert exit_code == 0
    tzf.assert_not_called()


def test_main_falls_back_to_utc_when_timezonefinder_returns_none(tmp_path):
    from accuratum.cli import main

    out = tmp_path / "clock.png"
    with patch("accuratum.cli.timezone_at", return_value=None):
        exit_code = main(["--lat-long=0,0", "--output", str(out), *FAST_GRID_ARGS])
    assert exit_code == 0


@pytest.mark.parametrize("zone", ["Foo/Bar", "../etc/passwd", ""])
def test_unknown_timezone_is_a_clear_error(capsys, zone):
    """Issue #68: an unknown zone exits with a one-line usage error, not a traceback."""
    from accuratum.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--lat-long=-15.78,-47.92", "--timezone", zone])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "--timezone" in err
    assert f"{zone!r}" in err
    assert "Traceback" not in err


# --- logo --------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        ("0.1,0.75,0.12,0.12", (0.1, 0.75, 0.12, 0.12)),
        (" 0.1 , 0.75 , 0.12 , 0.12 ", (0.1, 0.75, 0.12, 0.12)),
        ("(0.1,0.75,0.12,0.12)", (0.1, 0.75, 0.12, 0.12)),
    ],
)
def test_parse_rect_accepts_formats(value, expected):
    assert parse_rect(value) == pytest.approx(expected)


@pytest.mark.parametrize("value", ["0.1,0.75,0.12", "a,b,c,d", "1,2,3,4,5"])
def test_parse_rect_rejects_invalid(value):
    with pytest.raises(ValueError):
        parse_rect(value)


def test_parser_logo_defaults_are_none():
    parser = build_parser()
    args = parser.parse_args(["--lat-long=0,0"])
    assert args.logo is None
    assert args.logo_rect is None


def test_parser_accepts_logo_and_rect(tmp_path):
    parser = build_parser()
    args = parser.parse_args(
        [
            "--lat-long=0,0",
            "--logo",
            "some/logo.png",
            "--logo-rect",
            "0.2,0.8,0.1,0.1",
        ]
    )
    assert args.logo == "some/logo.png"
    assert args.logo_rect == (0.2, 0.8, 0.1, 0.1)


def test_main_fails_when_logo_file_missing(tmp_path):
    from accuratum.cli import main

    missing = tmp_path / "nope.png"
    out = tmp_path / "clock.png"
    with pytest.raises(SystemExit):
        main(
            [
                "--lat-long=0,0",
                "--logo",
                str(missing),
                "--output",
                str(out),
                *FAST_GRID_ARGS,
            ]
        )


# --- end-to-end --------------------------------------------------------------


def test_main_saves_output_image(tmp_path):
    from accuratum.cli import main

    out = tmp_path / "clock.png"
    exit_code = main(["--lat-long=-15.6,-47.65", "--output", str(out), *FAST_GRID_ARGS])

    assert exit_code == 0
    assert out.exists()
    assert out.stat().st_size > 0


# --- vector output formats ---------------------------------------------------


def test_main_saves_svg_through_matplotlib(tmp_path):
    from accuratum.cli import main

    out = tmp_path / "clock.svg"
    exit_code = main(["--lat-long=-15.6,-47.65", "--output", str(out), *FAST_GRID_ARGS])
    assert exit_code == 0
    # Same drawing as the PNG: .svg goes through matplotlib's own writer.
    assert "matplotlib.org" in out.read_text()


def test_canvas_size_flag_is_gone(tmp_path):
    from accuratum.cli import main

    with pytest.raises(SystemExit):
        main(["--lat-long=-15.6,-47.65", "--canvas-size-mm=6000,2000", *FAST_GRID_ARGS])


def test_main_saves_pdf_output(tmp_path):
    from accuratum.cli import main

    out = tmp_path / "clock.pdf"
    exit_code = main(["--lat-long=-15.6,-47.65", "--output", str(out), *FAST_GRID_ARGS])
    assert exit_code == 0
    assert out.exists()
    # PDF magic number — confirms matplotlib's PDF backend ran, not the PNG one.
    assert out.read_bytes().startswith(b"%PDF")


# --- paper size (issue #37) --------------------------------------------------


def test_parser_paper_defaults_to_none_for_a_page_cropped_to_the_drawing():
    assert build_parser().parse_args(["--lat-long=0,0"]).paper is None


def test_parser_paper_takes_a_known_sheet_in_any_case():
    assert build_parser().parse_args(["--lat-long=0,0", "--paper", "A3"]).paper == "a3"
    assert build_parser().parse_args(["--lat-long=0,0", "--paper", "letter"]).paper == "letter"


def test_parser_rejects_an_unknown_paper():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--lat-long=0,0", "--paper", "b5"])


def test_paper_makes_the_pdf_page_that_sheet(tmp_path):
    import re

    from accuratum.cli import main

    _generate()
    assert main(["--project", AUTO_DIR, "-o", "a4.pdf", "--paper", "a4"]) == 0
    (box,) = re.findall(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", (tmp_path / "a4.pdf").read_bytes())
    assert (float(box[0]), float(box[1])) == pytest.approx((297 / 25.4 * 72, 210 / 25.4 * 72), abs=0.01)


# --- project folders ---------------------------------------------------------

LATLONG = "--lat-long=-15.6,-47.65"
AUTO_DIR = "lat-15.60_lon-47.65_2026_p0"


def _generate(*extra):
    from accuratum.cli import main

    with patch("accuratum.cli.timezone_at", return_value="America/Sao_Paulo"):
        return main([LATLONG, "--year", "2026", *FAST_GRID_ARGS, *extra])


def test_generate_creates_auto_named_project_folder(tmp_path):
    assert _generate() == 0
    folder = tmp_path / AUTO_DIR
    assert (folder / PROJECT_FILE).is_file()
    assert (folder / DATASET_FILE).is_file()
    assert (folder / "accuratum.png").is_file()


def test_generate_records_year_and_period(tmp_path):
    _generate("--period", "1")
    spec = load_project(tmp_path / "lat-15.60_lon-47.65_2026_p1").spec
    assert (spec.year, spec.period) == (2026, 1)
    assert (spec.timeframe.start.year, spec.timeframe.start.month) == (2026, 6)
    assert (spec.timeframe.end.year, spec.timeframe.end.month) == (2026, 12)


def test_auto_folder_and_name_from_location_string(tmp_path):
    from accuratum.cli import main

    with (
        patch("accuratum.cli.location_to_latitude_longitude", return_value=(-15.6, -47.65)),
        patch("accuratum.cli.timezone_at", return_value="America/Sao_Paulo"),
    ):
        main(["Planaltina, DF", "--year", "2026", *FAST_GRID_ARGS])
    spec = load_project(tmp_path / "planaltina-df_2026_p0").spec
    assert spec.location.name == "Planaltina, DF"


def test_project_dir_flag_sets_the_folder(tmp_path):
    _generate("--project-dir", "mine")
    assert (tmp_path / "mine" / PROJECT_FILE).is_file()


def test_existing_project_is_not_overwritten_without_force(tmp_path):
    _generate()
    with pytest.raises(SystemExit):
        _generate()
    assert _generate("--force") == 0


def test_project_renders_without_recomputing(tmp_path):
    from accuratum.cli import main

    _generate()
    with patch("accuratum.cli.build_plot", side_effect=AssertionError("recomputed")):
        assert main(["--project", AUTO_DIR, "-o", "b.png"]) == 0
    assert (tmp_path / "b.png").is_file()


def test_project_render_defaults_into_its_folder(tmp_path):
    from accuratum.cli import main

    _generate()
    (tmp_path / AUTO_DIR / "accuratum.png").unlink()
    main(["--project", AUTO_DIR])
    assert (tmp_path / AUTO_DIR / "accuratum.png").is_file()


def test_render_settings_are_saved_and_cli_flags_win(tmp_path):
    _generate("--label-fontsize=9")
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert render["label_fontsize"] == 9.0


def test_line_colors_are_saved_as_hex(tmp_path):
    _generate("--dayline-color=orange", "--hourline-color=#123ABC")
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert (render["dayline_color"], render["hourline_color"]) == ("#ffa500", "#123abc")


def test_line_color_flag_overrides_a_saved_project(tmp_path):
    from accuratum.cli import main

    _generate()
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR, "--hourline-color", "black"])
    hints = save.call_args.args[1]
    assert (hints.dayline_color, hints.hourline_color) == ("#d55e00", "#000000")


def test_dayline_style_is_saved(tmp_path):
    _generate("--dayline-style=solid")
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert render["dayline_style"] == "solid"


def test_dayline_style_flag_overrides_a_saved_project(tmp_path):
    from accuratum.cli import main

    _generate("--dayline-style=solid")
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR, "--dayline-style", "dotted"])
    assert save.call_args.args[1].dayline_style == "dotted"


def test_saved_dayline_style_is_kept_without_the_flag(tmp_path):
    from accuratum.cli import main

    _generate("--dayline-style=solid")
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR])
    assert save.call_args.args[1].dayline_style == "solid"


def test_labels_take_the_line_color_by_default_in_new_projects(tmp_path):
    _generate()
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert render["label_color_from_line"] is True


def test_no_label_line_color_is_saved(tmp_path):
    _generate("--no-label-line-color")
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert render["label_color_from_line"] is False


def test_label_line_color_flag_overrides_a_saved_project(tmp_path):
    from accuratum.cli import main

    _generate("--no-label-line-color")
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR, "--label-line-color"])
    assert save.call_args.args[1].label_color_from_line is True


def test_saved_label_line_color_is_kept_without_the_flag(tmp_path):
    from accuratum.cli import main

    _generate("--no-label-line-color")
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR])
    assert save.call_args.args[1].label_color_from_line is False


def test_no_footer_in_new_projects_by_default(tmp_path):
    _generate()
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert render["footer"] is None


def test_footer_is_saved(tmp_path):
    _generate("--footer=example.org")
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    assert render["footer"] == "example.org"


def test_footer_flag_overrides_a_saved_project_and_empty_removes_it(tmp_path):
    from accuratum.cli import main

    _generate("--footer=example.org")
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR, "--footer", "other.org"])
    assert save.call_args.args[1].footer == "other.org"
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR, "--footer", ""])
    assert not save.call_args.args[1].footer


def test_saved_footer_is_kept_without_the_flag(tmp_path):
    from accuratum.cli import main

    _generate("--footer=example.org")
    with patch("accuratum.cli._save") as save:
        main(["--project", AUTO_DIR])
    assert save.call_args.args[1].footer == "example.org"


def _labels(tmp_path):
    return json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["labels"]


def _label_lang(tmp_path):
    return json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["label_lang"]


def test_date_labels_are_portuguese_by_default(tmp_path):
    """Issue #18: the CLI writes December 21 as 21/12 unless told otherwise."""
    _generate()
    assert _label_lang(tmp_path) == "pt-BR"
    assert "21/12" in {lbl["text"] for lbl in _labels(tmp_path)}


def test_label_lang_flag_sets_the_date_labels_and_is_saved(tmp_path):
    _generate("--label-lang", "en")
    assert _label_lang(tmp_path) == "en"
    assert "Dec 21" in {lbl["text"] for lbl in _labels(tmp_path)}


def test_unknown_label_lang_is_rejected_by_the_cli():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--label-lang", "de"])


def test_label_lang_with_project_needs_regenerate(tmp_path):
    from accuratum.cli import main

    _generate()
    with pytest.raises(SystemExit):
        main(["--project", AUTO_DIR, "--label-lang", "en"])


def test_regenerate_with_label_lang_relabels_and_saves_it(tmp_path):
    from accuratum.cli import main

    _generate()
    main(["--project", AUTO_DIR, "--regenerate", "--label-lang", "en"])
    assert _label_lang(tmp_path) == "en"
    assert "Dec 21" in {lbl["text"] for lbl in _labels(tmp_path)}


def test_regenerate_keeps_the_saved_label_lang(tmp_path):
    from accuratum.cli import main

    _generate("--label-lang", "en")
    main(["--project", AUTO_DIR, "--regenerate"])
    assert _label_lang(tmp_path) == "en"
    assert "Dec 21" in {lbl["text"] for lbl in _labels(tmp_path)}


def test_unknown_dayline_style_is_rejected_by_the_cli():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--dayline-style", "wavy"])


def test_unknown_color_is_rejected():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--dayline-color", "not-a-color"])


def test_default_overlays_are_stored_as_package_paths(tmp_path):
    _generate()
    render = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["render"]
    paths = {o["name"]: o["image_path"] for o in render["overlays"]}
    assert paths == {"logo": "accuratum:fig/unb_basic.jpg", "compass": "accuratum:fig/compass_S.png"}


def test_hand_edited_label_is_rendered(tmp_path):
    from accuratum.cli import main

    _generate()
    path = tmp_path / AUTO_DIR / PROJECT_FILE
    data = json.loads(path.read_text())
    data["labels"].append({"text": "HELLO", "x": 0.0, "y": 1.0})
    path.write_text(json.dumps(data))
    main(["--project", AUTO_DIR, "-o", "b.svg"])
    assert "HELLO" in (tmp_path / "b.svg").read_text()


def _edit_spec(folder, **changes):
    path = folder / PROJECT_FILE
    data = json.loads(path.read_text())
    data["spec"].update(changes)
    path.write_text(json.dumps(data))


def test_edited_spec_is_an_error_until_regenerated(tmp_path):
    from accuratum.cli import main

    _generate()
    _edit_spec(tmp_path / AUTO_DIR, plumb_length=2.0)
    with pytest.raises(SystemExit, match="--regenerate"):
        main(["--project", AUTO_DIR])
    assert main(["--project", AUTO_DIR, "--regenerate"]) == 0
    assert (tmp_path / AUTO_DIR / (PROJECT_FILE + ".bak")).is_file()
    assert load_project(tmp_path / AUTO_DIR).spec.plumb_length == 2.0


def test_regenerate_recomputes_timeframe_from_year_and_period(tmp_path):
    from accuratum.cli import main

    _generate()
    _edit_spec(tmp_path / AUTO_DIR, period=1)
    main(["--project", AUTO_DIR, "--regenerate"])
    assert load_project(tmp_path / AUTO_DIR).spec.timeframe.start.month == 6


def test_project_rejects_location_arguments():
    from accuratum.cli import main

    with pytest.raises(SystemExit):
        main(["--project", "x", LATLONG])


# --- latitude range ----------------------------------------------------------


def test_latitude_out_of_range_is_a_clear_error(tmp_path):
    from accuratum.cli import main

    with patch("accuratum.cli.timezone_at") as tzf, pytest.raises(SystemExit, match="latitude 80.*±"):
        main(["--lat-long=80,15", *FAST_GRID_ARGS])
    tzf.assert_not_called()
    assert not list(tmp_path.iterdir())


# --- title and subtitle ------------------------------------------------------


def test_default_titles_are_saved_and_rendered(tmp_path):
    _generate("-o", "a.svg")
    data = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())
    assert (data["title"], data["subtitle"]) == ("15.60° S, 47.65° W", "2025-12-21 / 2026-06-21")
    svg = (tmp_path / "a.svg").read_text()
    assert "15.60° S, 47.65° W" in svg
    assert "2025-12-21 / 2026-06-21" in svg


def test_given_titles_are_saved_and_rendered_again(tmp_path):
    from accuratum.cli import main

    _generate("--title", "FUP Planaltina", "--subtitle", "Primeiro semestre")
    data = json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())
    assert (data["title"], data["subtitle"]) == ("FUP Planaltina", "Primeiro semestre")
    main(["--project", AUTO_DIR, "-o", "b.svg"])
    svg = (tmp_path / "b.svg").read_text()
    assert "FUP Planaltina" in svg and "Primeiro semestre" in svg


def test_title_flag_with_project_is_for_this_run_only(tmp_path):
    from accuratum.cli import main

    _generate()
    main(["--project", AUTO_DIR, "--title", "Just once", "-o", "b.svg"])
    assert "Just once" in (tmp_path / "b.svg").read_text()
    assert load_project(tmp_path / AUTO_DIR).plot.title == "15.60° S, 47.65° W"


def test_regenerate_keeps_edited_texts_and_updates_default_ones(tmp_path):
    from accuratum.cli import main

    _generate("--title", "Mine")
    _edit_spec(tmp_path / AUTO_DIR, period=1)
    main(["--project", AUTO_DIR, "--regenerate"])
    plot = load_project(tmp_path / AUTO_DIR).plot
    assert (plot.title, plot.subtitle) == ("Mine", "2026-06-21 / 2026-12-21")


def test_package_path_outside_the_package_is_a_clear_error():
    from accuratum.cli import _resolved
    from accuratum.core.hints import Overlay, RenderHints

    hints = RenderHints(overlays=[Overlay(image_path="accuratum:../../x.png", rect=(0, 0, 1, 1), name="logo")])
    with pytest.raises(SystemExit, match="error: logo.*outside the package"):
        _resolved(hints)


@pytest.mark.parametrize(
    "flag,value,bounds",
    [
        ("--dayline-points", "0", "2 to 10000"),
        ("--dayline-spacing", "0", "1 to 183"),
        ("--hourline-sampling", "184", "1 to 183"),
        ("--line-points", "1", "2 to 10000"),  # a deprecated alias is checked the same way
    ],
)
def test_invalid_grid_is_a_usage_error_naming_the_flag(capsys, flag, value, bounds):
    from accuratum.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--lat-long=-15.78,-47.92", "--timezone", "America/Sao_Paulo", flag, value])
    assert exc.value.code == 2
    assert f"argument {flag}: must be an integer from {bounds}, got {value}" in capsys.readouterr().err


HOURLINE_SPACINGS = "1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60, 120, 180, 240"


@pytest.mark.parametrize(
    "flag,value",
    [
        ("--hourline-spacing", "45"),  # issue #47: doesn't divide the hour
        ("--hourline-spacing", "7"),
        ("--hourline-spacing", "90"),
        ("--hourline-spacing", "241"),
        ("--hourline-spacing", "twenty"),
        ("--time-step", "0"),  # the deprecated alias is checked the same way
    ],
)
def test_hourline_spacing_off_the_hour_is_a_usage_error(capsys, flag, value):
    from accuratum.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--lat-long=-15.78,-47.92", "--timezone", "America/Sao_Paulo", flag, value])
    assert exc.value.code == 2
    assert f"argument {flag}: must be one of {HOURLINE_SPACINGS} minutes, got {value}" in capsys.readouterr().err


@pytest.mark.parametrize("minutes", [15, 20, 30, 60])
def test_hourline_spacing_accepts_the_issue_values(minutes):
    """Issue #47: lines every 15, 20, 30 or 60 minutes."""
    args = build_parser().parse_args(["--lat-long=0,0", "--hourline-spacing", str(minutes)])
    assert args.hourline_spacing == minutes


def test_hourline_spacing_help_names_the_allowed_values():
    assert "divides 60" in " ".join(build_parser().format_help().split())


def test_project_with_an_hourline_spacing_off_the_hour_is_a_clear_error(tmp_path):
    """Issue #47: a saved spacing like 45 drew labels off the hour; it is refused, not redrawn."""
    from accuratum.cli import main

    _generate()
    path = tmp_path / AUTO_DIR / PROJECT_FILE
    data = json.loads(path.read_text())
    data["spec"]["grid"]["time_step_minutes"] = 45
    path.write_text(json.dumps(data))
    with pytest.raises(SystemExit, match="error: .*project.json: time_step_minutes must be one of"):
        main(["--project", AUTO_DIR, "--regenerate"])


@pytest.mark.parametrize("regenerate", [[], ["--regenerate"]])
def test_invalid_spec_in_a_project_is_a_clear_error(tmp_path, regenerate):
    from accuratum.cli import main

    _generate()
    _edit_spec(tmp_path / AUTO_DIR, year=3000)
    with pytest.raises(SystemExit, match="error: .*project.json: year"):
        main(["--project", AUTO_DIR, *regenerate])


# --- orientation (issue #51) ----------------------------------------------------


def _compass(tmp_path, folder=AUTO_DIR) -> str:
    render = json.loads((tmp_path / folder / PROJECT_FILE).read_text())["render"]
    return {o["name"]: o["image_path"] for o in render["overlays"]}["compass"]


def test_orientation_defaults_to_south_up_and_rejects_other_values():
    assert build_parser().parse_args([]).orientation is None
    assert build_parser().parse_args(["--orientation", "north-up"]).orientation == "north-up"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--orientation", "north"])


def test_generate_south_up_by_default(tmp_path):
    from accuratum.defaults.overlays import COMPASS_IMAGES

    _generate()
    assert load_project(tmp_path / AUTO_DIR).spec.orientation == "south_up"
    assert _compass(tmp_path) == COMPASS_IMAGES["south_up"]


def test_generate_north_up_saves_it_in_the_spec_with_the_north_up_compass(tmp_path):
    from accuratum.defaults.overlays import COMPASS_IMAGES

    _generate("--orientation", "north-up")
    assert load_project(tmp_path / AUTO_DIR).spec.orientation == "north_up"
    assert _compass(tmp_path) == COMPASS_IMAGES["north_up"]


def test_a_compass_given_by_flag_is_used_as_given_in_north_up(tmp_path):
    from accuratum.defaults.overlays import resolve_image_path

    mine = tmp_path / "mine.png"
    mine.write_bytes(open(resolve_image_path("accuratum:fig/compass_S.png"), "rb").read())
    _generate("--orientation", "north-up", "--compass", str(mine))
    assert (tmp_path / AUTO_DIR / _compass(tmp_path)).read_bytes() == mine.read_bytes()


def test_orientation_with_project_needs_regenerate(tmp_path):
    from accuratum.cli import main

    _generate()
    with pytest.raises(SystemExit):
        main(["--project", AUTO_DIR, "--orientation", "north-up"])


def test_regenerate_with_orientation_turns_the_drawing_and_its_compass(tmp_path):
    import numpy as np

    from accuratum.cli import main
    from accuratum.defaults.overlays import COMPASS_IMAGES

    _generate()
    south = load_project(tmp_path / AUTO_DIR).plot
    main(["--project", AUTO_DIR, "--regenerate", "--orientation", "north-up"])
    north = load_project(tmp_path / AUTO_DIR)
    assert north.spec.orientation == "north_up"
    assert _compass(tmp_path) == COMPASS_IMAGES["north_up"]
    np.testing.assert_allclose(north.plot.polylines[0].xs, -south.polylines[0].xs)


def _set_compass(folder, path):
    data = json.loads((folder / PROJECT_FILE).read_text())
    for overlay in data["render"]["overlays"]:
        if overlay["name"] == "compass":
            overlay["image_path"] = path
    (folder / PROJECT_FILE).write_text(json.dumps(data))


def test_a_project_with_the_retired_rosa_compass_still_renders(tmp_path):
    from accuratum.cli import main

    _generate()
    _set_compass(tmp_path / AUTO_DIR, "accuratum:fig/rosa.png")
    assert main(["--project", AUTO_DIR, "-o", "old.png"]) == 0
    assert (tmp_path / "old.png").is_file()


def test_regenerate_replaces_a_retired_bundled_compass(tmp_path):
    from accuratum.cli import main
    from accuratum.defaults.overlays import COMPASS_IMAGES

    _generate()
    _set_compass(tmp_path / AUTO_DIR, "accuratum:fig/rosa.png")
    main(["--project", AUTO_DIR, "--regenerate"])
    assert _compass(tmp_path) == COMPASS_IMAGES["south_up"]


def test_regenerate_after_editing_the_orientation_swaps_the_default_compass(tmp_path):
    from accuratum.cli import main
    from accuratum.defaults.overlays import COMPASS_IMAGES

    _generate("--orientation", "north-up")
    _edit_spec(tmp_path / AUTO_DIR, orientation="south_up")
    main(["--project", AUTO_DIR, "--regenerate"])
    assert _compass(tmp_path) == COMPASS_IMAGES["south_up"]


# --- the horizon cut (issue #40) --------------------------------------------------


def test_min_sun_altitude_defaults_to_the_library_cut():
    from accuratum.core.spec import GridConfig

    assert build_parser().parse_args(["--lat-long=0,0"]).min_sun_altitude == GridConfig().horizon_degrees


@pytest.mark.parametrize("value, expected", [("10", 10.0), ("22.5", 22.5), ("30", 30.0)])
def test_min_sun_altitude_accepts_10_to_30_degrees(value, expected):
    assert build_parser().parse_args(["--min-sun-altitude", value]).min_sun_altitude == expected


@pytest.mark.parametrize("value", ["9.9", "0", "-5", "30.5", "nan", "inf", "high"])
def test_min_sun_altitude_outside_10_to_30_is_a_usage_error(capsys, value):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args([f"--min-sun-altitude={value}"])
    assert exc.value.code == 2
    assert f"argument --min-sun-altitude: must be a number from 10 to 30 degrees, got {value}" in (
        capsys.readouterr().err
    )


def test_min_sun_altitude_is_saved_in_the_spec(tmp_path):
    _generate("--min-sun-altitude", "20")
    assert load_project(tmp_path / AUTO_DIR).spec.grid.horizon_degrees == 20.0


def test_min_sun_altitude_help_says_what_it_does():
    help_text = " ".join(build_parser().format_help().split())
    assert "--min-sun-altitude DEGREES" in help_text
    assert "shorter shadows" in help_text


# --- portable project folders (issue #60) -------------------------------------


def _bundled_copy(tmp_path, name="mine.png"):
    from accuratum.defaults.overlays import resolve_image_path

    mine = tmp_path / "elsewhere" / name
    mine.parent.mkdir(exist_ok=True)
    mine.write_bytes(open(resolve_image_path("accuratum:fig/compass_S.png"), "rb").read())
    return mine


def _logo(tmp_path, folder=AUTO_DIR) -> str:
    render = json.loads((tmp_path / folder / PROJECT_FILE).read_text())["render"]
    return {o["name"]: o["image_path"] for o in render["overlays"]}["logo"]


def test_a_folder_with_a_custom_logo_renders_after_it_is_moved(tmp_path):
    from accuratum.cli import main

    mine = _bundled_copy(tmp_path)
    _generate("--logo", str(mine))
    assert _logo(tmp_path) == "images/logo.png"
    mine.unlink()
    shutil.move(tmp_path / AUTO_DIR, tmp_path / "moved")
    assert main(["--project", "moved", "-o", "again.png"]) == 0
    assert (tmp_path / "again.png").is_file()


def test_regenerate_copies_an_old_absolute_image_into_the_folder(tmp_path):
    from accuratum.cli import main

    mine = _bundled_copy(tmp_path)
    _generate()
    _set_logo(tmp_path / AUTO_DIR, str(mine))
    main(["--project", AUTO_DIR, "--regenerate"])
    assert _logo(tmp_path) == "images/logo.png"
    assert (tmp_path / AUTO_DIR / "images" / "logo.png").read_bytes() == mine.read_bytes()


def test_regenerate_with_a_missing_old_image_is_a_clear_error(tmp_path):
    from accuratum.cli import main

    _generate()
    _set_logo(tmp_path / AUTO_DIR, str(tmp_path / "gone.png"))
    with pytest.raises(SystemExit, match="error: logo file not found: .*gone.png"):
        main(["--project", AUTO_DIR, "--regenerate"])


@pytest.mark.parametrize("regenerate", [[], ["--regenerate"]])
def test_an_image_path_leading_out_of_the_folder_is_refused(tmp_path, regenerate):
    from accuratum.cli import main

    _bundled_copy(tmp_path)
    _generate()
    _set_logo(tmp_path / AUTO_DIR, "../elsewhere/mine.png")
    with pytest.raises(SystemExit, match="error: .*project.json: logo image .* outside the project folder"):
        main(["--project", AUTO_DIR, *regenerate])


# --- --project DIR --logo X saves the image (#60 follow-up) -------------------


def _overlay(tmp_path, name, key="image_path", folder=AUTO_DIR):
    render = json.loads((tmp_path / folder / PROJECT_FILE).read_text())["render"]
    return {o["name"]: o[key] for o in render["overlays"]}[name]


def test_a_logo_given_with_project_is_saved_in_its_folder(tmp_path):
    from accuratum.cli import main

    mine = _bundled_copy(tmp_path)
    _generate()
    assert main(["--project", AUTO_DIR, "--logo", str(mine), "-o", "a.png"]) == 0
    assert _logo(tmp_path) == "images/logo.png"
    assert (tmp_path / AUTO_DIR / "images" / "logo.png").read_bytes() == mine.read_bytes()
    mine.unlink()
    assert main(["--project", AUTO_DIR, "-o", "b.png"]) == 0


def test_a_compass_given_with_project_is_saved_in_its_folder(tmp_path):
    from accuratum.cli import main

    mine = _bundled_copy(tmp_path, "rose.jpg")
    _generate()
    main(["--project", AUTO_DIR, "--compass", str(mine)])
    assert _overlay(tmp_path, "compass") == "images/compass.jpg"
    assert _logo(tmp_path) == "accuratum:fig/unb_basic.jpg"


def test_a_replaced_logo_copy_is_deleted_from_the_folder(tmp_path):
    from accuratum.cli import main

    _generate("--logo", str(_bundled_copy(tmp_path, "first.png")))
    main(["--project", AUTO_DIR, "--logo", str(_bundled_copy(tmp_path, "second.jpg"))])
    assert _logo(tmp_path) == "images/logo.jpg"
    assert sorted(p.name for p in (tmp_path / AUTO_DIR / "images").iterdir()) == ["logo.jpg"]


def test_a_bundled_logo_given_by_name_is_saved_as_a_package_path(tmp_path):
    from accuratum.cli import main

    _generate("--logo", str(_bundled_copy(tmp_path)))
    assert main(["--project", AUTO_DIR, "--logo", "accuratum:fig/logo.png", "-o", "a.png"]) == 0
    assert _logo(tmp_path) == "accuratum:fig/logo.png"
    assert not (tmp_path / AUTO_DIR / "images").exists()


def test_saving_a_logo_keeps_hand_edits_and_the_rest_of_the_project(tmp_path):
    from accuratum.cli import main

    _generate()
    path = tmp_path / AUTO_DIR / PROJECT_FILE
    data = json.loads(path.read_text())
    data["title"] = "Edited by hand"
    data["labels"][0]["hidden"] = True
    data["labels"][0]["x"] = 1.2345
    path.write_text(json.dumps(data))
    main(["--project", AUTO_DIR, "--logo", str(_bundled_copy(tmp_path))])
    saved = json.loads(path.read_text())
    assert saved["title"] == "Edited by hand"
    assert saved["labels"][0] == data["labels"][0]
    assert {k: v for k, v in saved.items() if k not in ("render", "version")} == {
        k: v for k, v in data.items() if k not in ("render", "version")
    }


def test_other_render_flags_with_project_are_still_for_that_run_only(tmp_path):
    from accuratum.cli import main

    _generate()
    before = (tmp_path / AUTO_DIR / PROJECT_FILE).read_text()
    main(["--project", AUTO_DIR, "--logo-rect", "0.1,0.1,0.2,0.2", "--label-fontsize", "11", "--title", "Once"])
    assert (tmp_path / AUTO_DIR / PROJECT_FILE).read_text() == before


def test_a_logo_rect_given_with_a_logo_is_not_saved(tmp_path):
    from accuratum.cli import main

    _generate()
    rect = _overlay(tmp_path, "logo", "rect")
    main(["--project", AUTO_DIR, "--logo", str(_bundled_copy(tmp_path)), "--logo-rect", "0.1,0.1,0.2,0.2"])
    assert _overlay(tmp_path, "logo", "rect") == rect


def test_a_missing_logo_with_project_is_a_clear_error_and_changes_nothing(tmp_path):
    from accuratum.cli import main

    _generate()
    before = (tmp_path / AUTO_DIR / PROJECT_FILE).read_text()
    with pytest.raises(SystemExit, match="error: logo file not found: .*gone.png"):
        main(["--project", AUTO_DIR, "--logo", "gone.png"])
    assert (tmp_path / AUTO_DIR / PROJECT_FILE).read_text() == before


def test_regenerate_with_a_logo_saves_it(tmp_path):
    from accuratum.cli import main

    _generate()
    main(["--project", AUTO_DIR, "--regenerate", "--logo", str(_bundled_copy(tmp_path))])
    assert _logo(tmp_path) == "images/logo.png"


@pytest.mark.parametrize("extra", [["--regenerate"], ["--logo", "accuratum:fig/logo.png"]])
def test_a_format_2_project_is_upgraded_to_3_when_written_back(tmp_path, extra):
    from accuratum.cli import main

    _generate()
    _set_version(tmp_path / AUTO_DIR, 2)
    assert main(["--project", AUTO_DIR, *extra]) == 0
    assert json.loads((tmp_path / AUTO_DIR / PROJECT_FILE).read_text())["version"] == 3


@pytest.mark.parametrize("extra", [[], ["--regenerate"], ["--logo", "accuratum:fig/logo.png"]])
def test_a_project_from_a_newer_accuratum_is_refused_and_left_alone(tmp_path, extra):
    from accuratum.cli import main

    _generate()
    _set_version(tmp_path / AUTO_DIR, 4)
    before = (tmp_path / AUTO_DIR / PROJECT_FILE).read_text()
    with pytest.raises(SystemExit, match="newer accuratum .* Upgrade accuratum"):
        main(["--project", AUTO_DIR, *extra])
    assert (tmp_path / AUTO_DIR / PROJECT_FILE).read_text() == before
    assert not (tmp_path / AUTO_DIR / (PROJECT_FILE + ".bak")).exists()


def _set_version(folder, version):
    data = json.loads((folder / PROJECT_FILE).read_text())
    data["version"] = version
    (folder / PROJECT_FILE).write_text(json.dumps(data))


def test_image_help_says_what_project_saves():
    help_text = " ".join(build_parser().format_help().split())
    assert "With --project, --logo and --compass are saved in the project" in help_text
    assert "--logo-rect and --compass-rect apply to this run only" in help_text


def _set_logo(folder, path):
    data = json.loads((folder / PROJECT_FILE).read_text())
    for overlay in data["render"]["overlays"]:
        if overlay["name"] == "logo":
            overlay["image_path"] = path
    (folder / PROJECT_FILE).write_text(json.dumps(data))
