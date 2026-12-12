"""One website request → two half-year sundials as two PNGs, a two-page PDF and a ZIP of two SVGs.

The visitor picks the first half-year (by default the one in progress, from
:func:`upcoming_half_years`); the second page is the half-year after it.

This is the trust boundary: everything here comes from a visitor. The grid
is fixed (the spec bounds stop absurd values, not slow ones), colors are
``#rrggbb`` only, the label language is one of the library's, texts are
capped and can't trigger matplotlib's mathtext, and uploaded images are
decoded and re-encoded before matplotlib reads them.
"""

import io
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from matplotlib.backends.backend_pdf import PdfPages
from PIL import Image, UnidentifiedImageError
from timezonefinder import timezone_at

from accuratum.core.builder import build_plot
from accuratum.core.hints import RenderHints
from accuratum.core.plot import Plot
from accuratum.core.spec import (
    MAX_YEAR,
    MIN_YEAR,
    GridConfig,
    Location,
    SundialSpec,
    half_year_on,
    next_half_year,
    solstice_timeframe,
)
from accuratum.defaults.labels import DEFAULT_LABEL_LANG, LABEL_LANGUAGES
from accuratum.defaults.overlays import default_render_hints, resolve_image_path
from accuratum.renderers.matplotlib_backend import render

GRID = GridConfig()  # the CLI's defaults: about 10 s per half-year
PAGES = 2  # the chosen half-year and the next one
HALF_YEARS_LISTED = 7  # the one in progress and six after it: six choices, each with its next page
MAX_TEXT_LENGTH = 80
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_SIDE = 2000
PNG_DPI = 150
COLOR = re.compile(r"#[0-9a-fA-F]{6}")


@dataclass(frozen=True)
class PageTexts:
    title: str
    subtitle: str


@dataclass(frozen=True)
class SundialRequest:
    """What the visitor sends. ``logo``/``compass`` are raw uploads; ``None`` keeps the default.
    ``lang`` is the page's language, in which the date labels are written."""

    lat: float
    lon: float
    year: int  # the first page's half-year: period 0 is Dec(year-1)→Jun(year), 1 is Jun→Dec(year)
    period: int
    dayline_color: str
    hourline_color: str
    pages: tuple[PageTexts, ...]
    logo: bytes | None = None
    compass: bytes | None = None
    lang: str = DEFAULT_LABEL_LANG

    def __post_init__(self) -> None:
        if self.lang not in LABEL_LANGUAGES:
            raise ValueError(f"lang must be one of {', '.join(LABEL_LANGUAGES)}, got {self.lang!r}.")
        for name in ("dayline_color", "hourline_color"):
            value = getattr(self, name)
            if not isinstance(value, str) or not COLOR.fullmatch(value):
                raise ValueError(f"{name} must be #rrggbb, got {value!r}.")
        if self.period not in (0, 1) or isinstance(self.period, bool):
            raise ValueError(f"period must be 0 or 1, got {self.period!r}.")
        year_ok = isinstance(self.year, int) and not isinstance(self.year, bool)
        if not year_ok or not all(MIN_YEAR <= y <= MAX_YEAR for y, _ in self.half_years):
            raise ValueError(f"both half-years must be within the years {MIN_YEAR} to {MAX_YEAR}.")
        if len(self.pages) != PAGES:
            raise ValueError("a request needs exactly two pages of texts, one per half-year.")
        for page in self.pages:
            for name in ("title", "subtitle"):
                if len(getattr(page, name)) > MAX_TEXT_LENGTH:
                    raise ValueError(f"{name} is longer than {MAX_TEXT_LENGTH} characters.")

    @property
    def half_years(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """``(year, period)`` of each page: the chosen half-year, then the next."""
        return (self.year, self.period), next_half_year(self.year, self.period)


@dataclass
class SundialResult:
    pngs: list[bytes] = field(default_factory=list)  # one per half-year
    pdf: bytes = b""  # both half-years, one page each
    svg_zip: bytes = b""  # one SVG per half-year, since an SVG has one page


def sanitize_image(data: bytes) -> bytes:
    """Decode an uploaded PNG or JPEG and re-encode it as a fresh PNG.

    Raises ``ValueError`` for anything else, or anything too large."""
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ("PNG", "JPEG"):
                raise ValueError(f"image must be PNG or JPEG, got {img.format}.")
            if max(img.size) > MAX_IMAGE_SIDE:  # checked before decoding the pixels
                raise ValueError(f"image is wider or taller than {MAX_IMAGE_SIDE} px.")
            clean = img.convert("RGBA")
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
        )
        for year, period in request.half_years
    ]


def _now(tz: ZoneInfo) -> datetime:
    return datetime.now(tz=tz)


def upcoming_half_years(lat: float, lon: float, today: date | None = None) -> list[dict[str, int | str]]:
    """The half-year in progress at *(lat, lon)* and the ones after it, within the supported years.

    Each is ``{"year", "period", "start", "end"}``, with the exact solstices'
    local dates (ISO), so the page can write its default subtitles. The page
    offers each one that has its successor in the list as the first page,
    since the second page is that successor. *today* is the place's local
    date (default: now). Raises ``ValueError`` for a place out of range."""
    location = _location(lat, lon)
    tz = ZoneInfo(location.timezone)
    year, period = half_year_on(today or _now(tz).date(), tz)
    half_years: list[dict[str, int | str]] = []
    while len(half_years) < HALF_YEARS_LISTED and year <= MAX_YEAR:
        frame = solstice_timeframe(year, period, tz)
        start, end = frame.start.date().isoformat(), frame.end.date().isoformat()
        half_years.append({"year": year, "period": period, "start": start, "end": end})
        year, period = next_half_year(year, period)
    return half_years


def _hints(request: SundialRequest, image_dir: Path | None) -> RenderHints:
    hints = replace(default_render_hints(), dayline_color=request.dayline_color, hourline_color=request.hourline_color)
    overlays = []
    for overlay in hints.overlays:
        upload = getattr(request, overlay.name, None)
        if upload is not None:
            if image_dir is None:
                raise ValueError("an uploaded image needs a folder to be written to.")
            path = image_dir / f"{overlay.name}.png"
            path.write_bytes(sanitize_image(upload))
            overlays.append(replace(overlay, image_path=str(path)))
        else:
            overlays.append(replace(overlay, image_path=resolve_image_path(overlay.image_path)))
    return replace(hints, overlays=overlays)


MapFn = Callable[[Callable[[SundialSpec], Plot], Iterable[SundialSpec]], Iterable[Plot]]


def build_pages(
    request: SundialRequest, grid: GridConfig = GRID, image_dir: Path | None = None, map_fn: MapFn = map
) -> list[tuple[Plot, RenderHints]]:
    """Compute the two half-years; each plot carries its page's texts."""
    hints = _hints(request, image_dir)  # rejects a bad upload before the slow part
    plots = list(map_fn(partial(build_plot, label_lang=request.lang), _specs(request, grid)))
    return [
        (replace(plot, title=_no_math(texts.title), subtitle=_no_math(texts.subtitle)), hints)
        for plot, texts in zip(plots, request.pages)
    ]


def _svg_names(request: SundialRequest) -> list[str]:
    """``accuratum-2025-12-2026-06.svg``: each half-year's local solstice months, as the page names the PDF."""
    return [f"accuratum-{spec.timeframe.start:%Y-%m}-{spec.timeframe.end:%Y-%m}.svg" for spec in _specs(request, GRID)]


def make_sundial(request: SundialRequest, grid: GridConfig = GRID, map_fn: MapFn = map) -> SundialResult:
    """The two half-years as two PNG previews, one two-page PDF and a ZIP of two SVGs."""
    result = SundialResult()
    with tempfile.TemporaryDirectory(prefix="accuratum-") as tmp:
        pages = build_pages(request, grid=grid, image_dir=Path(tmp), map_fn=map_fn)
        pdf, svg_zip = io.BytesIO(), io.BytesIO()
        with PdfPages(pdf) as doc, zipfile.ZipFile(svg_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for (plot, hints), name in zip(pages, _svg_names(request)):
                fig, _ = render(plot, hints)
                png = io.BytesIO()
                fig.savefig(png, format="png", dpi=PNG_DPI, bbox_inches="tight")
                result.pngs.append(png.getvalue())
                doc.savefig(fig, bbox_inches="tight")
                svg = io.BytesIO()
                fig.savefig(svg, format="svg", bbox_inches="tight")
                archive.writestr(name, svg.getvalue())
    result.pdf = pdf.getvalue()
    result.svg_zip = svg_zip.getvalue()
    return result
