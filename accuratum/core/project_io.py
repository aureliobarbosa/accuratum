"""File I/O for a project folder: ``project.json`` plus ``polylines.npz``.

Both files carry the spec's hash (:func:`accuratum.core.spec.spec_hash`).
On load:

- the hash of the spec in ``project.json`` must match the hash stored next
  to it; otherwise the spec was hand-edited after the geometry was computed,
  and the project must be regenerated (:class:`StaleProjectError`);
- a missing ``polylines.npz`` is recomputed from the spec and written back.
  Labels are kept, since the geometry is identical;
- an ``npz`` computed from a different spec is rejected;
- a ``project.json`` without ``title``/``subtitle`` (saved before they
  existed) gets the default texts;
- one without ``label_lang`` (saved before issue #18) gets the default
  language. Its saved label texts are kept as they are;
- an older format ``version`` (2) loads as it is and is saved back as
  :data:`~accuratum.core.project.PROJECT_VERSION`; a newer one, written by
  a newer accuratum, is refused (:func:`read_project_json`).

The folder is self-contained (issue #60, ADR-0017). An overlay image is
stored in ``project.json`` in one of three forms:

- ``accuratum:fig/...``: a bundled image, kept as it is;
- a path relative to the folder, such as ``images/logo.png``: the form
  :func:`save_project` writes for any other image. A file outside the
  folder is copied into :data:`IMAGES_DIR` first, under the overlay's
  name (``logo.png``, ``compass.png``);
- an absolute path: written by builds before issue #60. It still loads,
  and the next save copies the file in.

In memory (a loaded :class:`Project`) image paths are ordinary file paths:
:func:`load_project` joins the relative ones to the folder, and refuses
one that leads out of it (``../x.png``).
"""

import json
import os
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from accuratum.core.builder import build_plot
from accuratum.core.hints import Overlay, RenderHints
from accuratum.core.project import (
    PROJECT_VERSION,
    Project,
    hints_from_dict,
    label_from_dict,
    plot_from_parts,
    polylines_from_arrays,
    polylines_to_arrays,
    project_to_dict,
)
from accuratum.core.spec import spec_from_dict, spec_hash
from accuratum.defaults.labels import DEFAULT_LABEL_LANG
from accuratum.defaults.overlays import PACKAGE_PREFIX
from accuratum.defaults.titles import default_subtitle, default_title

PROJECT_FILE = "project.json"
DATASET_FILE = "polylines.npz"
IMAGES_DIR = "images"
"""Where :func:`save_project` copies the custom overlay images, inside the folder."""


class StaleProjectError(ValueError):
    """The spec and the saved geometry no longer belong together."""


def save_project(project: Project, directory: str | Path) -> None:
    """Write *project* into *directory*, creating it if needed.

    Custom overlay images outside *directory* are copied into its
    :data:`IMAGES_DIR` and saved relative to it, so the folder can be moved
    or sent as it is (see the module docstring). *project* is not changed.

    Saving over a project replaces ``project.json`` in one step (a temporary
    file, then :func:`os.replace`), so a failed save leaves the old one whole.
    A copy in :data:`IMAGES_DIR` that the old ``project.json`` used and the
    new one doesn't (a replaced logo) is then deleted, and so is the folder
    if that leaves it empty; no other file is.

    Raises:
        FileNotFoundError: If a custom overlay image doesn't exist.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    previous = _copies_used_by(directory)
    portable = replace(project, render=_images_saved_in(project.render, directory))
    _write_atomically(directory / PROJECT_FILE, _format_project_json(project_to_dict(portable)))
    _save_dataset(project, directory)
    unused = previous - _copies_used_by(directory)
    for copy in unused:
        copy.unlink(missing_ok=True)
    if unused and not any((directory / IMAGES_DIR).iterdir()):
        (directory / IMAGES_DIR).rmdir()


def load_project(directory: str | Path) -> Project:
    """Load the project in *directory*. See the module docstring for the rules.

    May recompute and write ``polylines.npz`` if it is missing.

    Raises:
        StaleProjectError: If the spec was edited after its geometry was
            computed, or the ``npz`` belongs to another spec.
        ValueError: If a newer accuratum saved the project, its
            spec is malformed or out of bounds, or an image path leads out
            of *directory*.
        FileNotFoundError: If there is no ``project.json``.
    """
    directory = Path(directory)
    data = read_project_json(directory)
    spec = spec_from_dict(data["spec"])
    expected = spec_hash(spec)
    if data.get("spec_hash") != expected:
        raise StaleProjectError(
            f"the spec in {directory / PROJECT_FILE} was edited after its geometry was computed; "
            "regenerate the project (label edits will be lost)."
        )

    labels = [label_from_dict(lbl) for lbl in data.get("labels", [])]
    dataset = directory / DATASET_FILE
    if dataset.is_file():
        with np.load(dataset, allow_pickle=False) as npz:
            if str(npz["spec_hash"]) != expected:
                raise StaleProjectError(f"{dataset} was computed from a different spec than {PROJECT_FILE}.")
            polylines = polylines_from_arrays(dict(npz))
    else:
        polylines = build_plot(spec).polylines

    title = data.get("title", default_title(spec))
    subtitle = data.get("subtitle", default_subtitle(spec))
    project = Project(
        spec=spec,
        plot=plot_from_parts(polylines, labels, title, subtitle, spec.plumb_length),
        render=images_found_in(hints_from_dict(data.get("render", {})), directory),
        provenance=data.get("provenance", {}),
        label_lang=data.get("label_lang", DEFAULT_LABEL_LANG),
    )
    if not dataset.is_file():
        _save_dataset(project, directory)
    return project


def read_project_json(directory: str | Path) -> dict[str, Any]:
    """The parsed ``project.json`` of *directory*, once its format version is known to be readable.

    Older versions are read as they are (the loaders fill in what they
    lack); :func:`save_project` writes :data:`PROJECT_VERSION`.

    Raises:
        ValueError: If the file is not JSON, or a newer accuratum saved it.
        FileNotFoundError: If there is no ``project.json``.
    """
    data = json.loads((Path(directory) / PROJECT_FILE).read_text(encoding="utf-8"))
    version = data.get("version", PROJECT_VERSION)
    if version > PROJECT_VERSION:
        raise ValueError(
            f"this project was saved by a newer accuratum (format {version}; this one reads up to "
            f"{PROJECT_VERSION}). Upgrade accuratum (pip install -U accuratum)."
        )
    return data


def _write_atomically(path: Path, text: str) -> None:
    """Write *text* to *path* through a temporary file beside it, so *path* is never half written."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _copies_used_by(directory: Path) -> set[Path]:
    """The files in *directory*'s :data:`IMAGES_DIR` that its ``project.json`` uses, resolved.

    Empty if there is no readable ``project.json``: nothing then counts as
    a copy that may be deleted.
    """
    try:
        data = json.loads((directory / PROJECT_FILE).read_text(encoding="utf-8"))
        overlays = data["render"]["overlays"]
        paths = [overlay["image_path"] for overlay in overlays]
    except (OSError, ValueError, KeyError, TypeError):
        return set()
    images = (directory / IMAGES_DIR).resolve()
    used = set()
    for path in paths:
        if isinstance(path, str) and not path.startswith(PACKAGE_PREFIX):
            resolved = (directory / path).resolve()
            if resolved.is_relative_to(images):
                used.add(resolved)
    return used


def _save_dataset(project: Project, directory: Path) -> None:
    """Write ``polylines.npz``: the flattened geometry, stamped with the spec's hash."""
    arrays = polylines_to_arrays(project.plot.polylines)
    np.savez_compressed(directory / DATASET_FILE, spec_hash=np.array(spec_hash(project.spec)), **arrays)


def _format_project_json(data: dict[str, Any]) -> str:
    """Pretty JSON that stays short to read and edit.

    One label per line, and lists of numbers (rects, sizes) inline.
    """
    return _pretty(data, 0) + "\n"


def _pretty(value: Any, level: int) -> str:
    """JSON for *value* at nesting *level*: dicts and lists of containers one item per line, the rest inline."""
    pad = "  " * (level + 1)
    if isinstance(value, dict) and value:
        items = [f"{pad}{json.dumps(k)}: {_pretty_item(k, v, level + 1)}" for k, v in value.items()]
        return "{\n" + ",\n".join(items) + "\n" + "  " * level + "}"
    if isinstance(value, list) and value and any(isinstance(v, (dict, list)) for v in value):
        return "[\n" + ",\n".join(pad + _pretty(v, level + 1) for v in value) + "\n" + "  " * level + "]"
    return json.dumps(value)


def _pretty_item(key: str, value: Any, level: int) -> str:
    """Like :func:`_pretty`, except that the ``labels`` list keeps each label on one line."""
    if key == "labels" and value:
        pad = "  " * (level + 1)
        return "[\n" + ",\n".join(pad + json.dumps(lbl) for lbl in value) + "\n" + "  " * level + "]"
    return _pretty(value, level)


def images_found_in(hints: RenderHints, directory: str | Path) -> RenderHints:
    """*hints* as read from ``project.json``, with folder-relative image paths joined to *directory*.

    Bundled (``accuratum:``) and absolute paths are kept. A file is not
    required to exist: the caller says which image is missing when it draws.

    Raises:
        ValueError: If a relative path leads out of *directory* (``..``, or a
            link that points outside), which would make the folder depend on
            what sits next to it.
    """
    directory = Path(directory)
    overlays = []
    for overlay in hints.overlays:
        path = overlay.image_path
        if not path.startswith(PACKAGE_PREFIX) and not Path(path).is_absolute():
            joined = directory / path
            if not joined.resolve().is_relative_to(directory.resolve()):
                raise ValueError(f"{_role(overlay)} image {path!r} leads outside the project folder.")
            overlay = replace(overlay, image_path=str(joined))
        overlays.append(overlay)
    return replace(hints, overlays=overlays)


def _images_saved_in(hints: RenderHints, directory: Path) -> RenderHints:
    """*hints* with every custom image inside *directory*, as a path relative to it.

    An image already in the folder is only made relative. One outside is
    copied to ``images/<overlay name><suffix>``; a name that another overlay
    already uses gets ``-2``, ``-3``... so no copy overwrites an image the
    project still needs.

    Raises:
        FileNotFoundError: If a custom image doesn't exist.
    """
    root = directory.resolve()
    sources = [_custom_source(overlay) for overlay in hints.overlays]
    taken = {source for source in sources if source is not None and source.is_relative_to(root)}
    overlays = []
    for overlay, source in zip(hints.overlays, sources):
        if source is None:
            overlays.append(overlay)
            continue
        if not source.is_relative_to(root):
            target = _free_image_path(root / IMAGES_DIR, overlay.name or "overlay", source.suffix, taken)
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(source, target)
            taken.add(target)
            source = target
        overlays.append(replace(overlay, image_path=source.relative_to(root).as_posix()))
    return replace(hints, overlays=overlays)


def _custom_source(overlay: Overlay) -> Path | None:
    """The resolved file of a custom overlay image, or ``None`` for a bundled one.

    Raises:
        FileNotFoundError: If the file doesn't exist.
    """
    if overlay.image_path.startswith(PACKAGE_PREFIX):
        return None
    source = Path(overlay.image_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"{_role(overlay)} image not found: {overlay.image_path}")
    return source


def _free_image_path(folder: Path, stem: str, suffix: str, taken: set[Path]) -> Path:
    """``folder/<stem><suffix>``, or ``<stem>-2<suffix>``, ``-3``... if that one is *taken*."""
    candidate, number = folder / f"{stem}{suffix}", 1
    while candidate in taken:
        number += 1
        candidate = folder / f"{stem}-{number}{suffix}"
    return candidate


def _role(overlay: Overlay) -> str:
    """The overlay's name for messages (``logo``), or ``overlay`` if it has none."""
    return overlay.name or "overlay"
