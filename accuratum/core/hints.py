"""Render-side knobs — separate from :class:`SundialSpec` to keep specs portable.

``RenderHints`` carries how a plot is drawn: overlay images, figure size,
fonts, colors. A project saves them next to the spec (in
``project.json``'s ``render`` section) but outside ``spec_hash``, so changing
them never invalidates the computed geometry. Renderers take ``(plot, hints)``.
"""

from dataclasses import dataclass, field

LINE_STYLES = ("solid", "dashed", "dotted", "dashdot")
"""matplotlib's named line styles, the ones ``dayline_style`` accepts."""


@dataclass(frozen=True)
class Overlay:
    """An image drawn over the figure; ``rect`` is in figure coords (0-1).

    ``image_path`` is a file path, or ``accuratum:fig/...`` for an image
    bundled with the package. A project folder stores other images inside
    itself, relative to it (:mod:`accuratum.core.project_io`).

    ``name`` (e.g. ``"logo"``) lets the CLI replace one overlay of a saved
    project by flag, and names the copy a project folder keeps.
    """

    image_path: str
    rect: tuple[float, float, float, float]
    name: str = ""


@dataclass
class RenderHints:
    """How a plot is drawn: figure layout, overlays, colors, line styles and fonts.

    ``figsize`` is in inches. ``axes_rect`` (figure coords, ``(left,
    bottom, width, height)``) holds the drawing, pinned to its top edge.
    The band above it is the header, where the default overlays sit; the
    drawing's shape changes with latitude and period, so overlays placed on
    top of it would cover lines somewhere.

    The plot's title and subtitle go in the header too, between the default
    overlays, at ``title_xy`` and ``subtitle_xy``.

    Daylines and hourlines differ in color so the two families read apart.
    The defaults are the Okabe-Ito vermillion and blue, which stay distinct
    under protan-, deutan- and tritanopia. Colors are ``#rrggbb`` strings.

    Daylines are dashed by default (issue #14): the solid grid of two line
    families read as noise. ``dayline_style`` is one of :data:`LINE_STYLES`;
    hourlines stay solid, since they are the lines a reader follows.

    Date and hour labels take the color of their lines when
    ``label_color_from_line`` is on (issue #20): far from the equator the
    two families run close together, and color tells which label belongs
    to which. Other labels (hand-added ones), the title, the subtitle and
    the scale bars use ``label_color``. Font sizes and ``line_width`` are
    in points.

    ``footer`` is a line of small grey text at the drawing's bottom left,
    under the scale bars (issue #38): the website puts its address there.
    ``None`` or ``""`` draws nothing; it is shown as typed, never parsed
    as math.

    Raises:
        ValueError: On construction, if ``dayline_style`` is not in
            :data:`LINE_STYLES`.
    """

    overlays: list[Overlay] = field(default_factory=list)
    figsize: tuple[float, float] = (8.0, 6.0)
    axes_rect: tuple[float, float, float, float] = (0.07, 0.05, 0.9, 0.75)
    dayline_color: str = "#d55e00"
    hourline_color: str = "#0072b2"
    dayline_style: str = "dashed"
    line_width: float = 0.5
    label_color: str = "black"
    label_color_from_line: bool = True
    label_fontsize: float = 7.0
    title_xy: tuple[float, float] = (0.51, 0.9)
    subtitle_xy: tuple[float, float] = (0.51, 0.85)
    title_fontsize: float = 14.0
    subtitle_fontsize: float = 10.0
    footer: str | None = None

    def __post_init__(self) -> None:
        """Reject an unknown ``dayline_style``."""
        if self.dayline_style not in LINE_STYLES:
            raise ValueError(f"dayline_style must be one of {LINE_STYLES}, got {self.dayline_style!r}")
