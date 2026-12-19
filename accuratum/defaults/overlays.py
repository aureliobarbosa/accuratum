"""The default overlay images and render settings, and package image paths.

Package images are stored in project files as ``accuratum:<path>``, so a
project folder works on any machine with the package installed. Both
default overlays sit in the header band above ``RenderHints.axes_rect``.

The default compass follows the drawing's orientation (issue #51): S up
over a south-up dial, N up over a north-up one, so it always points the
way the drawing does (``docs/adr/0013-north-up-is-south-up-turned-180.md``).
"""

from dataclasses import replace
from importlib.resources import files
from pathlib import Path

from accuratum.core.hints import Overlay, RenderHints
from accuratum.core.spec import DEFAULT_ORIENTATION, ORIENTATIONS

PACKAGE_PREFIX = "accuratum:"
DEFAULT_LABEL_FONTSIZE = 7.0
ACCURATUM_LOGO = PACKAGE_PREFIX + "fig/logo.png"  # the project's own logo
COMPASS_IMAGES = {
    "south_up": PACKAGE_PREFIX + "fig/compass_S.png",
    "north_up": PACKAGE_PREFIX + "fig/compass_N.png",
}
"""The bundled compass rose for each orientation of :data:`~accuratum.core.spec.ORIENTATIONS`."""
RETIRED_IMAGES = {
    PACKAGE_PREFIX + "fig/rosa.png": COMPASS_IMAGES["south_up"],
    PACKAGE_PREFIX + "fig/compass_north_up.png": COMPASS_IMAGES["north_up"],
}
"""Bundled images that are gone, and the ones that replace them.

Projects saved before the all-black compasses (issue #51) still point at
the old names; :func:`resolve_image_path` and :func:`matching_compass`
read them as their replacements.
"""
_LOGO_RECT = (0.12, 0.82, 0.12, 0.12)
_COMPASS_RECT = (0.78, 0.82, 0.12, 0.12)


def default_overlays(orientation: str = DEFAULT_ORIENTATION) -> dict[str, Overlay]:
    """The default logo and compass by name, with the compass for *orientation*.

    Raises:
        ValueError: If *orientation* is not one of :data:`~accuratum.core.spec.ORIENTATIONS`.
    """
    if orientation not in ORIENTATIONS:
        raise ValueError(f"orientation must be one of {', '.join(ORIENTATIONS)}, got {orientation!r}.")
    return {
        "logo": Overlay(image_path=PACKAGE_PREFIX + "fig/unb_basic.jpg", rect=_LOGO_RECT, name="logo"),
        "compass": Overlay(image_path=COMPASS_IMAGES[orientation], rect=_COMPASS_RECT, name="compass"),
    }


DEFAULT_OVERLAYS = default_overlays()  # south up, the default orientation


def default_render_hints(orientation: str = DEFAULT_ORIENTATION) -> RenderHints:
    """Render settings for a new project: the default overlays for *orientation* and the label size.

    Raises:
        ValueError: If *orientation* is unknown.
    """
    overlays = list(default_overlays(orientation).values())
    return RenderHints(overlays=overlays, label_fontsize=DEFAULT_LABEL_FONTSIZE)


def matching_compass(hints: RenderHints, orientation: str) -> RenderHints:
    """*hints* with a bundled compass swapped for the one of *orientation*.

    For a project whose orientation was edited: a default compass of the
    other orientation would point the wrong way. A retired bundled compass
    (:data:`RETIRED_IMAGES`) counts as bundled. Any other image, chosen by
    the user, is kept as given.
    """
    bundled = set(COMPASS_IMAGES.values()) | set(RETIRED_IMAGES)
    overlays = [
        replace(o, image_path=COMPASS_IMAGES[orientation]) if o.image_path in bundled else o for o in hints.overlays
    ]
    return replace(hints, overlays=overlays)


def resolve_image_path(path: str) -> str:
    """Turn an ``accuratum:`` path into a file path inside the installed package.

    A retired bundled image (:data:`RETIRED_IMAGES`) resolves to its
    replacement. Any other path is returned unchanged.

    Raises:
        ValueError: If it points outside the package (``accuratum:../..``),
            since project files may come from someone else.
    """
    if not path.startswith(PACKAGE_PREFIX):
        return path
    path = RETIRED_IMAGES.get(path, path)
    root = Path(str(files("accuratum"))).resolve()
    resolved = (root / path.removeprefix(PACKAGE_PREFIX)).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"{path!r} points outside the package.")
    return str(resolved)
