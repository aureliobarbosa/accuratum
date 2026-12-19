import base64
import io
import json
import zipfile
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from accuratum.core.spec import GridConfig
from accuratum.defaults.overlays import DEFAULT_OVERLAYS, resolve_image_path
from accuratum_web.app import MAX_REQUEST_BYTES, app, create_app
from accuratum_web.sundial import PAPERS

FAST_GRID = GridConfig(dayline_day_step_days=30, line_points=20, hourline_day_step_days=10, time_step_minutes=60)

FORM = {
    "lat": "-15.78",
    "lon": "-47.92",
    "year": "2026",
    "period": "0",
    "title": "UnB",
    "subtitle_kind": "solstices",
    "design": "classic",
    "orientation": "south_up",
    "logo_choice": "unb",
    "compass_choice": "standard",
}
NO_UPLOADS = {"logo": None, "compass": None}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(grid=FAST_GRID, workers=0, rate_limit=(1000, 60.0))) as c:
        yield c


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


def test_health():
    with TestClient(app) as c:
        response = c.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "site": version("accuratum-web"),
        "library": version("accuratum"),
    }


def test_sundial_returns_two_pngs_a_pdf_and_a_zip_of_two_svgs(client):
    form = {**FORM, "logo_choice": "custom"}
    response = client.post("/api/sundial", data=form, files={"logo": ("logo.png", _png(), "image/png")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert [base64.b64decode(p)[:4] for p in body["pngs"]] == [b"\x89PNG", b"\x89PNG"]
    assert list(body["pdfs"]) == list(PAPERS)  # every sheet: the paper is chosen at the download (issue #50)
    assert all(base64.b64decode(pdf)[:4] == b"%PDF" for pdf in body["pdfs"].values())
    assert "pdf" not in body  # only for a page that still sends its paper
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(body["svg_zip"]))) as archive:
        assert [name.endswith(".svg") for name in archive.namelist()] == [True, True]


@pytest.mark.parametrize(
    "changes",
    [
        {"design": "red"},
        {"subtitle_kind": "free text"},
        {"orientation": "north-up"},
        {"logo_choice": "/etc/passwd"},
        {"compass_choice": "unb"},
        {"logo_choice": "custom"},  # without its upload
        {"lat": "80"},
        {"lat": "nan"},
        {"year": "3000"},
        {"period": "2"},
        {"year": "2100", "period": "1"},  # the second page would be Dec 2100 → Jun 2101
        {"title": "x" * 81},
        {"lang": "de"},
    ],
)
def test_invalid_input_is_a_422_with_a_message(client, changes):
    response = client.post("/api/sundial", data={**FORM, **changes})
    assert response.status_code == 422
    assert response.json()["detail"]


def test_the_form_names_the_first_half_year():
    from accuratum_web.app import _request_from_form

    request = _request_from_form({**FORM, "year": "2026", "period": "1"}, NO_UPLOADS)
    assert request.half_years == ((2026, 1), (2027, 0))


def test_the_form_carries_the_design_texts_and_images():
    from accuratum_web.app import _request_from_form

    form = {
        **FORM,
        "design": "grey",
        "title": "Escola",
        "subtitle_kind": "months",
        "orientation": "north_up",
        "logo_choice": "accuratum",
        "compass_choice": "custom",
    }
    request = _request_from_form(form, {"logo": None, "compass": _png()})
    assert (request.design, request.title, request.subtitle_kind) == ("grey", "Escola", "months")
    assert (request.orientation, request.logo_choice, request.compass_choice) == ("north_up", "accuratum", "custom")
    assert request.compass == _png()


def test_a_page_cached_from_before_the_redesign_still_gets_its_sundial():
    # Issue #50: an older page sends colors and four texts, and its images only when custom.
    from accuratum_web.app import _request_from_form

    old = {
        **{k: FORM[k] for k in ("lat", "lon", "year", "period")},
        "dayline_color": "#123456",
        "hourline_color": "#654321",
        "title0": "UnB",
        "subtitle0": "dez–jun",
        "title1": "UnB",
        "subtitle1": "jun–dez",
    }
    request = _request_from_form(old, {"logo": _png(), "compass": None})
    assert (request.design, request.title, request.subtitle_kind) == ("classic", "UnB", "solstices")
    assert (request.orientation, request.logo_choice, request.compass_choice) == ("south_up", "custom", "standard")


def test_a_page_cached_from_before_the_period_field_gets_its_years_two_halves():
    # Older pages sent only the year and got Dec→Jun and Jun→Dec of it.
    from accuratum_web.app import _request_from_form

    form = {k: v for k, v in FORM.items() if k != "period"}
    assert _request_from_form(form, NO_UPLOADS).half_years == ((2026, 0), (2026, 1))


# --- the half-years to choose from ----------------------------------------------


def test_half_years_lists_the_one_in_progress_first(client):
    now = datetime(2026, 12, 4, 10, tzinfo=ZoneInfo("America/Sao_Paulo"))
    with patch("accuratum_web.sundial._now", return_value=now):
        response = client.get("/api/half-years", params={"lat": "-15.78", "lon": "-47.92"})
    assert response.status_code == 200, response.text
    choices = response.json()["half_years"]
    assert {k: choices[0][k] for k in ("year", "period", "start", "end")} == {
        "year": 2026,
        "period": 1,
        "start": "2026-06-21",
        "end": "2026-12-21",
    }
    assert [(c["year"], c["period"]) for c in choices[1:3]] == [(2027, 0), (2027, 1)]


def test_half_years_carry_the_subtitles_in_the_pages_language(client):
    params = {"lat": "-15.78", "lon": "-47.92", "lang": "en"}
    subtitles = client.get("/api/half-years", params=params).json()["half_years"][0]["subtitles"]
    assert set(subtitles) == {"location", "months", "solstices", "none"}
    assert subtitles["location"] == "15.78° S, 47.92° W"
    assert subtitles["none"] == ""
    pt = client.get("/api/half-years", params={"lat": "-15.78", "lon": "-47.92"}).json()["half_years"][0]
    assert pt["subtitles"]["months"] in ("Junho → dezembro", "Dezembro → junho")  # pt-BR by default


@pytest.mark.parametrize(
    "params",
    [{"lat": "80", "lon": "0"}, {"lat": "nan", "lon": "0"}, {"lat": "-15.78"}, {"lat": "0", "lon": "0", "lang": "de"}],
)
def test_half_years_for_a_bad_place_is_a_422(client, params):
    response = client.get("/api/half-years", params=params)
    assert response.status_code == 422
    assert response.json()["detail"]


def test_missing_field_is_a_422(client):
    form = {k: v for k, v in FORM.items() if k != "lat"}
    assert client.post("/api/sundial", data=form).status_code == 422


def test_the_form_carries_the_label_language():
    from accuratum_web.app import _request_from_form

    assert _request_from_form({**FORM, "lang": "en"}, NO_UPLOADS).lang == "en"
    assert _request_from_form(FORM, NO_UPLOADS).lang == "pt-BR"  # an older page sends none


def test_a_page_cached_before_the_paper_moved_gets_its_pdf(client):
    # Until issue #50 the details form sent the paper and the page read "pdf".
    body = client.post("/api/sundial", data={**FORM, "paper": "letter"}).json()
    assert body["pdf"] == body["pdfs"]["letter"]


def test_unknown_paper_is_a_422(client):
    response = client.post("/api/sundial", data={**FORM, "paper": "../../etc"})
    assert response.status_code == 422
    assert "paper" in response.json()["detail"]


def test_bad_upload_is_a_422(client):
    form = {**FORM, "compass_choice": "custom"}
    response = client.post("/api/sundial", data=form, files={"compass": ("x.svg", b"<svg/>", "image/svg+xml")})
    assert response.status_code == 422
    assert "image" in response.json()["detail"]


def test_the_default_compass_can_be_uploaded_back(client):
    # Issue #39: the site's own compass (3840 x 3876 px) was refused as too wide.
    compass = Path(resolve_image_path(DEFAULT_OVERLAYS["compass"].image_path)).read_bytes()
    form = {**FORM, "compass_choice": "custom"}
    response = client.post("/api/sundial", data=form, files={"compass": ("compass.png", compass, "image/png")})
    assert response.status_code == 200, response.text


def test_oversized_request_is_a_413(client):
    big = b"0" * (MAX_REQUEST_BYTES + 1)
    response = client.post("/api/sundial", data=FORM, files={"logo": ("logo.png", big, "image/png")})
    assert response.status_code == 413


def test_slow_request_times_out_with_a_504():
    with TestClient(create_app(grid=FAST_GRID, workers=0, timeout_seconds=0.01)) as c:
        response = c.post("/api/sundial", data=FORM)
    assert response.status_code == 504


def test_parallel_workers_give_the_same_pages():
    with TestClient(create_app(grid=FAST_GRID, workers=2)) as c:
        response = c.post("/api/sundial", data=FORM)
    assert response.status_code == 200, response.text
    assert len(response.json()["pngs"]) == 2


def test_workers_start_and_import_with_the_server():
    # Issue #6: otherwise the first visitor waits for two processes to
    # start and import astropy and matplotlib.
    with TestClient(create_app(grid=FAST_GRID, workers=2)) as c:
        executor = c.app.state.executor
        assert len(executor._processes) == 2
        assert all(f.result(timeout=120) for f in c.app.state.warm_up)


# --- security headers, rate limit, static page -------------------------------


def test_security_headers_on_every_response(client):
    for path in ("/api/health", "/"):
        headers = client.get(path).headers
        csp = headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "object-src 'none'" in csp
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_csp_allows_only_the_map_tiles_and_place_search():
    from accuratum_web.app import CSP

    assert "img-src 'self' data: https://tile.openstreetmap.org" in CSP
    assert "connect-src 'self' https://nominatim.openstreetmap.org" in CSP
    assert "unsafe-inline" not in CSP and "unsafe-eval" not in CSP


def test_sundial_requests_are_rate_limited_per_client():
    with TestClient(create_app(grid=FAST_GRID, workers=0, rate_limit=(1, 60.0))) as c:
        assert c.post("/api/sundial", data=FORM).status_code == 200
        response = c.post("/api/sundial", data=FORM)
        assert response.status_code == 429
        assert c.get("/api/health").status_code == 200  # only the costly route is limited


def test_behind_firebase_hosting_the_client_is_the_fastly_client_ip():
    # Firebase Hosting's CDN is the one calling Cloud Run, so every visitor
    # shares X-Forwarded-For's first entry; Fastly-Client-Ip tells them apart.
    proxy = {"x-forwarded-for": "203.0.113.1"}
    with TestClient(create_app(grid=FAST_GRID, workers=0, rate_limit=(1, 60.0))) as c:
        first = c.post("/api/sundial", data=FORM, headers={**proxy, "fastly-client-ip": "198.51.100.1"})
        second = c.post("/api/sundial", data=FORM, headers={**proxy, "fastly-client-ip": "198.51.100.2"})
        again = c.post("/api/sundial", data=FORM, headers={**proxy, "fastly-client-ip": "198.51.100.1"})
    assert [first.status_code, second.status_code, again.status_code] == [200, 200, 429]


def test_the_page_is_served_at_the_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize(
    "name, magic",
    [
        ("logo", b"\xff\xd8"),
        ("compass_S", b"\x89PNG"),
        ("compass_N", b"\x89PNG"),
        ("compass", b"\x89PNG"),  # a page cached from before the north-up compass (issue #50)
        ("accuratum", b"\x89PNG"),
    ],
)
def test_package_images_are_served(client, name, magic):
    response = client.get(f"/api/image/{name}")
    assert response.status_code == 200
    assert response.content.startswith(magic)


def test_each_compass_is_served_by_its_file_name():
    # The route names the bundled file, so the two can't be confused (issue #50).
    from accuratum.defaults.overlays import COMPASS_IMAGES
    from accuratum_web.app import PACKAGE_IMAGES

    for path in COMPASS_IMAGES.values():
        assert PACKAGE_IMAGES[Path(path).stem] == path
    assert "compass_north_up" not in PACKAGE_IMAGES


def test_only_the_named_images_are_served(client):
    assert client.get("/api/image/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/image/unknown").status_code == 404


# --- usage counters (issue #54, ADR-0016) -------------------------------------


def _events(out: str) -> list[dict]:
    """The usage events in captured stdout; every line there must be one."""
    return [json.loads(line) for line in out.splitlines()]


def test_a_drawn_sundial_is_counted_without_place_or_texts(client, capsys):
    capsys.readouterr()
    assert client.post("/api/sundial", data=FORM).status_code == 200
    out = capsys.readouterr().out
    assert _events(out) == [
        {
            "severity": "INFO",
            "event": "sundial_generated",
            "lang": "pt-BR",
            "design": "classic",
            "orientation": "south_up",
            "hemisphere": "S",
            "lat_band": "15-30",
        }
    ]
    for secret in (FORM["lat"], FORM["lon"], FORM["title"], "testclient"):
        assert secret not in out


@pytest.mark.parametrize(
    "make_app, reason",
    [
        (lambda: create_app(grid=FAST_GRID, workers=0, rate_limit=(0, 60.0)), "rate_limited"),
        (lambda: create_app(grid=FAST_GRID, workers=0, timeout_seconds=0.01), "busy"),
    ],
)
def test_a_refused_sundial_is_counted_with_its_reason(make_app, reason, capsys):
    with TestClient(make_app()) as c:
        capsys.readouterr()
        assert c.post("/api/sundial", data=FORM).status_code in (429, 504)
        assert _events(capsys.readouterr().out) == [{"severity": "INFO", "event": "sundial_refused", "reason": reason}]


def test_an_invalid_sundial_is_counted_without_the_message(client, capsys):
    capsys.readouterr()
    assert client.post("/api/sundial", data={**FORM, "title": "Casa da Ana" * 10}).status_code == 422
    out = capsys.readouterr().out
    assert _events(out) == [{"severity": "INFO", "event": "sundial_refused", "reason": "invalid"}]
    assert "Casa da Ana" not in out


@pytest.mark.parametrize(
    "body, fields",
    [
        ("pdf:a4", {"format": "pdf", "paper": "a4"}),
        ("pdf:a2", {"format": "pdf", "paper": "a2"}),
        ("pdf:letter", {"format": "pdf", "paper": "letter"}),
        ("svg", {"format": "svg"}),
        ("pdf", {"format": "pdf"}),  # a page cached from before the paper moved to the download step
    ],
)
def test_a_download_beacon_is_counted(client, capsys, body, fields):
    capsys.readouterr()
    response = client.post("/api/download", content=body, headers={"content-type": "text/plain;charset=UTF-8"})
    assert response.status_code == 204
    assert _events(capsys.readouterr().out) == [{"severity": "INFO", "event": "download", **fields}]


@pytest.mark.parametrize("body", ["exe", "", "pdf; ip=1", "PDF", "pdf:", "pdf:b5", "pdf:A4", "svg:a4", "pdf:a4:a3"])
def test_a_download_beacon_takes_only_a_known_format(client, capsys, body):
    capsys.readouterr()
    assert client.post("/api/download", content=body).status_code == 422
    assert _events(capsys.readouterr().out) == []


def test_a_download_beacon_is_tiny(client):
    assert client.post("/api/download", content="pdf" + " " * 100).status_code == 413


def test_download_beacons_are_rate_limited_per_client(capsys):
    with TestClient(create_app(grid=FAST_GRID, workers=0, download_rate_limit=(1, 60.0))) as c:
        assert c.post("/api/download", content="pdf").status_code == 204
        assert c.post("/api/download", content="pdf").status_code == 429
    assert len(_events(capsys.readouterr().out)) == 1


def test_a_failing_log_never_fails_the_download_beacon(client):
    with patch("accuratum_web.usage.print", side_effect=OSError("stdout closed"), create=True):
        assert client.post("/api/download", content="svg").status_code == 204
