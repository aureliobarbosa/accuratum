"""Usage counters (issue #54, ADR-0016): one JSON line per event, nothing personal."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from accuratum_web.sundial import PageTexts, SundialRequest
from accuratum_web.usage import EVENTS, lat_band, record, sundial_fields

REQUEST = SundialRequest(
    lat=-15.78,
    lon=-47.92,
    year=2026,
    period=0,
    dayline_color="#d55e00",
    hourline_color="#0072b2",
    pages=(PageTexts("Casa da Ana", "Rua X"), PageTexts("Casa da Ana", "Rua X")),
    lang="pt-BR",
    paper="a4",
)


def _lines(capsys) -> list[dict]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_an_event_is_one_json_line_cloud_logging_reads_as_info(capsys):
    record("download", format="pdf")
    assert _lines(capsys) == [{"severity": "INFO", "event": "download", "format": "pdf"}]


def test_a_generated_sundial_logs_only_coarse_fields(capsys):
    record("sundial_generated", **sundial_fields(REQUEST))
    (line,) = _lines(capsys)
    assert line == {
        "severity": "INFO",
        "event": "sundial_generated",
        "lang": "pt-BR",
        "paper": "a4",
        "hemisphere": "S",
        "lat_band": "15-30",
    }


def test_nothing_personal_reaches_the_log(capsys):
    # A field passed by mistake is dropped, not logged: the schema is the whitelist.
    record("sundial_generated", **sundial_fields(REQUEST), lat="-15.78", ip="203.0.113.7", title="Casa da Ana")
    out = capsys.readouterr().out
    for secret in ("15.78", "47.92", "203.0.113.7", "Casa da Ana", "Rua X"):
        assert secret not in out


def test_every_event_has_a_fixed_set_of_fields():
    assert EVENTS == {
        "sundial_generated": ("lang", "paper", "hemisphere", "lat_band"),
        "sundial_refused": ("reason",),
        "download": ("format",),
    }


@pytest.mark.parametrize(
    "lat, band",
    [(0.0, "0-15"), (14.99, "0-15"), (-15.0, "15-30"), (44.9, "30-45"), (-60.0, "60-75"), (75.0, "60-75")],
)
def test_latitudes_are_counted_in_15_degree_bands(lat, band):
    assert lat_band(lat) == band


def test_the_equator_counts_as_north():
    assert sundial_fields(REQUEST)["hemisphere"] == "S"
    equator = replace(REQUEST, lat=0.0)
    assert sundial_fields(equator)["hemisphere"] == "N"


def test_an_unknown_event_is_not_logged(capsys):
    record("visitor_ip", ip="203.0.113.7")
    assert capsys.readouterr().out == ""


def test_a_broken_log_never_breaks_the_request(monkeypatch):
    class Broken:
        def write(self, _):
            raise OSError("stdout closed")

        def flush(self):
            raise OSError("stdout closed")

    monkeypatch.setattr("sys.stdout", Broken())
    record("download", format="svg")  # no exception


def test_the_server_writes_no_access_log_so_the_app_logs_no_ip():
    # uvicorn's access log would print each visitor's address (--proxy-headers
    # reads it from X-Forwarded-For); Cloud Run's own request log covers requests.
    dockerfile = (Path(__file__).parents[2] / "Dockerfile").read_text(encoding="utf-8")
    cmd = dockerfile[dockerfile.index("CMD [") :]
    assert "exec uvicorn" in cmd and "--no-access-log" in cmd
