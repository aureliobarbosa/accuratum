"""A sundial project: the spec, its computed plot, render settings and provenance.

A project lives in a folder. ``project.json`` holds everything a human edits
or needs to regenerate the geometry (spec, render hints, labels, provenance);
``polylines.npz`` holds the computed geometry. Labels, the title and the
subtitle are plain data there:
move one by editing ``x``/``y``, hide or restore one with ``hidden``, or add
one by appending ``{"text": ..., "x": ..., "y": ...}``; rewrite ``title``
or ``subtitle``, or set one to ``""`` to leave it out.

This module holds the pure conversions; :mod:`accuratum.core.project_io`
reads and writes the files.
"""

from dataclasses import asdict, dataclass, field, fields
from typing import Any

import numpy as np

from accuratum.core.hints import Overlay, RenderHints
from accuratum.core.plot import Label, Plot, Polyline, data_extent
from accuratum.core.spec import SundialSpec, spec_hash, spec_to_dict
from accuratum.defaults.labels import DEFAULT_LABEL_LANG

PROJECT_FORMAT = "accuratum-project"
PROJECT_VERSION = 3
"""The ``version`` of ``project.json`` this build writes, and the newest it reads.

3 (after 0.6.0): custom images live in the folder, at paths relative to it
(ADR-0017), and ``--project DIR --logo X`` saves the new image there.
2: labels as plain data (ADR-0003). A version 2 folder loads as it is and
is written back as 3 the next time it is saved.
"""
LABEL_DECIMALS = 4


@dataclass
class Project:
    """A sundial project: the spec, its computed plot, render settings and provenance.

    ``provenance`` records what made the project (the accuratum and astropy
    versions, the creation time) and is informational only. ``label_lang`` is the language
    the default labels were written in (issue #18). It is saved next to the
    labels, outside the spec and its hash, so ``--regenerate`` writes the
    new labels in the same language. The on-disk format is
    ``docs/adr/0003-project-folder-format.md``.
    """

    spec: SundialSpec
    plot: Plot
    render: RenderHints = field(default_factory=RenderHints)
    provenance: dict[str, str] = field(default_factory=dict)
    label_lang: str = DEFAULT_LABEL_LANG


def project_to_dict(project: Project) -> dict[str, Any]:
    """The ``project.json`` content: everything except the polyline geometry."""
    return {
        "format": PROJECT_FORMAT,
        "version": PROJECT_VERSION,
        "provenance": project.provenance,
        "spec": spec_to_dict(project.spec),
        "spec_hash": spec_hash(project.spec),
        "render": asdict(project.render),
        "title": project.plot.title,
        "subtitle": project.plot.subtitle,
        "label_lang": project.label_lang,
        "labels": [label_to_dict(lbl) for lbl in project.plot.labels],
    }


def plot_from_parts(
    polylines: list[Polyline], labels: list[Label], title: str = "", subtitle: str = "", plumb_length: float = 1.0
) -> Plot:
    """Rebuild a :class:`Plot` from loaded parts.

    ``data_extent`` is derived from the polylines; ``plumb_length`` comes
    from the spec.
    """
    return Plot(
        polylines=polylines,
        labels=labels,
        plumb_xy=(0.0, 0.0),
        data_extent=data_extent(polylines),
        plumb_length=plumb_length,
        title=title,
        subtitle=subtitle,
    )


# --- labels -------------------------------------------------------------------


def label_to_dict(label: Label) -> dict[str, Any]:
    """One ``labels`` entry of ``project.json``, coordinates rounded to :data:`LABEL_DECIMALS`."""
    return {
        "text": label.text,
        "x": round(label.x, LABEL_DECIMALS),
        "y": round(label.y, LABEL_DECIMALS),
        "hidden": label.hidden,
        "ha": label.ha,
        "va": label.va,
        "kind": label.kind,
        "selector": label.selector,
    }


def label_from_dict(data: dict[str, Any]) -> Label:
    """Inverse of :func:`label_to_dict`.

    Only ``text``, ``x`` and ``y`` are required, so a hand-added label can
    be short: it defaults to centred, visible, of kind ``"custom"``.

    Raises:
        KeyError: If ``text``, ``x`` or ``y`` is missing.
    """
    return Label(
        text=data["text"],
        x=float(data["x"]),
        y=float(data["y"]),
        ha=data.get("ha", "center"),
        va=data.get("va", "center"),
        kind=data.get("kind", "custom"),
        selector=data.get("selector", {}),
        hidden=data.get("hidden", False),
    )


# --- render hints -------------------------------------------------------------


_HINT_FIELDS = {f.name for f in fields(RenderHints)}


def hints_from_dict(data: dict[str, Any]) -> RenderHints:
    """Inverse of ``asdict(hints)``: rebuild overlays and re-tuplize sizes.

    Missing keys take the defaults; keys of removed settings are dropped.
    """
    data = dict(data)
    data["overlays"] = [Overlay(**{**o, "rect": tuple(o["rect"])}) for o in data.get("overlays", [])]
    for key in ("figsize", "axes_rect", "title_xy", "subtitle_xy"):
        if key in data:
            data[key] = tuple(data[key])
    # Keys of removed settings are ignored: the custom SVG backend's canvas
    # size, and the single ``line_color`` that daylines and hourlines shared.
    data = {k: v for k, v in data.items() if k in _HINT_FIELDS}
    return RenderHints(**data)


# --- polylines <-> flat arrays --------------------------------------------------


def polylines_to_arrays(polylines: list[Polyline]) -> dict[str, np.ndarray]:
    """Flatten *polylines* into arrays for ``np.savez``.

    ``x``/``y`` hold every sample back to back and line ``i`` spans
    ``offsets[i]:offsets[i+1]``. Per-line metadata goes in parallel arrays,
    with ``""`` / ``-1`` where a key is absent.
    """
    lengths = [p.xs.size for p in polylines]
    return {
        "x": np.concatenate([p.xs for p in polylines]) if polylines else np.empty(0),
        "y": np.concatenate([p.ys for p in polylines]) if polylines else np.empty(0),
        "offsets": np.concatenate([[0], np.cumsum(lengths)]).astype(np.int64),
        "kind": np.array([p.kind for p in polylines], dtype=str),
        "date": np.array([p.metadata.get("date", "") for p in polylines], dtype=str),
        "hour": np.array([p.metadata.get("hour", -1) for p in polylines], dtype=np.int64),
        "minute_offset": np.array([p.metadata.get("minute_offset", -1) for p in polylines], dtype=np.int64),
    }


def polylines_from_arrays(arrays: dict[str, np.ndarray]) -> list[Polyline]:
    """Inverse of :func:`polylines_to_arrays`."""
    offsets = arrays["offsets"]
    polylines = []
    for i, kind in enumerate(arrays["kind"]):
        kind = str(kind)
        lo, hi = int(offsets[i]), int(offsets[i + 1])
        metadata: dict[str, Any] = {}
        if kind == "dayline" and arrays["date"][i]:
            metadata = {"kind": kind, "date": str(arrays["date"][i])}
        elif kind == "hourline" and arrays["hour"][i] >= 0:
            metadata = {"kind": kind, "hour": int(arrays["hour"][i]), "minute_offset": int(arrays["minute_offset"][i])}
        polylines.append(Polyline(kind=kind, xs=arrays["x"][lo:hi], ys=arrays["y"][lo:hi], metadata=metadata))
    return polylines
