"""The FastAPI app: the sundial API and the static page.

One route does the work: ``POST /api/sundial`` takes the form of
web/docs/UX.md and returns its two half-years as base64 PNGs, a PDF on each
paper the site offers and a ZIP of two SVGs.
``GET /api/half-years`` lists the half-years the form can start from.
``POST /api/download`` is a beacon that counts a click on a download link
(issue #54, ADR-0016).
"""

import asyncio
import base64
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from importlib.metadata import version
from multiprocessing import get_context
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile

from accuratum.core.spec import DEFAULT_ORIENTATION, GridConfig
from accuratum.defaults.labels import DEFAULT_LABEL_LANG
from accuratum.defaults.overlays import ACCURATUM_LOGO, COMPASS_IMAGES, DEFAULT_OVERLAYS, resolve_image_path
from accuratum.defaults.titles import DEFAULT_SUBTITLE_KIND
from accuratum_web.sundial import (
    CUSTOM,
    DEFAULT_COMPASS,
    DEFAULT_DESIGN,
    DEFAULT_LOGO,
    GRID,
    MAX_IMAGE_BYTES,
    PAPERS,
    SundialRequest,
    make_sundial,
    upcoming_half_years,
)
from accuratum_web.usage import record, sundial_fields

MAX_REQUEST_BYTES = 2 * MAX_IMAGE_BYTES + 64 * 1024  # two uploads plus the text fields
TIMEOUT_SECONDS = 50.0  # under the 60 s of Cloud Run and Firebase Hosting
WORKERS = 2  # one process per half-year
MAX_CONCURRENT = 1  # sundials computed at once per instance (~260 MB each)
RATE_LIMIT = (6, 600.0)  # sundials per client per 10 minutes
DOWNLOAD_RATE_LIMIT = (60, 600.0)  # download beacons per client per 10 minutes
DOWNLOAD_FORMATS = ("pdf", "svg")  # the beacon's body: one of these, the PDF's with ":<paper>"
MAX_BEACON_BYTES = 16
STATIC_DIR = Path(__file__).parent / "static"
# Package images the page shows: the form's logos (UnB's and the project's, also
# on the landing page) and the compass of each orientation, named by its file
# (compass_S, compass_N). Served from the package, not copied.
PACKAGE_IMAGES = {
    "logo": DEFAULT_OVERLAYS["logo"].image_path,
    **{Path(path).stem: path for path in COMPASS_IMAGES.values()},
    "compass": COMPASS_IMAGES["south_up"],  # a page cached from before issue #50 asks for this one
    "accuratum": ACCURATUM_LOGO,
}

# The page loads only its own files. The exceptions: OpenStreetMap tiles for
# the map, Nominatim for the place search (run from the visitor's browser),
# and data: URIs for the PNG previews.
CSP = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data: https://tile.openstreetmap.org",
        "connect-src 'self' https://nominatim.openstreetmap.org",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    # OSM's tile policy needs a Referer; send only the origin to other sites.
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class Busy(Exception):
    pass


class RateLimiter:
    """At most *limit* hits per client in a sliding *window* of seconds. In memory, per instance."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit, self.window = limit, window
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, client: str) -> bool:
        now = time.monotonic()
        with self.lock:
            hits = self.hits[client]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def _client(request: Request) -> str:
    # Behind Firebase Hosting the CDN (Fastly) calls Cloud Run, and the visitor
    # is in Fastly-Client-Ip. Called on run.app directly, the visitor is the
    # first X-Forwarded-For entry. Both can be forged to dodge one's own limit;
    # the per-instance concurrency cap and max instances still bound the load.
    fastly = request.headers.get("fastly-client-ip", "").strip()
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return fastly or forwarded or (request.client.host if request.client else "unknown")


def _request_from_form(form, uploads: dict[str, bytes | None]) -> SundialRequest:
    # A page cached from before the redesign (issue #50) sends colors, four
    # texts and an image only when it is custom: it gets the default design,
    # its first title, the default subtitle kind, and its uploads.
    old_choice = {name: CUSTOM if uploads[name] is not None else default for name, default in DEFAULTS.items()}
    try:
        return SundialRequest(
            lat=float(form["lat"]),
            lon=float(form["lon"]),
            year=int(form["year"]),
            # A page cached from before the half-year choice sends no period;
            # 0 gives it the Dec→Jun and Jun→Dec of its year, as it showed.
            period=int(form.get("period", 0)),
            title=form.get("title", form.get("title0", "")),
            subtitle_kind=form.get("subtitle_kind", DEFAULT_SUBTITLE_KIND),
            design=form.get("design", DEFAULT_DESIGN),
            orientation=form.get("orientation", DEFAULT_ORIENTATION),
            logo_choice=form.get("logo_choice", old_choice["logo"]),
            compass_choice=form.get("compass_choice", old_choice["compass"]),
            lang=form.get("lang", DEFAULT_LABEL_LANG),
            **uploads,
        )
    except KeyError as exc:
        raise ValueError(f"missing field {exc.args[0]!r}.") from None


DEFAULTS = {"logo": DEFAULT_LOGO, "compass": DEFAULT_COMPASS}


def _legacy_paper(form) -> str | None:
    """The paper a page cached from before issue #50 sends (it reads one ``pdf``), or ``None``.

    Raises ``ValueError`` for a paper the site doesn't offer."""
    paper = form.get("paper")
    if paper is not None and paper not in PAPERS:
        raise ValueError(f"paper must be one of {', '.join(PAPERS)}.")
    return paper


def _download_fields(body: str) -> dict[str, str]:
    """The ``download`` event's fields from a beacon's body: ``svg``, ``pdf:<paper>``,
    or a bare ``pdf`` from a page cached before the paper moved to the download step.

    Raises ``ValueError`` for anything else."""
    fmt, colon, paper = body.partition(":")
    if fmt not in DOWNLOAD_FORMATS:
        raise ValueError(f"format must be one of {', '.join(DOWNLOAD_FORMATS)}.")
    if not colon:
        return {"format": fmt}
    if fmt != "pdf" or paper not in PAPERS:
        raise ValueError(f"only a PDF has a paper, one of {', '.join(PAPERS)}.")
    return {"format": fmt, "paper": paper}


def _warm_up() -> bool:
    # Runs in each worker: unpickling this function imports accuratum_web.app,
    # and with it astropy and matplotlib (seconds of imports).
    return True


def create_app(
    grid: GridConfig = GRID,
    workers: int = WORKERS,
    timeout_seconds: float = TIMEOUT_SECONDS,
    max_concurrent: int = MAX_CONCURRENT,
    rate_limit: tuple[int, float] = RATE_LIMIT,
    download_rate_limit: tuple[int, float] = DOWNLOAD_RATE_LIMIT,
) -> FastAPI:
    """``workers=0`` computes the two half-years one after the other, in the request's thread."""
    slots = threading.BoundedSemaphore(max_concurrent)
    limiter = RateLimiter(*rate_limit)
    download_limiter = RateLimiter(*download_rate_limit)
    pool: dict[str, ProcessPoolExecutor] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if workers:
            # spawn, not fork: forking a threaded server can copy held locks.
            executor = ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"))
            pool["executor"] = app.state.executor = executor
            # The pool starts its processes on demand. Start them now, with one
            # job each, so the first visitor doesn't wait for their imports.
            app.state.warm_up = [executor.submit(_warm_up) for _ in range(workers)]
        yield
        if pool:
            pool.pop("executor").shutdown(cancel_futures=True)

    app = FastAPI(title="Accuratum", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    def compute(request: SundialRequest):
        # The slot is held for as long as the computation really runs, even
        # after the client got its 504, so the cap on concurrent work holds.
        if not slots.acquire(timeout=timeout_seconds):
            raise Busy
        try:
            map_fn = pool["executor"].map if pool else map
            return make_sundial(request, grid=grid, map_fn=map_fn)
        finally:
            slots.release()

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.middleware("http")
    async def limit_request_size(request: Request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length")
            if length is None:
                return JSONResponse({"detail": "Content-Length required."}, status_code=411)
            if not length.isdigit() or int(length) > MAX_REQUEST_BYTES:
                return JSONResponse({"detail": "request too large."}, status_code=413)
        return await call_next(request)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        # The versions let the page footer (and curl) tell one deploy from another.
        return {"status": "ok", "site": version("accuratum-web"), "library": version("accuratum")}

    @app.get("/api/image/{name}")
    def package_image(name: str):
        if name not in PACKAGE_IMAGES:
            return JSONResponse({"detail": "not found."}, status_code=404)
        return FileResponse(resolve_image_path(PACKAGE_IMAGES[name]))

    @app.get("/api/half-years")
    def half_years(lat: float, lon: float, lang: str = DEFAULT_LABEL_LANG):
        # The form's first-half-year choices, with their local solstice dates
        # and their subtitles of each kind in the page's language (issue #50).
        # Cheap (cached solstices and a timezone lookup), so not rate-limited.
        try:
            return {"half_years": upcoming_half_years(lat, lon, lang=lang)}
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.post("/api/sundial")
    async def sundial(request: Request):
        if not limiter.allow(_client(request)):
            record("sundial_refused", reason="rate_limited")
            return JSONResponse({"detail": "too many sundials; try again in a few minutes."}, status_code=429)
        async with request.form(max_files=2, max_fields=20) as form:
            uploads = {}
            for name in ("logo", "compass"):
                item = form.get(name)
                uploads[name] = await item.read(MAX_IMAGE_BYTES + 1) if isinstance(item, UploadFile) else None
            try:
                sundial_request = _request_from_form(form, uploads)
                legacy_paper = _legacy_paper(form)
            except ValueError as exc:
                record("sundial_refused", reason="invalid")
                return JSONResponse({"detail": str(exc)}, status_code=422)
        try:
            result = await asyncio.wait_for(run_in_threadpool(compute, sundial_request), timeout_seconds)
        except ValueError as exc:
            record("sundial_refused", reason="invalid")
            return JSONResponse({"detail": str(exc)}, status_code=422)
        except (asyncio.TimeoutError, Busy):
            record("sundial_refused", reason="busy")
            return JSONResponse({"detail": "the server is busy; try again in a minute."}, status_code=504)
        record("sundial_generated", **sundial_fields(sundial_request))
        pdfs = {paper: base64.b64encode(pdf).decode("ascii") for paper, pdf in result.pdfs.items()}
        body = {
            "pngs": [base64.b64encode(png).decode("ascii") for png in result.pngs],
            "pdfs": pdfs,
            "svg_zip": base64.b64encode(result.svg_zip).decode("ascii"),
        }
        if legacy_paper is not None:
            body["pdf"] = pdfs[legacy_paper]
        return body

    @app.post("/api/download")
    async def download(request: Request):
        # The page's navigator.sendBeacon on a download link: the body is the
        # format and nothing else. The downloads themselves are blob: links
        # built in the browser, so without this the server never sees them.
        if int(request.headers["content-length"]) > MAX_BEACON_BYTES:  # set, by limit_request_size
            return JSONResponse({"detail": "request too large."}, status_code=413)
        if not download_limiter.allow(_client(request)):
            return JSONResponse({"detail": "too many downloads counted."}, status_code=429)
        try:
            fields = _download_fields((await request.body()).decode("utf-8", "replace"))
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        record("download", **fields)
        return Response(status_code=204)

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
