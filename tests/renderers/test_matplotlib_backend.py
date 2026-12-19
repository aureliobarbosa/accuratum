"""Structural tests for the matplotlib renderer. The look is checked visually."""

import numpy as np
import pytest

from accuratum.core.hints import RenderHints
from accuratum.core.plot import Label, Plot, Polyline
from accuratum.renderers.matplotlib_backend import render


def test_hidden_labels_are_not_drawn():
    plot = Plot(
        polylines=[
            Polyline(
                kind="hourline",
                xs=np.array([-3.0, 3.0]),
                ys=np.array([2.0, -2.0]),
                metadata={"kind": "hourline", "hour": 7, "minute_offset": 0},
            )
        ],
        labels=[
            Label(text="shown", x=-3.0, y=2.0, ha="center", va="top", kind="hourline"),
            Label(text="gone", x=3.0, y=-2.0, ha="center", va="bottom", kind="hourline", hidden=True),
        ],
        data_extent=6.0,
    )
    fig, ax = render(plot)
    texts = [t.get_text() for t in ax.texts]
    assert "shown" in texts
    assert "gone" not in texts


def _outline(width: float, height: float, title: str = "", subtitle: str = "") -> Plot:
    xs = np.array([-width / 2, width / 2, width / 2, -width / 2])
    ys = np.array([-height / 2, -height / 2, height / 2, height / 2])
    return Plot(
        polylines=[Polyline("dayline", xs, ys, {"kind": "dayline"})],
        labels=[],
        data_extent=max(width, height),
        title=title,
        subtitle=subtitle,
    )


@pytest.mark.parametrize("width, height", [(12.0, 5.0), (12.0, 11.0), (4.0, 11.0)])
def test_drawing_stays_in_axes_rect_pinned_to_its_top(width, height):
    """Wide (low latitude) or tall (high latitude), the drawing never climbs
    into the header band above ``axes_rect``, where the overlays go."""
    hints = RenderHints(axes_rect=(0.05, 0.05, 0.9, 0.7))
    fig, ax = render(_outline(width, height), hints)
    fig.canvas.draw()
    box = ax.get_position()
    left, bottom, w, h = hints.axes_rect
    assert box.y1 == pytest.approx(bottom + h)
    assert box.x0 >= left - 1e-9 and box.x1 <= left + w + 1e-9 and box.y0 >= bottom - 1e-9


def test_no_frame_around_the_drawing():
    fig, ax = render(_outline(12.0, 5.0))
    assert not any(spine.get_visible() for spine in ax.spines.values())


def test_title_and_subtitle_sit_in_the_header_band():
    hints = RenderHints()
    fig, ax = render(_outline(12.0, 5.0, "Planaltina", "2025-12-21 / 2026-06-21"), hints)
    texts = {t.get_text(): t for t in fig.texts}
    title, subtitle = texts["Planaltina"], texts["2025-12-21 / 2026-06-21"]
    left, bottom, width, height = hints.axes_rect
    assert subtitle.get_position()[1] > bottom + height
    assert title.get_position()[1] > subtitle.get_position()[1]


def test_empty_title_means_no_text():
    fig, ax = render(_outline(12.0, 5.0))
    assert not fig.texts


def test_daylines_and_hourlines_take_their_own_colors():
    plot = Plot(
        polylines=[
            Polyline("dayline", np.array([0.0, 1.0]), np.array([0.0, 0.0]), {"kind": "dayline"}),
            Polyline("hourline", np.array([0.0, 0.0]), np.array([0.0, 1.0]), {"kind": "hourline"}),
        ],
        labels=[],
        data_extent=1.0,
    )
    fig, ax = render(plot, RenderHints(dayline_color="#d55e00", hourline_color="#0072b2"))
    polylines = [line for line in ax.lines if line.get_gid() not in SCALE_BARS]
    assert [line.get_color() for line in polylines] == ["#d55e00", "#0072b2"]


def _one_of_each() -> Plot:
    return Plot(
        polylines=[
            Polyline("dayline", np.array([0.0, 1.0]), np.array([0.0, 0.0]), {"kind": "dayline"}),
            Polyline("hourline", np.array([0.0, 0.0]), np.array([0.0, 1.0]), {"kind": "hourline"}),
        ],
        labels=[],
        data_extent=1.0,
    )


def test_daylines_are_dashed_and_hourlines_solid_by_default():
    fig, ax = render(_one_of_each())
    polylines = [line for line in ax.lines if line.get_gid() not in SCALE_BARS]
    assert [line.get_linestyle() for line in polylines] == ["--", "-"]


@pytest.mark.parametrize(("style", "drawn"), [("solid", "-"), ("dotted", ":"), ("dashdot", "-.")])
def test_dayline_style_is_a_render_hint(style, drawn):
    fig, ax = render(_one_of_each(), RenderHints(dayline_style=style))
    polylines = [line for line in ax.lines if line.get_gid() not in SCALE_BARS]
    assert [line.get_linestyle() for line in polylines] == [drawn, "-"]


# --- label colors (issue #20) ---------------------------------------------------


def _labelled() -> Plot:
    """One label of each kind: a date, an hour and a hand-added one."""
    return Plot(
        polylines=_one_of_each().polylines,
        labels=[
            Label("6/8", 0.0, 0.0, "right", "center", "dayline"),
            Label("7h", 0.0, 1.0, "center", "bottom", "hourline"),
            Label("note", 0.5, 0.5, "center", "center", "custom"),
        ],
        data_extent=1.0,
        title="T",
        subtitle="S",
    )


def _label_colors(ax) -> dict[str, str]:
    return {t.get_text(): t.get_color() for t in ax.texts}


def test_labels_take_the_color_of_their_line_by_default():
    """Far from the equator the two families crowd together; color tells their labels apart."""
    hints = RenderHints(dayline_color="#d55e00", hourline_color="#0072b2", label_color="black")
    fig, ax = render(_labelled(), hints)
    assert _label_colors(ax) == {"6/8": "#d55e00", "7h": "#0072b2", "note": "black"}


def test_labels_stay_in_label_color_when_the_flag_is_off():
    hints = RenderHints(dayline_color="#d55e00", hourline_color="#0072b2", label_color_from_line=False)
    fig, ax = render(_labelled(), hints)
    assert set(_label_colors(ax).values()) == {"black"}


def test_title_and_subtitle_keep_the_label_color():
    fig, ax = render(_labelled(), RenderHints(label_color="#333333"))
    assert [t.get_color() for t in fig.texts] == ["#333333", "#333333"]


# --- scale bars instead of ticks ----------------------------------------------

SCALE_BARS = ("scale-bar-x", "scale-bar-y")


def _with_label(plot: Plot, plumb_length: float) -> Plot:
    from dataclasses import replace

    label = Label(text="12/21 long label", x=-6.0, y=-2.5, ha="right", va="top", kind="dayline")
    return replace(plot, labels=[label], plumb_length=plumb_length)


def _bars(ax) -> dict:
    return {line.get_gid(): line for line in ax.lines if line.get_gid() in SCALE_BARS}


def test_no_ticks_on_either_axis():
    fig, ax = render(_outline(12.0, 5.0))
    fig.canvas.draw()
    assert len(ax.get_xticks()) == 0 and len(ax.get_yticks()) == 0


@pytest.mark.parametrize("plumb_length", [1.0, 0.4])
def test_two_scale_bars_are_one_plumb_long(plumb_length):
    fig, ax = render(_with_label(_outline(12.0, 5.0), plumb_length))
    bars = _bars(ax)
    assert set(bars) == set(SCALE_BARS)
    (x0, x1), (y0, y1) = bars["scale-bar-x"].get_xdata(), bars["scale-bar-x"].get_ydata()
    assert y0 == y1 and x1 - x0 == pytest.approx(plumb_length)
    (x0, x1), (y0, y1) = bars["scale-bar-y"].get_xdata(), bars["scale-bar-y"].get_ydata()
    assert x0 == x1 and y1 - y0 == pytest.approx(plumb_length)


def test_scale_bars_have_end_caps():
    fig, ax = render(_outline(12.0, 5.0))
    bars = _bars(ax)
    assert bars["scale-bar-x"].get_marker() == "|"
    assert bars["scale-bar-y"].get_marker() == "_"


def test_scale_bars_sit_below_and_left_of_the_lines_and_labels():
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig, ax = render(_with_label(_outline(12.0, 5.0), 1.0))
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    to_data = ax.transData.inverted()
    renderer = canvas.get_renderer()
    label = ax.texts[0].get_window_extent(renderer).transformed(to_data)
    bottom = min(-2.5, label.y0)
    left = min(-6.0, label.x0)
    bars = _bars(ax)
    assert max(bars["scale-bar-x"].get_ydata()) < bottom
    assert max(bars["scale-bar-y"].get_xdata()) < left


@pytest.mark.parametrize("width, height", [(12.0, 5.0), (4.0, 11.0)])
def test_scale_bars_keep_the_drawing_scale_and_land_in_a_tight_save(width, height):
    """The bars don't widen the axes limits (the label size estimate depends
    on them), and a ``bbox_inches="tight"`` save takes them in."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    plot = _with_label(_outline(width, height), 1.0)
    fig, ax = render(plot)
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    # The outline's own span plus matplotlib's default 5 % margin, as without bars.
    assert ax.get_xlim() == pytest.approx((-0.55 * width, 0.55 * width))
    assert ax.get_ylim() == pytest.approx((-0.55 * height, 0.55 * height))
    tight = fig.get_tightbbox(renderer)
    for bar in _bars(ax).values():
        box = bar.get_window_extent(renderer).transformed(fig.dpi_scale_trans.inverted())
        assert tight.x0 <= box.x0 and box.x1 <= tight.x1 and tight.y0 <= box.y0 and box.y1 <= tight.y1


# --- footer (issue #38) --------------------------------------------------------


def _footer(ax):
    return [text for text in ax.texts if text.get_gid() == "footer"]


def test_no_footer_unless_one_is_given():
    fig, ax = render(_with_label(_outline(12.0, 5.0), 1.0))
    assert _footer(ax) == []


def test_an_empty_footer_draws_nothing():
    fig, ax = render(_with_label(_outline(12.0, 5.0), 1.0), RenderHints(footer=""))
    assert _footer(ax) == []


@pytest.mark.parametrize("width, height", [(12.0, 5.0), (4.0, 11.0)])
def test_the_footer_sits_below_the_scale_bars_at_their_left(width, height):
    """Bottom-left, clear of both bars and their end caps, and inside a tight save."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig, ax = render(_with_label(_outline(width, height), 1.0), RenderHints(footer="accuratum.web.app"))
    (footer,) = _footer(ax)
    assert footer.get_text() == "accuratum.web.app"
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    text = footer.get_window_extent(renderer)
    bars = {gid: bar.get_window_extent(renderer) for gid, bar in _bars(ax).items()}
    assert text.y1 < min(bar.y0 for bar in bars.values())  # under the horizontal bar's caps
    bar_x = ax.transData.transform((_bars(ax)["scale-bar-y"].get_xdata()[0], 0))[0]
    assert text.x0 == pytest.approx(bar_x, abs=2)  # left-aligned with the vertical bar's line
    tight = fig.get_tightbbox(renderer)
    box = text.transformed(fig.dpi_scale_trans.inverted())
    assert tight.y0 <= box.y0 and tight.x0 <= box.x0


def test_the_footer_is_shown_as_typed_not_parsed_as_math():
    fig, ax = render(_outline(12.0, 5.0), RenderHints(footer="$5 a print"))
    (footer,) = _footer(ax)
    assert footer.get_parse_math() is False


def test_the_footer_stays_within_the_paper_margins():
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from accuratum.renderers.matplotlib_backend import PAPER_MARGIN_MM, fit_to_paper

    fig, ax = render(_with_label(_outline(4.0, 11.0, "T", "S"), 1.0), RenderHints(footer="accuratum.web.app"))
    (footer,) = _footer(ax)
    margin = PAPER_MARGIN_MM / 25.4
    with fit_to_paper(fig, "a4") as page:
        box = footer.get_window_extent(FigureCanvasAgg(fig).get_renderer()).transformed(fig.dpi_scale_trans.inverted())
    assert box.x0 >= page.x0 + margin - 0.01 and box.y0 >= page.y0 + margin - 0.01


def test_render_leaves_pyplot_alone_and_saves_without_it():
    # pyplot's global figure list isn't thread-safe; the website renders in parallel threads.
    import io

    import matplotlib.pyplot as plt

    before = plt.get_fignums()
    fig, _ = render(_outline(12.0, 5.0, title="T"))
    assert plt.get_fignums() == before
    for fmt, magic in (("png", b"\x89PNG"), ("pdf", b"%PDF"), ("svg", b"<?xml")):
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt)
        assert buf.getvalue().startswith(magic)


# --- title and subtitle fit between the overlays -----------------------------


def _hints_with_default_overlays() -> RenderHints:
    from dataclasses import replace

    from accuratum.defaults.overlays import default_render_hints, resolve_image_path

    hints = default_render_hints()
    return replace(hints, overlays=[replace(o, image_path=resolve_image_path(o.image_path)) for o in hints.overlays])


def _header_texts(fig):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    return {t.get_text(): (t, t.get_window_extent(renderer).transformed(fig.transFigure.inverted())) for t in fig.texts}


LONG_TITLE = "Universidade de Brasília - Campus UnB Ceilândia, Distrito Federal"


def test_a_long_title_shrinks_to_fit_between_the_overlays():
    hints = _hints_with_default_overlays()
    fig, _ = render(_outline(12.0, 5.0, LONG_TITLE, "2025-12-21 / 2026-06-21"), hints)
    texts = _header_texts(fig)
    title, box = texts[LONG_TITLE]
    logo = next(o for o in hints.overlays if o.name == "logo").rect
    compass = next(o for o in hints.overlays if o.name == "compass").rect
    assert box.x0 >= logo[0] + logo[2]
    assert box.x1 <= compass[0]
    assert title.get_fontsize() < hints.title_fontsize


def test_the_subtitle_shrinks_in_the_same_proportion():
    hints = _hints_with_default_overlays()
    fig, _ = render(_outline(12.0, 5.0, LONG_TITLE, "2025-12-21 / 2026-06-21"), hints)
    texts = _header_texts(fig)
    title, subtitle = texts[LONG_TITLE][0], texts["2025-12-21 / 2026-06-21"][0]
    assert title.get_fontsize() / hints.title_fontsize == pytest.approx(
        subtitle.get_fontsize() / hints.subtitle_fontsize
    )


def test_a_short_title_keeps_its_size():
    hints = _hints_with_default_overlays()
    fig, _ = render(_outline(12.0, 5.0, "Planaltina", "2025-12-21 / 2026-06-21"), hints)
    sizes = sorted(t.get_fontsize() for t in fig.texts)
    assert sizes == [hints.subtitle_fontsize, hints.title_fontsize]


@pytest.mark.parametrize("width, height", [(12.0, 6.0), (6.0, 12.0)])
@pytest.mark.parametrize("text", ["12/21", "7h", "Dec 21", "Jul 4", "May 30"])
def test_label_text_size_estimate_matches_the_drawn_text(width, height, text):
    # Placement keeps labels off the lines with text boxes estimated in data
    # units; they must match what matplotlib draws for wide and tall dials,
    # for numeric dates, hours and English month names (issue #18). The
    # widths were measured on matplotlib 3.10; 3.11 draws digits ~4% narrower,
    # hence the 4.5% tolerance (a slightly wide estimate only errs safe).
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from accuratum.defaults.placement import font_size_in_data_units, text_box

    plot = _outline(width, height)
    plot.labels.append(Label(text=text, x=0.0, y=0.0, ha="left", va="top", kind="dayline"))
    fig, ax = render(plot)
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    drawn = ax.texts[0].get_window_extent(canvas.get_renderer()).transformed(ax.transData.inverted())
    x0, y0, x1, y1 = text_box(0.0, 0.0, text, "left", "top", font_size_in_data_units(plot.polylines))
    assert (x0, y0, x1, y1) == pytest.approx((drawn.x0, drawn.y0, drawn.x1, drawn.y1), abs=0.045 * (x1 - x0))


# --- saving on a paper size (issue #37) ---------------------------------------

MM = 72 / 25.4  # PDF points per millimetre


def _pdf_page_size(fig, **kwargs) -> tuple[float, float]:
    import io
    import re

    from accuratum.renderers.matplotlib_backend import save

    buf = io.BytesIO()
    save(fig, buf, format="pdf", **kwargs)
    (box,) = re.findall(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", buf.getvalue())
    return float(box[0]), float(box[1])


@pytest.mark.parametrize("paper, width_mm, height_mm", [("a4", 297, 210), ("a3", 420, 297), ("letter", 279.4, 215.9)])
def test_a_paper_page_is_that_sheet_in_landscape(paper, width_mm, height_mm):
    fig, _ = render(_with_label(_outline(12.0, 5.0, "Title"), 1.0))
    assert _pdf_page_size(fig, paper=paper) == pytest.approx((width_mm * MM, height_mm * MM), abs=0.01)


def test_different_drawings_get_the_same_page_on_one_paper():
    """The website's two half-years must print on pages of one size."""
    sizes = {
        _pdf_page_size(render(_with_label(_outline(w, h, "T", "S"), 1.0))[0], paper="a4")
        for w, h in [(12.0, 5.0), (4.0, 11.0)]
    }
    assert len(sizes) == 1


def test_without_paper_the_page_is_cropped_to_the_drawing():
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig, _ = render(_outline(12.0, 5.0, "Title"))
    tight = fig.get_tightbbox(FigureCanvasAgg(fig).get_renderer())
    width, height = _pdf_page_size(fig)
    # savefig's tight crop adds pad_inches (0.1 in) on each side.
    assert (width, height) == pytest.approx(((tight.width + 0.2) * 72, (tight.height + 0.2) * 72), abs=1.0)


@pytest.mark.parametrize("width, height", [(12.0, 5.0), (4.0, 11.0)])
def test_the_drawing_is_scaled_to_fill_the_paper_within_its_margins(width, height):
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from accuratum.renderers.matplotlib_backend import PAPER_MARGIN_MM, PAPER_SIZES_MM, fit_to_paper

    fig, _ = render(_with_label(_outline(width, height, "T", "S"), 1.0))
    with fit_to_paper(fig, "a4") as page:
        tight = fig.get_tightbbox(FigureCanvasAgg(fig).get_renderer())
    paper_w, paper_h = (side / 25.4 for side in PAPER_SIZES_MM["a4"])
    margin = PAPER_MARGIN_MM / 25.4
    assert (page.width, page.height) == pytest.approx((paper_w, paper_h))
    assert tight.x0 >= page.x0 + margin - 0.01 and tight.x1 <= page.x1 - margin + 0.01
    assert tight.y0 >= page.y0 + margin - 0.01 and tight.y1 <= page.y1 - margin + 0.01
    # Centred, and touching the margins on one axis at least.
    assert tight.x0 - page.x0 == pytest.approx(page.x1 - tight.x1, abs=0.01)
    assert tight.y0 - page.y0 == pytest.approx(page.y1 - tight.y1, abs=0.01)
    assert min(tight.x0 - page.x0, tight.y0 - page.y0) == pytest.approx(margin, abs=0.02)


def test_saving_on_paper_leaves_the_figure_as_it_was():
    """make_page saves one figure as PNG, SVG and PDF; only the PDF goes on paper."""
    fig, ax = render(_with_label(_outline(12.0, 5.0, "T", "S"), 1.0))

    def state():
        fonts = [t.get_fontsize() for t in fig.findobj(lambda a: hasattr(a, "get_fontsize"))]
        return tuple(fig.get_size_inches()), fonts

    (size, fonts), widths = state(), [line.get_linewidth() for line in ax.lines]
    _pdf_page_size(fig, paper="a3")
    assert state()[0] == pytest.approx(size)
    assert state()[1] == pytest.approx(fonts)
    assert [line.get_linewidth() for line in ax.lines] == pytest.approx(widths)


def test_a_png_on_paper_has_the_sheet_size_in_pixels_and_white_corners():
    import io

    from PIL import Image

    from accuratum.renderers.matplotlib_backend import save

    fig, _ = render(_with_label(_outline(4.0, 11.0, "T"), 1.0))
    buf = io.BytesIO()
    save(fig, buf, format="png", paper="a4", dpi=50)
    with Image.open(buf) as img:
        assert img.size == pytest.approx((297 / 25.4 * 50, 210 / 25.4 * 50), abs=1)  # matplotlib truncates
        rgb = img.convert("RGB")
        for corner in [(0, 0), (img.width - 1, 0), (0, img.height - 1), (img.width - 1, img.height - 1)]:
            assert rgb.getpixel(corner) == (255, 255, 255)


def test_an_unknown_paper_is_refused():
    from accuratum.renderers.matplotlib_backend import save

    fig, _ = render(_outline(12.0, 5.0))
    with pytest.raises(ValueError, match="paper"):
        save(fig, "unused.pdf", paper="b5")


# --- overlay images ---------------------------------------------------------------


def test_a_greyscale_overlay_is_drawn_in_grey_not_a_colormap(tmp_path):
    # Issue #75: a one-channel JPEG (UnB's black logo) reads as a 2-D array, which
    # imshow would paint with its default colormap (viridis: purple and yellow).
    from PIL import Image

    from accuratum.core.hints import Overlay

    grey = np.array([[0, 128], [200, 255]], dtype=np.uint8)
    path = tmp_path / "grey.jpg"
    Image.fromarray(grey, mode="L").save(path, quality=100)
    expected = np.asarray(Image.open(path))  # what the JPEG holds after compression
    hints = RenderHints(overlays=[Overlay(image_path=str(path), rect=(0.1, 0.8, 0.1, 0.1), name="logo")])

    fig, _ = render(_outline(12.0, 5.0), hints)

    (image,) = fig.axes[1].images
    rgba = image.to_rgba(image.get_array(), bytes=True)
    assert (rgba[..., 0] == rgba[..., 1]).all() and (rgba[..., 1] == rgba[..., 2]).all()
    np.testing.assert_array_equal(rgba[..., 0], expected)
