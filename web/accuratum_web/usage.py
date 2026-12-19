"""Usage counters: one JSON line on stdout per event (issue #54, ADR-0016).

Cloud Run sends each line to Cloud Logging, which reads a JSON line as a
structured entry (``jsonPayload``, with ``severity``). Log-based metrics
count the entries, and a Cloud Monitoring dashboard shows the counts
(web/docs/USAGE.md). No cookie, no IP, no coordinates, no place, no text
the visitor typed: each event has a fixed set of coarse fields, and
``record`` drops any other.
"""

import json

from accuratum_web.sundial import SundialRequest

# The only events and the only fields each may carry.
EVENTS: dict[str, tuple[str, ...]] = {
    # A sundial was drawn. lang: the page's language; design and orientation:
    # the visitor's choices by name (issue #50); hemisphere and lat_band: where
    # in the world, to 15° (half of Brazil's span).
    "sundial_generated": ("lang", "design", "orientation", "hemisphere", "lat_band"),
    # A sundial was refused. reason: "invalid" (422), "rate_limited" (429) or "busy" (504).
    "sundial_refused": ("reason",),
    # A download link was clicked. format: "pdf" or "svg"; paper: the PDF's
    # sheet, chosen at the download step (issue #50); none from an older page.
    "download": ("format", "paper"),
}
LAT_BAND_DEGREES = 15
MAX_LAT_BAND = 60  # the site stops at ±75°, so 75° itself joins the last band


def lat_band(lat: float) -> str:
    """The 15° band of ``|lat|``, e.g. ``"15-30"``."""
    low = min(int(abs(lat) // LAT_BAND_DEGREES) * LAT_BAND_DEGREES, MAX_LAT_BAND)
    return f"{low}-{low + LAT_BAND_DEGREES}"


def sundial_fields(request: SundialRequest) -> dict[str, str]:
    """The ``sundial_generated`` fields of a request: nothing that points to a place or a person."""
    return {
        "lang": request.lang,
        "design": request.design,
        "orientation": request.orientation,
        "hemisphere": "N" if request.lat >= 0 else "S",
        "lat_band": lat_band(request.lat),
    }


def record(event: str, **fields: str) -> None:
    """Log one *event* with the fields its schema allows; never raises."""
    try:
        allowed = EVENTS.get(event)
        if allowed is None:
            return
        entry = {"severity": "INFO", "event": event} | {k: fields[k] for k in allowed if k in fields}
        print(json.dumps(entry, ensure_ascii=False), flush=True)
    except Exception:  # noqa: BLE001 - a lost count must not cost the visitor their sundial
        pass
