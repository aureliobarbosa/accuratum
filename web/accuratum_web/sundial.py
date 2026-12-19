"""One website request → two half-year sundials as two PNGs, a two-page PDF per paper and a ZIP of two SVGs.

The visitor picks the first half-year (by default the one in progress, from
:func:`upcoming_half_years`); the second page is the half-year after it.

This is the trust boundary: everything here comes from a visitor. The grid
is fixed (the spec bounds stop absurd values, not slow ones), every choice
is a name from a fixed list (the design, the subtitle kind, the
orientation, the logo and compass, the label language), the
title is capped and can't trigger matplotlib's mathtext, and uploaded
images are decoded and re-encoded before matplotlib reads them. The
server turns each name into colors, texts and image paths itself
(issue #50).
"""

import io
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter
from timezonefinder import timezone_at

from accuratum.core.builder import build_plot
from accuratum.core.hints import RenderHints
from accuratum.core.plot import Plot
from accuratum.core.spec import (
    DEFAULT_ORIENTATION,
    MAX_YEAR,
    MIN_YEAR,
    ORIENTATIONS,
    GridConfig,
    Location,
    SundialSpec,
    half_year_on,
    next_half_year,
    solstice_timeframe,
)
from accuratum.defaults.labels import DEFAULT_LABEL_LANG, LABEL_LANGUAGES, check_label_lang
from accuratum.defaults.overlays import ACCURATUM_LOGO, DEFAULT_OVERLAYS, default_render_hints, resolve_image_path
from accuratum.defaults.titles import DEFAULT_SUBTITLE_KIND, SUBTITLE_KINDS, subtitle_text
from accuratum.renderers.matplotlib_backend import render, save

GRID = GridConfig()  # the CLI's defaults: about 10 s per half-year
HALF_YEARS_LISTED = 3  # the one in progress and two after it: two choices (issue #36), each with its next page
MAX_TEXT_LENGTH = 80
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_SIDE = 2000  # a larger upload is shrunk to this, not refused (issue #39)
MAX_IMAGE_PIXELS = 4096 * 4096  # refused above this, before decoding: a few kB of PNG can hold gigapixels
PNG_DPI = 150
PAPERS = ("a4", "a3", "a2", "letter")  # the PDF's sheets (issues #37, #50), landscape; the library knows more
"""Every request draws its PDF on each of these: the visitor picks one at the download step (issue #50)."""
DEFAULT_PAPER = "a4"
COLOR = re.compile(r"#[0-9a-fA-F]{6}")  # what a design's colors must look like
SITE_ADDRESS = "accuratum.web.app"  # every drawing's footer (issue #38); no https://, .app forces it


@dataclass(frozen=True)
class Design:
    """How the lines look: one of the site's chosen designs (issue #50), set by name."""

    dayline_color: str
    hourline_color: str
    dayline_style: str = "dashed"
    label_color_from_line: bool = True  # date and hour labels in their line's color (issue #20)


DESIGNS = {
    # The library's default: Okabe-Ito vermillion and blue, apart under every color blindness (Step 5.4).
    "classic": Design(dayline_color="#d55e00", hourline_color="#0072b2"),
    # ColorBrewer's BrBG ends, brown and teal: also apart for color-blind readers, softer on paper.
    "earth": Design(dayline_color="#a6611a", hourline_color="#018571"),
    # A laser printer's: hour lines black, date lines dark grey, still told apart by the dashes.
    "grey": Design(dayline_color="#666666", hourline_color="#000000"),
    # One ink, for engraving, cutting or a photocopy: only the dashes tell the two families apart.
    "black": Design(dayline_color="#000000", hourline_color="#000000"),
}
"""The site's designs by name, the first one the default. The page lists the same names."""
DEFAULT_DESIGN = "classic"
LOGOS = ("unb", "accuratum", "custom", "none")
"""The logo: UnB's or the project's (both in the package), the visitor's upload, or none."""
LOGO_IMAGES = {"unb": DEFAULT_OVERLAYS["logo"].image_path, "accuratum": ACCURATUM_LOGO}
DEFAULT_LOGO = "unb"
COMPASSES = ("standard", "custom", "none")
"""The compass: the package's rose for the orientation (ADR-0013), the visitor's upload, or none."""
DEFAULT_COMPASS = "standard"
CUSTOM = "custom"


@dataclass(frozen=True)
class PageTexts:
    title: str
    subtitle: str


def _check_choice(name: str, value: object, choices: Iterable[str]) -> None:
    choices = tuple(choices)
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{name} must be one of {', '.join(choices)}, got {value!r}.")


@dataclass(frozen=True)
class SundialRequest:
    """What the visitor sends: the place, the first half-year, and names for everything else.

    Both pages share ``title``; each gets its own subtitle of the one
    ``subtitle_kind`` (:data:`~accuratum.defaults.titles.SUBTITLE_KINDS`;
    ``"none"`` leaves it out), written by the library
    in ``lang``, the page's language, in which the date labels are written too.
    ``logo``/``compass`` are raw uploads, sent only with the ``"custom"`` choice."""

    lat: float
    lon: float
    year: int  # the first page's half-year: period 0 is Dec(year-1)→Jun(year), 1 is Jun→Dec(year)
    period: int
    title: str = ""
    subtitle_kind: str = DEFAULT_SUBTITLE_KIND
    design: str = DEFAULT_DESIGN
    orientation: str = DEFAULT_ORIENTATION
    logo_choice: str = DEFAULT_LOGO
    compass_choice: str = DEFAULT_COMPASS
    logo: bytes | None = None
    compass: bytes | None = None
    lang: str = DEFAULT_LABEL_LANG

    def __post_init__(self) -> None:
        _check_choice("lang", self.lang, LABEL_LANGUAGES)
        _check_choice("design", self.design, DESIGNS)
        _check_choice("subtitle_kind", self.subtitle_kind, SUBTITLE_KINDS)
        _check_choice("orientation", self.orientation, ORIENTATIONS)
        _check_choice("logo_choice", self.logo_choice, LOGOS)
        _check_choice("compass_choice", self.compass_choice, COMPASSES)
        for name in ("logo", "compass"):
            custom = getattr(self, f"{name}_choice") == CUSTOM
            if custom and getattr(self, name) is None:
                raise ValueError(f"a custom {name} needs its image.")
            if not custom and getattr(self, name) is not None:
                raise ValueError(f"an image was sent, but the {name} is not custom.")
        if self.period not in (0, 1) or isinstance(self.period, bool):
            raise ValueError(f"period must be 0 or 1, got {self.period!r}.")
        year_ok = isinstance(self.year, int) and not isinstance(self.year, bool)
        if not year_ok or not all(MIN_YEAR <= y <= MAX_YEAR for y, _ in self.half_years):
            raise ValueError(f"both half-years must be within the years {MIN_YEAR} to {MAX_YEAR}.")
        if not isinstance(self.title, str) or len(self.title) > MAX_TEXT_LENGTH:
            raise ValueError(f"title is longer than {MAX_TEXT_LENGTH} characters.")

    @property
    def half_years(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """``(year, period)`` of each page: the chosen half-year, then the next."""
        return (self.year, self.period), next_half_year(self.year, self.period)


@dataclass
class SundialResult:
    pngs: list[bytes] = field(default_factory=list)  # one per half-year
    pdfs: dict[str, bytes] = field(default_factory=dict)  # per paper: both half-years, one page each
    svg_zip: bytes = b""  # one SVG per half-year, since an SVG has one page

    @property
    def pdf(self) -> bytes:
        """The PDF on the default paper."""
        return self.pdfs[DEFAULT_PAPER]


def sanitize_image(data: bytes) -> bytes:
    """Decode an uploaded PNG or JPEG and re-encode it as a fresh PNG, at most
    ``MAX_IMAGE_SIDE`` px wide and tall (larger ones are shrunk, keeping their shape).

    Raises ``ValueError`` for anything else, or anything too large."""
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ("PNG", "JPEG"):
                raise ValueError(f"image must be PNG or JPEG, got {img.format}.")
            width, height = img.size
            if width * height > MAX_IMAGE_PIXELS:  # checked before decoding the pixels
                raise ValueError(f"image has more than {MAX_IMAGE_PIXELS // 1_000_000} million pixels.")
            img.draft(None, (MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))  # a JPEG decodes at a smaller scale
            clean = img.convert("RGBA")
            clean.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("image could not be read as PNG or JPEG.") from exc
    out = io.BytesIO()
    clean.save(out, format="PNG")
    return out.getvalue()


def _no_math(text: str) -> str:
    """Escape ``$`` so matplotlib shows it instead of parsing mathtext."""
    return text.replace("$", r"\$")


def _location(lat: float, lon: float) -> Location:
    """The place, with the timezone its dates are written in. Raises ``ValueError`` out of range."""
    return Location(lat=lat, lon=lon, timezone=timezone_at(lat=lat, lng=lon) or "UTC")


def _specs(request: SundialRequest, grid: GridConfig) -> list[SundialSpec]:
    location = _location(request.lat, request.lon)
    tz = ZoneInfo(location.timezone)
    return [
        SundialSpec(
            location=location,
            timeframe=solstice_timeframe(year, period, tz),
            grid=grid,
            year=year,
            period=period,
            orientation=request.orientation,
        )
        for year, period in request.half_years
    ]


def _now(tz: ZoneInfo) -> datetime:
    return datetime.now(tz=tz)


def upcoming_half_years(
    lat: float, lon: float, today: date | None = None, lang: str = DEFAULT_LABEL_LANG
) -> list[dict[str, Any]]:
    """The half-year in progress at *(lat, lon)* and the ones after it, within the supported years.

    Each is ``{"year", "period", "start", "end", "subtitles"}``, with the
    exact solstices' local dates (ISO) and the subtitle of each kind in *lang*
    (``{"location": ..., "months": ..., "solstices": ..., "none": ""}``), so the page can
    show what the server will write (issue #50). The page offers each one
    that has its successor in the list as the first page, since the second
    page is that successor. *today* is the place's local date (default:
    now). Raises ``ValueError`` for a place out of range or an unknown *lang*."""
    check_label_lang(lang)
    location = _location(lat, lon)
    tz = ZoneInfo(location.timezone)
    year, period = half_year_on(today or _now(tz).date(), tz)
    half_years: list[dict[str, Any]] = []
    while len(half_years) < HALF_YEARS_LISTED and year <= MAX_YEAR:
        frame = solstice_timeframe(year, period, tz)
        start, end = frame.start.date().isoformat(), frame.end.date().isoformat()
        spec = SundialSpec(location=location, timeframe=frame, year=year, period=period)
        subtitles = {kind: subtitle_text(spec, kind, lang) for kind in SUBTITLE_KINDS}
        half_years.append({"year": year, "period": period, "start": start, "end": end, "subtitles": subtitles})
        year, period = next_half_year(year, period)
    return half_years


def _hints(request: SundialRequest, image_dir: Path | None) -> RenderHints:
    """The library's hints for the orientation, with the request's design, images and the site's footer."""
    design = DESIGNS[request.design]
    hints = replace(
        default_render_hints(request.orientation),  # its compass points the drawing's way (ADR-0013)
        dayline_color=design.dayline_color,
        hourline_color=design.hourline_color,
        dayline_style=design.dayline_style,
        label_color_from_line=design.label_color_from_line,
        footer=SITE_ADDRESS,
    )
    overlays = []
    for overlay in hints.overlays:
        choice = getattr(request, f"{overlay.name}_choice")
        if choice == "none":
            continue
        if choice == CUSTOM:
            if image_dir is None:
                raise ValueError("an uploaded image needs a folder to be written to.")
            path = image_dir / f"{overlay.name}.png"
            path.write_bytes(sanitize_image(getattr(request, overlay.name)))
            overlays.append(replace(overlay, image_path=str(path)))
        else:
            image = LOGO_IMAGES.get(choice, overlay.image_path)  # a logo by name; the standard compass as is
            overlays.append(replace(overlay, image_path=resolve_image_path(image)))
    return replace(hints, overlays=overlays)


@dataclass(frozen=True)
class PageJob:
    """One page's work, sent to a worker process: everything in it pickles.

    Uploaded images travel as paths in ``hints``: the workers run on the same
    machine, and :func:`make_sundial` keeps the folder until they are done."""

    spec: SundialSpec
    texts: PageTexts
    hints: RenderHints
    lang: str


@dataclass(frozen=True)
class PageFiles:
    png: bytes
    svg: bytes
    pdfs: dict[str, bytes]  # one page per paper; make_sundial joins the two half-years of each


MapFn = Callable[[Callable[[PageJob], Any], Iterable[PageJob]], Iterable[Any]]


def page_jobs(request: SundialRequest, grid: GridConfig = GRID, image_dir: Path | None = None) -> list[PageJob]:
    """The two half-years' jobs, in page order. Rejects a bad upload before the slow part.

    Both pages get the request's title; each its own subtitle of the request's kind."""
    hints = _hints(request, image_dir)
    return [
        PageJob(
            spec=spec,
            texts=PageTexts(request.title, subtitle_text(spec, request.subtitle_kind, request.lang)),
            hints=hints,
            lang=request.lang,
        )
        for spec in _specs(request, grid)
    ]


def page_plot(job: PageJob) -> Plot:
    """Compute one half-year; the plot carries its page's texts."""
    plot = build_plot(job.spec, label_lang=job.lang)
    return replace(plot, title=_no_math(job.texts.title), subtitle=_no_math(job.texts.subtitle))


def make_page(job: PageJob) -> PageFiles:
    """Compute and draw one half-year. Runs in a worker process on the site.

    The PDF page is a whole sheet, so both pages print alike (issue #37),
    and is drawn on every paper of :data:`PAPERS`: the visitor picks one
    after seeing the drawing (issue #50), and saving the drawn figure again
    costs a fraction of a second, where a second request would compute the
    half-year again. The PNG preview and the SVG are cropped to the drawing."""
    fig, _ = render(page_plot(job), job.hints)

    def saved(fmt: str, paper: str | None = None, dpi: float | str = "figure") -> bytes:
        buf = io.BytesIO()
        save(fig, buf, format=fmt, dpi=dpi, paper=paper)
        return buf.getvalue()

    return PageFiles(
        png=saved("png", dpi=PNG_DPI),
        svg=saved("svg"),
        pdfs={paper: saved("pdf", paper) for paper in PAPERS},
    )


def build_pages(
    request: SundialRequest, grid: GridConfig = GRID, image_dir: Path | None = None, map_fn: MapFn = map
) -> list[tuple[Plot, RenderHints]]:
    """Compute the two half-years, undrawn; each plot carries its page's texts."""
    jobs = page_jobs(request, grid, image_dir)
    return [(plot, job.hints) for plot, job in zip(map_fn(page_plot, jobs), jobs)]


def _svg_name(spec: SundialSpec) -> str:
    """``accuratum-2025-12-2026-06.svg``: the half-year's local solstice months, as the page names the PDF."""
    return f"accuratum-{spec.timeframe.start:%Y-%m}-{spec.timeframe.end:%Y-%m}.svg"


def _join_pdfs(pdfs: Iterable[bytes]) -> bytes:
    """One PDF with each one-page PDF as a page, in order: milliseconds, against a third
    of a second per page to draw it again in this process."""
    writer = PdfWriter()
    for pdf in pdfs:
        writer.append(PdfReader(io.BytesIO(pdf)))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def make_sundial(request: SundialRequest, grid: GridConfig = GRID, map_fn: MapFn = map) -> SundialResult:
    """The two half-years as two PNG previews, a two-page PDF per paper and a ZIP of two SVGs.

    *map_fn* runs :func:`make_page` for each half-year: on the site, a process
    pool's ``map``, so both pages are computed and drawn in parallel."""
    with tempfile.TemporaryDirectory(prefix="accuratum-") as tmp:
        jobs = page_jobs(request, grid=grid, image_dir=Path(tmp))
        pages = list(map_fn(make_page, jobs))  # list(): the workers read the uploads before tmp goes
    svg_zip = io.BytesIO()
    with zipfile.ZipFile(svg_zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for job, page in zip(jobs, pages):
            archive.writestr(_svg_name(job.spec), page.svg)
    return SundialResult(
        pngs=[page.png for page in pages],
        pdfs={paper: _join_pdfs(page.pdfs[paper] for page in pages) for paper in PAPERS},
        svg_zip=svg_zip.getvalue(),
    )
