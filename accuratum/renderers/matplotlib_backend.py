"""Matplotlib renderer — turns a :class:`Plot` into a ``matplotlib.Figure``.

The renderer reads ``Plot`` and ``RenderHints`` and does *only* drawing:
positions, label texts, alignments, and overlay rects have all been
resolved upstream. No geometry, no label heuristics here.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike
from typing import IO

import matplotlib.image as mpimg
import numpy as np
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import Collection
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text
from matplotlib.transforms import Bbox

from accuratum.core.hints import RenderHints
from accuratum.core.plot import Plot


def render(plot: Plot, hints: RenderHints | None = None) -> tuple[Figure, Axes]:
    """Render *plot* to a matplotlib ``(Figure, Axes)``.

    Draws the lines, the visible labels, the overlays, the header texts
    (shrunk to fit between the overlays), the plumb mark, the scale bars
    and the footer, if any. Uses a bare ``Figure``, not pyplot, so it is safe across threads.
    Save the result with :func:`save`.

    Args:
        plot: What to draw; ``hidden`` labels are skipped.
        hints: How to draw it; ``None`` means ``RenderHints()``, which has
            no overlays. Overlay paths must already be file paths (resolve
            ``accuratum:`` ones with
            :func:`~accuratum.defaults.overlays.resolve_image_path`).

    Returns:
        The figure and the axes that hold the drawing, in data units.
    """
    hints = hints or RenderHints()
    fig = Figure(figsize=hints.figsize)  # not pyplot: no global state, safe across threads
    ax = fig.add_axes(hints.axes_rect)
    ax.set_aspect("equal")
    ax.set_anchor("N")  # hug the header band, whatever the drawing's shape
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks([])  # the scale bars give the size instead
    ax.set_yticks([])

    colors = {"dayline": hints.dayline_color, "hourline": hints.hourline_color}
    styles = {"dayline": hints.dayline_style, "hourline": "solid"}
    for poly in plot.polylines:
        if poly.xs.size == 0:
            continue
        ax.plot(poly.xs, poly.ys, linestyle=styles[poly.kind], color=colors[poly.kind], linewidth=hints.line_width)

    for label in plot.labels:
        if label.hidden:
            continue
        ax.text(
            label.x,
            label.y,
            label.text,
            color=colors.get(label.kind, hints.label_color) if hints.label_color_from_line else hints.label_color,
            fontsize=hints.label_fontsize,
            ha=label.ha,
            va=label.va,
        )

    for overlay in hints.overlays:
        img = mpimg.imread(overlay.image_path)
        if img.ndim == 2:  # a greyscale image: as RGB, or imshow would paint it with a colormap
            img = np.stack([img] * 3, axis=-1)
        overlay_ax = fig.add_axes(overlay.rect, zorder=10)
        overlay_ax.imshow(img)
        overlay_ax.axis("off")

    header = [
        fig.text(x, y, text, fontsize=size, color=hints.label_color, ha="center", va="center")
        for text, (x, y), size in (
            (plot.title, hints.title_xy, hints.title_fontsize),
            (plot.subtitle, hints.subtitle_xy, hints.subtitle_fontsize),
        )
        if text
    ]
    _fit_between_overlays(fig, header, hints)

    xp, yp = plot.plumb_xy
    ax.scatter(xp, yp, s=10, facecolors="none", edgecolors="k", linewidths=0.5, zorder=5)

    corner = _draw_scale_bars(fig, ax, plot, hints)
    if hints.footer:
        _draw_footer(ax, corner, plot, hints.footer)
    return fig, ax


SCALE_BAR_PAD = 0.03  # gap between the drawing and a scale bar, as a fraction of the data extent
SCALE_BAR_WIDTH = 0.8  # points
SCALE_BAR_CAP = 6.0  # length of the perpendicular end caps, in points


def _draw_scale_bars(fig: Figure, ax: Axes, plot: Plot, hints: RenderHints) -> tuple[float, float]:
    """Draw a horizontal and a vertical bar, each one plumb (gnomon) long.

    They have perpendicular end caps, like a map's scale bar.

    They sit just outside the lower-left corner of everything already drawn
    (lines, plumb and labels, wherever a hand edit put them), so they never
    cover the dial. The axes limits are frozen first and the bars drawn
    unclipped outside them: widening the limits would shrink the drawing
    and break the label size estimate the placement heuristic relies on
    (``defaults/placement.font_size_in_data_units``). Outputs are saved
    with ``bbox_inches="tight"``, which takes the bars in.

    Returns:
        The bars' outer corner in data units: the vertical bar's x and the
        horizontal bar's y.
    """
    ax.set_xlim(ax.get_xlim())
    ax.set_ylim(ax.get_ylim())
    ax.apply_aspect()
    renderer = FigureCanvasAgg(fig).get_renderer()
    to_data = ax.transData.inverted()
    left, bottom = ax.dataLim.x0, ax.dataLim.y0
    for text in ax.texts:
        box = text.get_window_extent(renderer).transformed(to_data)
        left, bottom = min(left, box.x0), min(bottom, box.y0)
    pad = SCALE_BAR_PAD * plot.data_extent
    length = plot.plumb_length
    style = {
        "color": hints.label_color,
        "linewidth": SCALE_BAR_WIDTH,
        "markersize": SCALE_BAR_CAP,
        "markeredgewidth": SCALE_BAR_WIDTH,
        "clip_on": False,
    }
    ax.plot([left, left + length], [bottom - pad] * 2, marker="|", gid="scale-bar-x", **style)
    ax.plot([left - pad] * 2, [bottom, bottom + length], marker="_", gid="scale-bar-y", **style)
    return left - pad, bottom - pad


FOOTER_FONTSIZE = 6.0  # points: smaller than the labels, it must not compete with the dial
FOOTER_COLOR = "#808080"


def _draw_footer(ax: Axes, corner: tuple[float, float], plot: Plot, text: str) -> None:
    """Write *text* small and grey under the horizontal scale bar, left-aligned with the vertical one.

    It goes one scale-bar gap (``SCALE_BAR_PAD``) below the bar, in data
    units like the bars, so it keeps its place when :func:`fit_to_paper`
    scales the figure; the gap clears the bar's end caps. Drawn unclipped
    outside the frozen axes limits, so a tight save takes it in.
    """
    x, y = corner
    ax.text(
        x,
        y - SCALE_BAR_PAD * plot.data_extent,
        text,
        fontsize=FOOTER_FONTSIZE,
        color=FOOTER_COLOR,
        ha="left",
        va="top",
        clip_on=False,
        parse_math=False,
        gid="footer",
    )


HEADER_PAD = 0.01  # figure fraction kept free on each side of the header texts


def _fit_between_overlays(fig: Figure, texts: list[Text], hints: RenderHints) -> None:
    """Shrink the title and subtitle by one common factor until both fit between the overlays.

    Only overlays at a text's height count (the logo and compass by
    default). One factor keeps the two in proportion. Text width grows
    linearly with font size, so a single measurement is enough.
    """
    if not texts:
        return
    renderer = FigureCanvasAgg(fig).get_renderer()
    to_figure = fig.transFigure.inverted()
    factor = 1.0
    for text in texts:
        box = text.get_window_extent(renderer).transformed(to_figure)
        center = text.get_position()[0]
        left, right = 0.0, 1.0
        for overlay in hints.overlays:
            x0, y0, width, height = overlay.rect
            if y0 > box.y1 or y0 + height < box.y0:
                continue  # not at this text's height
            if x0 + width <= center:
                left = max(left, x0 + width)
            elif x0 >= center:
                right = min(right, x0)
        room = 2 * (min(center - left, right - center) - HEADER_PAD)
        if box.width > room > 0:
            factor = min(factor, room / box.width)
    if factor < 1.0:
        for text in texts:
            text.set_fontsize(text.get_fontsize() * factor)


# --- saving, optionally on a sheet of paper (issue #37) -----------------------

PAPER_SIZES_MM: dict[str, tuple[float, float]] = {
    "a4": (297.0, 210.0),
    "a3": (420.0, 297.0),
    "a2": (594.0, 420.0),
    "a1": (841.0, 594.0),
    "a0": (1189.0, 841.0),
    "letter": (279.4, 215.9),
    "legal": (355.6, 215.9),
    "tabloid": (431.8, 279.4),
}
"""Sheets a figure can be saved on, as (width, height) in mm: always landscape,
since the drawing and its header are wider than tall."""
PAPER_MARGIN_MM = 10.0  # kept free on every side of the sheet
DEFAULT_DPI = 200  # PNG resolution, and that of the images embedded in a PDF or SVG


def _check_paper(paper: str) -> tuple[float, float]:
    """The landscape ``(width, height)`` of *paper* in inches; ``ValueError`` if it is unknown."""
    if paper not in PAPER_SIZES_MM:
        raise ValueError(f"paper must be one of {', '.join(PAPER_SIZES_MM)}, got {paper!r}.")
    width, height = PAPER_SIZES_MM[paper]
    return width / 25.4, height / 25.4


def _scale_points(fig: Figure, factor: float) -> None:
    """Grow the figure and everything sized in points (fonts, strokes, markers) by *factor*.

    The result is the same drawing, larger. Positions are in figure or data
    coordinates, so they follow on their own.
    """
    width, height = fig.get_size_inches()
    fig.set_size_inches(width * factor, height * factor)
    for artist in fig.findobj():
        if isinstance(artist, Text):
            artist.set_fontsize(artist.get_fontsize() * factor)
        elif isinstance(artist, Line2D):  # dashes follow the line width (lines.scale_dashes)
            artist.set_linewidth(artist.get_linewidth() * factor)
            artist.set_markersize(artist.get_markersize() * factor)
            artist.set_markeredgewidth(artist.get_markeredgewidth() * factor)
        elif isinstance(artist, Collection):
            artist.set_linewidths(np.asarray(artist.get_linewidths()) * factor)
            if hasattr(artist, "get_sizes"):  # marker areas, in points squared
                artist.set_sizes(np.asarray(artist.get_sizes()) * factor**2)
        elif isinstance(artist, Patch):
            artist.set_linewidth(artist.get_linewidth() * factor)


@contextmanager
def fit_to_paper(fig: Figure, paper: str) -> Iterator[Bbox]:
    """Scale *fig* to fill the landscape *paper* within ``PAPER_MARGIN_MM``, and yield the sheet's box.

    The box is in inches, centred on the drawing, for
    ``savefig(bbox_inches=...)``. The figure is put back on exit.

    The figure is scaled after it is drawn, not drawn at the sheet's size:
    label placement estimates text size from ``RenderHints.figsize``
    (``defaults/placement.font_size_in_data_units``), so a larger figure
    with the same fonts would make the labels collide differently. See
    ``docs/adr/0010-paper-sizes-for-printed-pages.md``.

    Raises:
        ValueError: If *paper* is not a key of :data:`PAPER_SIZES_MM`.
    """
    paper_w, paper_h = _check_paper(paper)
    margin = PAPER_MARGIN_MM / 25.4
    size = fig.get_size_inches().copy()
    tight = fig.get_tightbbox(FigureCanvasAgg(fig).get_renderer())
    factor = min((paper_w - 2 * margin) / tight.width, (paper_h - 2 * margin) / tight.height)
    _scale_points(fig, factor)
    try:
        tight = fig.get_tightbbox(FigureCanvasAgg(fig).get_renderer())
        x0, y0 = (tight.x0 + tight.x1 - paper_w) / 2, (tight.y0 + tight.y1 - paper_h) / 2
        yield Bbox.from_bounds(x0, y0, paper_w, paper_h)
    finally:
        _scale_points(fig, 1 / factor)
        fig.set_size_inches(size)  # exact, whatever the rounding


def save(
    fig: Figure,
    fname: str | PathLike | IO[bytes],
    *,
    paper: str | None = None,
    dpi: float | str = DEFAULT_DPI,
    format: str | None = None,
) -> None:
    """Save *fig*; the extension of *fname*, or *format*, picks PNG, PDF or SVG.

    Without *paper* the page is cropped to the drawing (``bbox_inches="tight"``),
    so its size changes with the place and the half-year. With *paper*, one
    of :data:`PAPER_SIZES_MM`, the page is that sheet in landscape and the
    drawing is scaled to fill it (see :func:`fit_to_paper`).

    Args:
        fig: A figure from :func:`render`; left as it was.
        fname: Path or binary file object, as for ``Figure.savefig``.
        paper: Sheet name, or ``None`` to crop to the drawing.
        dpi: Resolution of a PNG, and of the images embedded in a PDF or SVG.
        format: ``"png"``, ``"pdf"`` or ``"svg"``; needed for a file object.

    Raises:
        ValueError: If *paper* is unknown.
    """
    if paper is None:
        fig.savefig(fname, format=format, dpi=dpi, bbox_inches="tight")
        return
    with fit_to_paper(fig, paper) as page:
        fig.savefig(fname, format=format, dpi=dpi, bbox_inches=page)
