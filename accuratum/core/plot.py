"""In-memory plot representation — the output of ``build_plot``.

A ``Plot`` is the contract between the core pipeline and the renderers.
It carries everything a renderer needs (polylines, labels, plumb
position, data extent) and nothing it doesn't (no matplotlib, no astropy).
Overlay images and other rendering concerns live in
:mod:`accuratum.core.hints`.

Unlike ``SundialSpec``, a ``Plot`` is not required to be JSON-serializable
— it holds numpy arrays for the polyline samples.
"""

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Polyline:
    """One polyline (dayline or hourline) as a pair of 1-D arrays.

    ``xs`` and ``ys`` are the shadow tip's coordinates, in the unit of the
    plumb length, with the plumb at the origin. ``metadata`` follows the
    contract in :mod:`accuratum.core.metadata`: daylines carry
    ``{"kind": "dayline", "date": "YYYY-MM-DD"}``, hourlines carry
    ``{"kind": "hourline", "hour": int, "minute_offset": int}``. A label's
    ``selector`` names its line with the same dict.

    A NaN sample inside the arrays breaks the line (matplotlib lifts the
    pen there): an hour line whose sun dips below the horizon cut mid-frame
    comes in parts. The first and last samples are always finite.
    """

    kind: str
    xs: np.ndarray
    ys: np.ndarray
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Label:
    """A text label resolved to absolute data coordinates.

    ``(x, y)`` is the anchor, and ``ha``/``va`` are matplotlib's horizontal
    and vertical alignments of the text around it. ``kind`` is
    ``"dayline"``, ``"hourline"`` or ``"custom"`` (added by hand).
    ``selector`` identifies the label in ``project.json``: the polyline
    identity plus the endpoint, e.g.
    ``{"kind": "hourline", "hour": 7, "end": "start"}``. ``hidden`` labels
    were suppressed by the placement heuristic (or by hand); they stay in
    the data so they can be restored, but renderers skip them.
    """

    text: str
    x: float
    y: float
    ha: str
    va: str
    kind: str
    selector: dict[str, Any] = field(default_factory=dict)
    hidden: bool = False


@dataclass(frozen=True)
class Plot:
    """What a renderer draws.

    ``title`` and ``subtitle`` are the exact texts for the header band
    (``""`` for none); their placement is a render hint. ``plumb_xy`` is
    where the plumb stands, in data units. ``data_extent`` is the largest
    side of the drawing's bounding box (see :func:`data_extent`); label
    sizes are measured against it.

    ``plumb_length`` is the gnomon's height in data units: the length of the
    scale bars that replace axis ticks, so a printed dial can be measured.
    """

    polylines: list[Polyline]
    labels: list[Label]
    plumb_xy: tuple[float, float] = (0.0, 0.0)
    data_extent: float = 1.0
    plumb_length: float = 1.0
    title: str = ""
    subtitle: str = ""


def data_extent(polylines: list[Polyline]) -> float:
    """Largest side of the bounding box of all finite polyline samples (1.0 if none)."""
    xs_min: list[float] = []
    xs_max: list[float] = []
    ys_min: list[float] = []
    ys_max: list[float] = []
    for poly in polylines:
        if poly.xs.size == 0:
            continue
        finite = np.isfinite(poly.xs) & np.isfinite(poly.ys)
        if not finite.any():
            continue
        xs_min.append(float(poly.xs[finite].min()))
        xs_max.append(float(poly.xs[finite].max()))
        ys_min.append(float(poly.ys[finite].min()))
        ys_max.append(float(poly.ys[finite].max()))
    if not xs_min:
        return 1.0
    return max(max(xs_max) - min(xs_min), max(ys_max) - min(ys_min))
