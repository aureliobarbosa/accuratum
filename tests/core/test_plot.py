import numpy as np

from accuratum.core.plot import Label, Plot, Polyline, hide_labels


def _plot() -> Plot:
    line = Polyline("hourline", np.array([0.0, 1.0]), np.array([0.0, 1.0]), {"kind": "hourline", "hour": 9})
    return Plot(
        polylines=[line],
        labels=[
            Label(text="21/6", x=0.0, y=0.0, ha="left", va="center", kind="dayline"),
            Label(text="9h", x=1.0, y=1.0, ha="center", va="top", kind="hourline"),
            Label(text="10h", x=1.0, y=0.0, ha="center", va="top", kind="hourline", hidden=True),
            Label(text="my note", x=0.5, y=0.5, ha="center", va="center", kind="custom"),
        ],
        title="Brasília",
        subtitle="21/06 → 21/12",
    )


def test_hide_labels_hides_every_date_and_hour_label_and_keeps_them():
    # Issue #75: a dial without labels, done the way a hand edit hides one (``hidden``),
    # so the texts and places stay in the data.
    plot = _plot()
    bare = hide_labels(plot)
    assert [label.text for label in bare.labels] == [label.text for label in plot.labels]
    assert {label.text: label.hidden for label in bare.labels} == {
        "21/6": True,
        "9h": True,
        "10h": True,
        "my note": False,  # added by hand: kept, unless asked for
    }
    assert (bare.title, bare.subtitle, bare.polylines) == (plot.title, plot.subtitle, plot.polylines)


def test_hide_labels_can_pick_the_kinds():
    bare = hide_labels(_plot(), kinds=("hourline", "custom"))
    assert [label.text for label in bare.labels if not label.hidden] == ["21/6"]


def test_hide_labels_leaves_the_plot_it_was_given_alone():
    plot = _plot()
    hide_labels(plot)
    assert [label.hidden for label in plot.labels] == [False, False, True, False]
