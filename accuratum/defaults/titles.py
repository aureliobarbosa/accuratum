"""Default title and subtitle texts, used when the project doesn't set its own.

:func:`~accuratum.core.builder.build_plot` puts them in the ``Plot`` and
``project.json`` saves them. A project saved before titles existed gets
them on load, and ``--regenerate`` replaces a saved text only while it
still equals the old default, so a hand-edited title survives.

The website (issue #50) picks its subtitle by *kind* instead of free text:
:func:`subtitle_text` writes the place's coordinates, the half-year's months
or its solstices' dates, in one of the label languages.
"""

from accuratum.core.spec import SundialSpec
from accuratum.defaults.labels import check_label_lang

SUBTITLE_KINDS = ("location", "months", "solstices")
"""What a subtitle can say: the coordinates, the months (``December → June``) or the solstices' dates."""
DEFAULT_SUBTITLE_KIND = "solstices"

MONTH_NAMES = {
    "pt-BR": ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
              "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"),
    "en": ("January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"),
    "es": ("enero", "febrero", "marzo", "abril", "mayo", "junio",
           "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"),
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin",
           "juillet", "août", "septembre", "octobre", "novembre", "décembre"),
}  # fmt: skip
"""Month names in each label language, written as inside a sentence (lower case but in English)."""

DATE_FORMATS = {"pt-BR": "%d/%m/%Y", "en": "%m/%d/%Y", "es": "%d/%m/%Y", "fr": "%d/%m/%Y"}
"""Each label language's usual numeric date (issue #19): the day first, but in English."""


def coordinates_text(lat: float, lon: float) -> str:
    """``15.78° S, 47.92° W``: the coordinates to two decimals, with their hemispheres."""
    ns = "S" if lat < 0 else "N"
    ew = "W" if lon < 0 else "E"
    return f"{abs(lat):.2f}° {ns}, {abs(lon):.2f}° {ew}"


def default_title(spec: SundialSpec) -> str:
    """The location name, or its coordinates when it has none (``--lat-long``)."""
    loc = spec.location
    return loc.name or coordinates_text(loc.lat, loc.lon)


def default_subtitle(spec: SundialSpec) -> str:
    """The timeframe as ``yyyy-mm-dd / yyyy-mm-dd``."""
    return f"{spec.timeframe.start:%Y-%m-%d} / {spec.timeframe.end:%Y-%m-%d}"


def subtitle_text(spec: SundialSpec, kind: str, lang: str) -> str:
    """The subtitle of *kind* (one of :data:`SUBTITLE_KINDS`) for *spec*, in *lang*.

    - ``"location"``: the coordinates, ``15.78° S, 47.92° W`` (no place name:
      the spec may have none, and the title usually holds it);
    - ``"months"``: the months of the timeframe's ends, ``December → June``
      (``Dezembro → junho`` in Portuguese), one per half-year;
    - ``"solstices"``: the timeframe's local dates, the language's way,
      ``21/12/2025 → 21/06/2026`` (``12/21/2025 → 06/21/2026`` in English).

    Raises:
        ValueError: If *kind* is not in :data:`SUBTITLE_KINDS` or *lang* is
            not a label language.
    """
    check_label_lang(lang)
    start, end = spec.timeframe.start, spec.timeframe.end
    if kind == "location":
        return coordinates_text(spec.location.lat, spec.location.lon)
    if kind == "months":
        months = MONTH_NAMES[lang]
        first = months[start.month - 1]
        return f"{first[0].upper()}{first[1:]} → {months[end.month - 1]}"
    if kind == "solstices":
        return f"{start.strftime(DATE_FORMATS[lang])} → {end.strftime(DATE_FORMATS[lang])}"
    raise ValueError(f"subtitle kind must be one of {', '.join(SUBTITLE_KINDS)}, got {kind!r}.")
