import numpy as np
import pytest

from accuratum.core.plot import Polyline
from accuratum.defaults.labels import (
    DEFAULT_LABEL_LANG,
    LABEL_LANGUAGES,
    date_label,
    select_dayline_labels,
    select_hourline_labels,
)


def _dayline(date: str) -> Polyline:
    return Polyline(
        kind="dayline",
        xs=np.zeros(2),
        ys=np.zeros(2),
        metadata={"kind": "dayline", "date": date},
    )


def _hourline(hour: int, minute_offset: int) -> Polyline:
    return Polyline(
        kind="hourline",
        xs=np.zeros(2),
        ys=np.zeros(2),
        metadata={"kind": "hourline", "hour": hour, "minute_offset": minute_offset},
    )


# --- dayline selectors -------------------------------------------------------


def test_dayline_one_label_per_month_transition():
    polys = [
        _dayline("2026-01-05"),
        _dayline("2026-01-20"),
        _dayline("2026-02-03"),
        _dayline("2026-03-01"),
    ]
    assert select_dayline_labels(polys) == ["5/1", None, "3/2", "1/3"]


def test_dayline_skips_non_dayline_rows():
    polys = [
        _dayline("2026-01-05"),
        _hourline(6, 0),
        _dayline("2026-02-03"),
    ]
    assert select_dayline_labels(polys) == ["5/1", None, "3/2"]


def test_dayline_handles_year_rollover():
    # Note: the rule is "month differs from last", not "month is later".
    # A wrap from Dec to Jan should still produce a new label.
    polys = [
        _dayline("2025-12-21"),
        _dayline("2025-12-28"),
        _dayline("2026-01-04"),
    ]
    assert select_dayline_labels(polys) == ["21/12", None, "4/1"]


# --- hourline selectors ------------------------------------------------------


def test_hourline_on_the_hour_only():
    polys = [
        _hourline(9, 0),
        _hourline(9, 20),
        _hourline(9, -20),
        _hourline(10, 0),
    ]
    assert select_hourline_labels(polys, time_step_minutes=20) == ["9h", None, None, "10h"]


def test_hourline_window_is_half_open_so_each_hour_is_labelled_once():
    """Rows ``time_step`` apart: exactly one falls in ``[-step/2, step/2)``.
    The closed window labelled both 8:50 and 9:10 as ``9h`` (issue #13)."""
    polys = [
        _hourline(9, -10),  # lower boundary → included
        _hourline(9, 10),  # upper boundary → excluded
        _hourline(9, 9),
        _hourline(9, -11),
    ]
    assert select_hourline_labels(polys, time_step_minutes=20) == ["9h", None, "9h", None]


def test_hourline_one_label_per_hour_when_the_step_does_not_divide_an_hour():
    # 40-min rows from midnight: 0:40 (1h −20), 1:20 (1h +20), 2:00, 2:40 (3h −20), ...
    polys = [_hourline(1, -20), _hourline(1, 20), _hourline(2, 0), _hourline(3, -20)]
    assert select_hourline_labels(polys, time_step_minutes=40) == ["1h", None, "2h", "3h"]


def test_hourline_skips_non_hourline_rows():
    polys = [
        _dayline("2026-01-05"),
        _hourline(6, 0),
    ]
    assert select_hourline_labels(polys, time_step_minutes=20) == [None, "6h"]


# --- no leading zeros (issue #17) --------------------------------------------


def test_dayline_label_drops_leading_zero_of_day_only():
    assert select_dayline_labels([_dayline("2026-10-05")]) == ["5/10"]


def test_hourline_two_digit_hour_unchanged():
    assert select_hourline_labels([_hourline(12, 0)], time_step_minutes=20) == ["12h"]


# --- localized date labels (issue #18) ---------------------------------------


def test_label_languages_are_the_websites_and_portuguese_is_the_default():
    assert LABEL_LANGUAGES == ("pt-BR", "en", "es", "fr")
    assert DEFAULT_LABEL_LANG == "pt-BR"


def test_the_teachers_example_december_21():
    assert date_label(12, 21, "pt-BR") == "21/12"
    assert date_label(12, 21, "en") == "Dec 21"


@pytest.mark.parametrize("lang", ["pt-BR", "es", "fr"])
def test_portuguese_spanish_and_french_put_the_day_first_without_leading_zeros(lang):
    assert date_label(8, 6, lang) == "6/8"


def test_english_writes_the_abbreviated_month_then_the_day():
    months = [date_label(m, 1, "en").split()[0] for m in range(1, 13)]
    assert months == ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    assert date_label(8, 6, "en") == "Aug 6"


def test_unknown_label_language_is_rejected():
    with pytest.raises(ValueError, match="label_lang"):
        date_label(12, 21, "de")


def test_dayline_labels_follow_the_language():
    polys = [_dayline("2025-12-21"), _dayline("2025-12-28"), _dayline("2026-01-04")]
    assert select_dayline_labels(polys, "en") == ["Dec 21", None, "Jan 4"]
    assert select_dayline_labels(polys, "fr") == ["21/12", None, "4/1"]
