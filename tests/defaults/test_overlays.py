import os

import pytest

from accuratum.core.hints import RenderHints
from accuratum.defaults.overlays import DEFAULT_OVERLAYS, PACKAGE_PREFIX, default_render_hints, resolve_image_path


def test_default_overlays_sit_in_the_header_above_the_drawing():
    left, bottom, width, height = RenderHints().axes_rect
    for overlay in DEFAULT_OVERLAYS.values():
        assert overlay.rect[1] >= bottom + height
        assert overlay.rect[1] + overlay.rect[3] <= 1.0


def test_package_images_resolve_to_existing_files():
    for overlay in DEFAULT_OVERLAYS.values():
        assert overlay.image_path.startswith(PACKAGE_PREFIX)
        assert os.path.isfile(resolve_image_path(overlay.image_path))


def test_other_paths_are_left_alone():
    assert resolve_image_path("/some/where/logo.png") == "/some/where/logo.png"


def test_default_render_hints_carry_the_default_overlays():
    hints = default_render_hints()
    assert hints.overlays == list(DEFAULT_OVERLAYS.values())
    hints.overlays.clear()
    assert default_render_hints().overlays  # each call gets its own list


@pytest.mark.parametrize("path", ["accuratum:../../etc/passwd", "accuratum:/etc/passwd", "accuratum:fig/../../x.png"])
def test_package_paths_cannot_leave_the_package(path):
    with pytest.raises(ValueError, match="outside the package"):
        resolve_image_path(path)


def test_the_accuratum_logo_ships_with_the_package():
    from accuratum.defaults.overlays import ACCURATUM_LOGO

    assert ACCURATUM_LOGO.startswith(PACKAGE_PREFIX)
    with open(resolve_image_path(ACCURATUM_LOGO), "rb") as f:
        assert f.read(4) == b"\x89PNG"


# --- the compass follows the orientation (issue #51) ---------------------------


def test_each_orientation_has_its_own_bundled_compass():
    from accuratum.core.spec import ORIENTATIONS
    from accuratum.defaults.overlays import COMPASS_IMAGES

    assert set(COMPASS_IMAGES) == set(ORIENTATIONS)
    assert COMPASS_IMAGES == {
        "south_up": PACKAGE_PREFIX + "fig/compass_S.png",
        "north_up": PACKAGE_PREFIX + "fig/compass_N.png",
    }
    assert len(set(COMPASS_IMAGES.values())) == len(ORIENTATIONS)
    for path in COMPASS_IMAGES.values():
        with open(resolve_image_path(path), "rb") as f:
            assert f.read(4) == b"\x89PNG"


def test_default_overlays_are_the_south_up_ones():
    from accuratum.defaults.overlays import default_overlays

    assert default_overlays() == DEFAULT_OVERLAYS == default_overlays("south_up")


def test_north_up_default_hints_carry_the_north_up_compass_in_the_same_place():
    from accuratum.defaults.overlays import COMPASS_IMAGES

    south = {o.name: o for o in default_render_hints().overlays}
    north = {o.name: o for o in default_render_hints("north_up").overlays}
    assert north["compass"].image_path == COMPASS_IMAGES["north_up"]
    assert north["compass"].rect == south["compass"].rect
    assert north["logo"] == south["logo"]


def test_unknown_orientation_is_rejected():
    with pytest.raises(ValueError, match="orientation"):
        default_render_hints("east_up")


@pytest.mark.parametrize("old, new", [("south_up", "north_up"), ("north_up", "south_up")])
def test_matching_compass_swaps_a_default_compass_for_the_new_orientation(old, new):
    from accuratum.defaults.overlays import COMPASS_IMAGES, matching_compass

    hints = matching_compass(default_render_hints(old), new)
    assert {o.name: o.image_path for o in hints.overlays}["compass"] == COMPASS_IMAGES[new]


def test_matching_compass_keeps_a_compass_chosen_by_the_user():
    from dataclasses import replace

    from accuratum.defaults.overlays import matching_compass

    base = default_render_hints()
    mine = replace(base, overlays=[replace(o, image_path="/home/me/rose.png") for o in base.overlays])
    assert matching_compass(mine, "north_up") == mine


# --- retired bundled compasses still load ---------------------------------------


@pytest.mark.parametrize(
    "old, orientation", [("accuratum:fig/rosa.png", "south_up"), ("accuratum:fig/compass_north_up.png", "north_up")]
)
def test_a_retired_bundled_compass_resolves_to_its_replacement(old, orientation):
    # Projects saved before the compasses were renamed point at files that are gone.
    from accuratum.defaults.overlays import COMPASS_IMAGES

    assert resolve_image_path(old) == resolve_image_path(COMPASS_IMAGES[orientation])
    assert os.path.isfile(resolve_image_path(old))


@pytest.mark.parametrize("old", ["accuratum:fig/rosa.png", "accuratum:fig/compass_north_up.png"])
@pytest.mark.parametrize("orientation", ["south_up", "north_up"])
def test_matching_compass_replaces_a_retired_bundled_compass(old, orientation):
    from dataclasses import replace

    from accuratum.defaults.overlays import COMPASS_IMAGES, matching_compass

    base = default_render_hints()
    saved = replace(base, overlays=[replace(o, image_path=old) if o.name == "compass" else o for o in base.overlays])
    hints = matching_compass(saved, orientation)
    assert {o.name: o.image_path for o in hints.overlays}["compass"] == COMPASS_IMAGES[orientation]
