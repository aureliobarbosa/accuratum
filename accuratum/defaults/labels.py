"""Default label-text selection rules.

These are pure functions over a list of :class:`Polyline` and produce a
parallel list of label strings (or ``None`` for rows that should not be
labeled). Placement (positions + collision suppression) is a separate
pass in :mod:`accuratum.defaults.placement`.

Rules (ported from the ``labels`` branch — see ``docs/PROJECT_KNOWLEDGE.md``
§ Label placement lessons):

- Daylines: one date label per local-month transition. The first
  dayline whose local month differs from the last labeled one gets the
  label; rows in the same month return ``None``. The text follows the
  label language (issue #18, :func:`date_label`): ``21/12`` (day/month,
  no leading zeros) in Portuguese, Spanish and French, ``Dec 21`` in
  English.
- Hourlines: one ``Hh`` label (no leading zero) per row whose offset from its
  canonical hour lies in ``[-time_step/2, time_step/2)``. Rows sit on whole
  standard-time hours (see :func:`~accuratum.core.timegrid.hourline_grid`),
  so with a step that divides 60 the labelled row is exactly on the hour;
  the half-open window keeps one row per hour for any step. Other steps
  would label a row off the hour (45 min: ``10h`` on 09:45), so
  :class:`~accuratum.core.spec.GridConfig` allows only divisors of 60 and
  whole hours (issue #47).

Both functions are deterministic and free of I/O.
"""

from accuratum.core.plot import Polyline

LABEL_LANGUAGES = ("pt-BR", "en", "es", "fr")
"""The languages date labels can be written in: the website's languages."""
DEFAULT_LABEL_LANG = "pt-BR"
# Hard-coded rather than taken from the system locale, so a dial reads the
# same on every machine.
ENGLISH_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def check_label_lang(lang: str) -> None:
    """Raise ``ValueError`` unless *lang* is one of :data:`LABEL_LANGUAGES`."""
    if lang not in LABEL_LANGUAGES:
        raise ValueError(f"label_lang must be one of {LABEL_LANGUAGES}, got {lang!r}.")


def date_label(month: int, day: int, lang: str = DEFAULT_LABEL_LANG) -> str:
    """A dayline's text in *lang*: ``Dec 21`` in English, ``21/12`` otherwise.

    Raises:
        ValueError: If *lang* is not in :data:`LABEL_LANGUAGES`.
    """
    check_label_lang(lang)
    if lang == "en":
        return f"{ENGLISH_MONTHS[month - 1]} {day}"
    return f"{day}/{month}"


def select_dayline_labels(polylines: list[Polyline], lang: str = DEFAULT_LABEL_LANG) -> list[str | None]:
    """Return date labels parallel to *polylines*, written in *lang*.

    Only the first dayline of each local month gets a text (see the module
    docstring); other daylines and non-dayline rows yield ``None``.
    """
    labels: list[str | None] = []
    last_month: int | None = None
    for poly in polylines:
        if poly.metadata.get("kind") != "dayline":
            labels.append(None)
            continue
        date = poly.metadata["date"]  # "YYYY-MM-DD" in local tz
        month = int(date[5:7])
        day = int(date[8:10])
        if month != last_month:
            labels.append(date_label(month, day, lang))
            last_month = month
        else:
            labels.append(None)
    return labels


def select_hourline_labels(
    polylines: list[Polyline],
    time_step_minutes: int,
) -> list[str | None]:
    """Return hour labels parallel to *polylines*; unlabelled and non-hourline rows yield ``None``.

    A row is labeled iff its ``minute_offset`` lies in ``[-time_step/2,
    time_step/2)``: rows ``time_step`` apart put exactly one row in that
    window, where a closed one labelled both 8:50 and 9:10 ``9h`` (issue
    #13). The label is the metadata's ``hour`` value, formatted ``Hh``
    (``7h``, ``12h``).
    """
    tol = time_step_minutes / 2
    labels: list[str | None] = []
    for poly in polylines:
        if poly.metadata.get("kind") != "hourline":
            labels.append(None)
            continue
        offset = poly.metadata["minute_offset"]
        if -tol <= offset < tol:
            hour = poly.metadata["hour"]
            labels.append(f"{hour}h")
        else:
            labels.append(None)
    return labels
