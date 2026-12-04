"""The website's gallery: one sundial per place, spread across the globe.

Generated once, not per visit, and served as static files::

    cd web && uv run python -m accuratum_web.gallery

Each image shows the half-year in progress on the day it is generated, is
titled with its place, and carries what the website draws for a visitor
reading Portuguese: date labels in pt-BR and the subtitle
``21/06/2026 → 21/12/2026``. The logo is the project's own, except at
Brasília, which keeps the UnB logo (the package default). The Gallery page
shows every image; the landing carousel picks six at random.
"""

import json
import re
import sys
import unicodedata
from dataclasses import dataclass, replace
from datetime import date, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from timezonefinder import timezone_at

from accuratum.core.builder import build_plot
from accuratum.core.spec import GridConfig, Location, SundialSpec, TimeFrame, half_year_on, solstice_timeframe
from accuratum.defaults.overlays import ACCURATUM_LOGO, DEFAULT_OVERLAYS, default_render_hints, resolve_image_path
from accuratum.renderers.matplotlib_backend import render

GALLERY_DIR = Path(__file__).parent / "static" / "gallery"
PNG_DPI = 120
LABEL_LANG = "pt-BR"  # the website's default language


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float


# The places of issue #22, in its order. Cities that had a university campus
# in the gallery before keep the campus's coordinates (Brasília is UnB's);
# the others are city centres, to about 0.01°.
PLACES = (
    Place("Brasília", -15.7631, -47.8706),
    Place("Toronto", 43.6629, -79.3957),
    Place("Juneau", 58.30, -134.42),
    Place("New York", 40.8075, -73.9626),
    Place("Santiago", -33.4446, -70.6507),
    Place("Caracas", 10.4906, -66.8906),
    Place("Buenos Aires", -34.60, -58.38),
    Place("Lisbon", 38.7527, -9.1581),
    Place("Paris", 48.8487, 2.3431),
    Place("Moscow", 55.76, 37.62),
    Place("Stockholm", 59.33, 18.07),
    Place("Cairo", 30.04, 31.24),
    Place("Luanda", -8.84, 13.23),
    Place("Johannesburg", -26.20, 28.05),
    Place("New Delhi", 28.61, 77.21),
    Place("Tokyo", 35.7126, 139.7620),
    Place("Beijing", 39.9869, 116.3059),
    Place("Sydney", -33.87, 151.21),
    Place("Estação Antártica Comandante Ferraz", -62.08, -58.39),
)


def half_year(today: date) -> tuple[int, int]:
    """The ``(year, period)`` in progress on *today*, one for every place.

    The solstices' UTC dates decide it: the places' own dates differ by a
    day at most, and only on a solstice."""
    return half_year_on(today, timezone.utc)


def title_for(place: Place) -> str:
    return place.name


def subtitle_for(frame: TimeFrame) -> str:
    """The frame's dates as the website writes them for a pt-BR visitor (issue #19)."""
    return f"{frame.start:%d/%m/%Y} → {frame.end:%d/%m/%Y}"


def logo_for(place: Place) -> str:
    return DEFAULT_OVERLAYS["logo"].image_path if place.name == "Brasília" else ACCURATUM_LOGO


def _slug(text: str) -> str:
    """``Estação Antártica`` → ``estacao-antartica``: accents dropped, not the letters."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def generate(out_dir: Path, today: date, grid: GridConfig = GridConfig(), places=PLACES) -> list[dict[str, str]]:
    """Write one PNG per place and ``index.json``; return the index."""
    out_dir.mkdir(parents=True, exist_ok=True)
    year, period = half_year(today)
    entries = []
    for place in places:
        tz_name = timezone_at(lat=place.lat, lng=place.lon) or "UTC"
        spec = SundialSpec(
            location=Location(lat=place.lat, lon=place.lon, timezone=tz_name, name=title_for(place)),
            timeframe=solstice_timeframe(year, period, ZoneInfo(tz_name)),
            grid=grid,
            year=year,
            period=period,
        )
        # The default title is the location name: the place's.
        plot = replace(build_plot(spec, label_lang=LABEL_LANG), subtitle=subtitle_for(spec.timeframe))
        hints = default_render_hints()
        overlays = [replace(o, image_path=logo_for(place)) if o.name == "logo" else o for o in hints.overlays]
        hints = replace(hints, overlays=[replace(o, image_path=resolve_image_path(o.image_path)) for o in overlays])
        fig, _ = render(plot, hints)
        image = f"{_slug(place.name)}.png"
        fig.savefig(out_dir / image, dpi=PNG_DPI, bbox_inches="tight")
        entries.append({"name": place.name, "image": image, "subtitle": plot.subtitle})
        print(f"{place.name}: {image}", file=sys.stderr)
    (out_dir / "index.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entries


if __name__ == "__main__":
    generate(GALLERY_DIR, date.today())
