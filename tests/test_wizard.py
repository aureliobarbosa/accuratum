"""The interactive wizard (issue #49): the argv it builds from answers, re-prompts and cancelling."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from geopy.exc import GeocoderTimedOut

from accuratum.cli import _parse_args, main
from accuratum.core.project_io import PROJECT_FILE
from accuratum.wizard import run_wizard

# 2026-12-19 in Brasília: the half-year in progress is Jun -> Dec 2026 (year 2026, period 1).
NOW = datetime(2026, 12, 19, 10, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))


@pytest.fixture(autouse=True)
def _in_tmp_dir_at_fixed_time(tmp_path, monkeypatch):
    """Project folders land in a temp dir; 'the half-year in progress' is fixed."""
    monkeypatch.chdir(tmp_path)
    with patch("accuratum.cli._now", return_value=NOW):
        yield


@pytest.fixture
def nominatim(mocker):
    """The geocoder, mocked (CLAUDE.md § Traps): it finds Belém unless a test says otherwise."""
    cls = mocker.patch("accuratum.location.Nominatim")
    cls.return_value.geocode.return_value = mocker.Mock(
        latitude=-1.4558, longitude=-48.5044, address="Belém, Região Geográfica Imediata de Belém, Pará, Brasil"
    )
    return cls.return_value.geocode


class Session:
    """Scripted answers; records the transcript and the argvs the wizard runs."""

    def __init__(self, answers):
        self._answers = iter(answers)
        self.lines: list[str] = []
        self.runs: list[list[str]] = []

    def ask(self, prompt):
        try:
            answer = next(self._answers)
        except StopIteration:
            raise EOFError from None
        if isinstance(answer, BaseException):
            raise answer
        self.lines.append(prompt + answer)
        return answer

    def say(self, text=""):
        self.lines.append(text)

    def run(self, argv):
        self.runs.append(argv)
        return 0

    @property
    def text(self):
        return "\n".join(self.lines)

    def wizard(self):
        return run_wizard(ask=self.ask, say=self.say, run=self.run)


def test_place_with_all_defaults(nominatim):
    s = Session(["", "belem, brazil", "", "", "", "", "", "", "", ""])

    assert s.wizard() == 0

    assert s.runs == [["belem, brazil", "--year", "2026", "--period", "1"]]
    assert "Belém, Região Geográfica Imediata de Belém, Pará, Brasil" in s.text
    assert "accuratum 'belem, brazil' --year 2026 --period 1" in s.text
    nominatim.assert_called_once_with("belem, brazil")
    _parse_args(s.runs[0])  # the real parser accepts it


def test_coordinates_both_half_years_and_every_option():
    s = Session(
        [
            "2",  # latitude and longitude
            "-15.78, -47.92",
            "4",  # both half-years
            "2027",
            "north",
            "60",
            "pdf",
            "",  # paper: a4
            "My dial",
            "y",  # advanced
            "en",
            "14",
            "20",  # lowest sun altitude (issue #40)
            "",  # run now
        ]
    )

    assert s.wizard() == 0

    common = ["--orientation", "north-up", "--hourline-spacing", "60"]
    tail = ["--paper", "a4", "--title", "My dial", "--label-lang", "en", "--dayline-spacing", "14"]
    tail += ["--min-sun-altitude", "20"]
    assert s.runs == [
        ["--lat-long=-15.78,-47.92", "--year", "2027", "--period", "0", *common]
        + ["-o", "lat-15.78_lon-47.92_2027_p0/accuratum.pdf", *tail],
        ["--lat-long=-15.78,-47.92", "--year", "2027", "--period", "1", *common]
        + ["-o", "lat-15.78_lon-47.92_2027_p1/accuratum.pdf", *tail],
    ]
    for argv in s.runs:
        _parse_args(argv)


@pytest.mark.parametrize(
    "choice,year,expected",
    [("2", "2026", [("2026", "0")]), ("3", "", [("2026", "1")])],
)
def test_one_chosen_half_year(choice, year, expected):
    s = Session(["2", "-15.78,-47.92", choice, year, "", "", "svg", "", "", ""])

    assert s.wizard() == 0

    assert [(argv[2], argv[4]) for argv in s.runs] == expected
    assert s.runs[0][-2:] == ["-o", f"lat-15.78_lon-47.92_{expected[0][0]}_p{expected[0][1]}/accuratum.svg"]


def test_invalid_answers_are_asked_again():
    s = Session(
        [
            "3",  # no such choice
            "2",
            "abc",  # not coordinates
            "80,10",  # beyond ±75°
            "-15.78,-47.92",
            "",
            "east",  # not south or north
            "",
            "25",  # 25 doesn't divide the hour
            "",
            "jpg",
            "",
            "",
            "maybe",  # not yes or no
            "n",
            "",
        ]
    )

    assert s.wizard() == 0

    assert s.runs == [["--lat-long=-15.78,-47.92", "--year", "2026", "--period", "1"]]
    assert "Please answer 1 or 2." in s.text
    assert "75" in s.text
    assert "Please answer south or north." in s.text
    assert "Please answer 15, 20, 30 or 60." in s.text
    assert "Please answer png, pdf or svg." in s.text
    assert "Please answer y or n." in s.text


def test_place_not_found_failed_or_rejected_asks_again(nominatim, mocker):
    far_north = mocker.Mock(latitude=78.22, longitude=15.65, address="Longyearbyen, Svalbard, Norge")
    belem = nominatim.return_value
    nominatim.side_effect = [None, GeocoderTimedOut("slow"), far_north, belem, belem]
    s = Session(["", "xyzzy", "", "x", "", "svalbard", "", "belem", "n", "", "belem, brazil", ""] + [""] * 7)

    assert s.wizard() == 0

    assert s.runs == [["belem, brazil", "--year", "2026", "--period", "1"]]
    assert "Nothing found for 'xyzzy'" in s.text
    assert "search failed" in s.text
    assert "outside" in s.text
    assert "AccuratumError" not in s.text  # find_place's own messages stay hidden


@pytest.mark.parametrize("stop", [EOFError(), KeyboardInterrupt()])
def test_eof_or_ctrl_c_cancels_without_running(stop):
    s = Session(["2", "-15.78,-47.92", stop])

    assert s.wizard() == 1

    assert s.runs == []
    assert "Cancelled" in s.text


def test_declining_to_run_prints_the_command_only():
    s = Session(["2", "-15.78,-47.92", "", "", "", "", "", "", "n"])

    assert s.wizard() == 0

    assert s.runs == []
    assert "accuratum --lat-long=-15.78,-47.92 --year 2026 --period 1" in s.text


@pytest.mark.parametrize("replace,code,force", [("y", 0, True), ("n", 1, False)])
def test_existing_project_folder_asks_before_replacing(replace, code, force):
    Path("lat-15.78_lon-47.92_2026_p1").mkdir()
    Path("lat-15.78_lon-47.92_2026_p1", PROJECT_FILE).write_text("{}")
    s = Session(["2", "-15.78,-47.92", "", "", "", "", "", "", replace, ""])

    assert s.wizard() == code

    assert "lat-15.78_lon-47.92_2026_p1" in s.text
    assert s.runs == ([["--lat-long=-15.78,-47.92", "--year", "2026", "--period", "1", "--force"]] if force else [])


def test_title_starting_with_a_dash_stays_one_argument():
    s = Session(["2", "-15.78,-47.92", "", "", "", "", "-x-", "", ""])

    assert s.wizard() == 0

    assert s.runs[0][-1] == "--title=-x-"
    assert _parse_args(s.runs[0]).title == "-x-"


def test_end_to_end_draws_the_sundial(tmp_path):
    """The wizard's argv through the real CLI, on a coarse grid to keep it fast."""
    coarse = ["--dayline-points", "20", "--dayline-spacing", "30", "--hourline-sampling", "30"]
    answers = ["2", "-15.78,-47.92", "3", "2026", "", "60", "", "", "", ""]
    s = Session(answers)

    code = run_wizard(ask=s.ask, say=s.say, run=lambda argv: main(argv + coarse))

    assert code == 0
    folder = tmp_path / "lat-15.78_lon-47.92_2026_p1"
    assert (folder / PROJECT_FILE).is_file()
    assert (folder / "accuratum.png").is_file()


# --- how the CLI starts the wizard -------------------------------------------


@pytest.mark.parametrize("argv", [["--wizard"], ["-i"]])
def test_wizard_flag_starts_the_wizard(argv):
    with patch("accuratum.wizard.run_wizard", return_value=0) as wizard:
        assert main(argv) == 0
    wizard.assert_called_once_with()


def test_no_arguments_on_a_terminal_starts_the_wizard():
    with (
        patch("accuratum.cli._interactive", return_value=True),
        patch("accuratum.wizard.run_wizard", return_value=0) as wizard,
    ):
        assert main([]) == 0
    wizard.assert_called_once_with()


def test_no_arguments_without_a_terminal_is_still_an_error():
    """Scripts and CI that run a bare `accuratum` get today's error, never a prompt."""
    with (
        patch("accuratum.cli._interactive", return_value=False),
        patch("accuratum.wizard.run_wizard") as wizard,
        pytest.raises(SystemExit, match="location"),
    ):
        main([])
    wizard.assert_not_called()


def test_wizard_flag_refuses_other_arguments(capsys):
    with pytest.raises(SystemExit):
        main(["--wizard", "--year", "2026"])
    assert "--wizard" in capsys.readouterr().err
