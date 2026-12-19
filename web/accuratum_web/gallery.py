"""The website's gallery: one sundial per place, spread across the globe.

Generated once, not per visit, and served as static files::

    cd web && uv run python -m accuratum_web.gallery            # into static/gallery/
    cd web && uv run python -m accuratum_web.gallery OUT_DIR    # elsewhere, to look before replacing

Each image is the first page of what the website draws for a visitor who
reads Portuguese and changes no setting (issue #50): the half-year in
progress on the day it is generated, titled with its place, the default
design, subtitle (the solstices' dates, ``21/06/2026 → 21/12/2026``),
compass and orientation, date labels in pt-BR and the site's address
underneath (issue #38). It goes through the site's own
:func:`~accuratum_web.sundial.page_jobs`, so a new default reaches the
gallery when it is next generated. The logo is the project's own, except
at Brasília, which keeps UnB's (the site's default). The Gallery page
shows every image; the landing carousel picks six at random.
"""

import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date, timezone
from pathlib import Path

from accuratum.core.spec import GridConfig, half_year_on
from accuratum.renderers.matplotlib_backend import render, save
from accuratum_web.sundial import DEFAULT_LOGO, SundialRequest, page_jobs, page_plot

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


def logo_for(place: Place) -> str:
    """The logo's choice by name, as the site's form sends it (``sundial.LOGOS``)."""
    return DEFAULT_LOGO if place.name == "Brasília" else "accuratum"


def request_for(place: Place, year: int, period: int) -> SundialRequest:
    """The site's request for *place*: its defaults, except the title, the language and the logo."""
    return SundialRequest(
        lat=place.lat,
        lon=place.lon,
        year=year,
        period=period,
        title=title_for(place),
        lang=LABEL_LANG,
        logo_choice=logo_for(place),
    )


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
        job = page_jobs(request_for(place, year, period), grid=grid)[0]  # the first page only
        plot = page_plot(job)
        fig, _ = render(plot, job.hints)
        image = f"{_slug(place.name)}.png"
        save(fig, out_dir / image, dpi=PNG_DPI)  # cropped to the drawing, as the site's previews
        entries.append({"name": place.name, "image": image, "subtitle": plot.subtitle})
        print(f"{place.name}: {image}", file=sys.stderr)
    (out_dir / "index.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entries


if __name__ == "__main__":
    generate(Path(sys.argv[1]) if len(sys.argv) > 1 else GALLERY_DIR, date.today())
