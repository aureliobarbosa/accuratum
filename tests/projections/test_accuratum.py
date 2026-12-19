import numpy as np
import pytest

from accuratum.projections.accuratum import project


def test_sun_overhead_gives_zero_shadow():
    # Sun at zenith: alt=90, any azimuth → shadow at origin
    x, y = project(np.array([90.0]), np.array([0.0]), plumb_length=1.0)
    assert x[0] == pytest.approx(0.0, abs=1e-12)
    assert y[0] == pytest.approx(0.0, abs=1e-12)


# The drawing is the ground seen from above, turned 180° so south is up
# (the compass rose shows S up): +y = south, +x = west. A rotation, never
# a mirror image: issue #27 swapped the compass, and only a mirror image
# was left, with the morning on the wrong side.


def test_sun_due_north_casts_shadow_due_south_which_is_up():
    x, y = project(np.array([45.0]), np.array([0.0]), plumb_length=1.0)
    assert x[0] == pytest.approx(0.0, abs=1e-12)
    assert y[0] == pytest.approx(1.0, rel=1e-6)


def test_sun_due_east_casts_shadow_due_west_which_is_right():
    x, y = project(np.array([45.0]), np.array([90.0]), plumb_length=1.0)
    assert x[0] == pytest.approx(1.0, rel=1e-6)
    assert y[0] == pytest.approx(0.0, abs=1e-12)


def test_drawing_is_a_rotation_of_the_ground_not_a_mirror_image():
    # Seen from above, north lies 90° counterclockwise from east. A rotation
    # keeps that turn; a mirror image reverses it.
    alt = np.array([45.0, 45.0])
    sun_az = np.array([270.0, 180.0])  # shadows due east, then due north
    x, y = project(alt, sun_az)
    east, north = np.array([x[0], y[0]]), np.array([x[1], y[1]])
    assert east[0] * north[1] - east[1] * north[0] == pytest.approx(1.0)


def test_plumb_length_scales_shadow_linearly():
    # Azimuths chosen so both x and y are nonzero (avoids 0/0 in ratios).
    alt = np.array([30.0, 45.0, 60.0])
    az = np.array([45.0, 135.0, 225.0])
    x1, y1 = project(alt, az, plumb_length=1.0)
    x2, y2 = project(alt, az, plumb_length=2.5)
    np.testing.assert_allclose(x2 / x1, 2.5, rtol=1e-9)
    np.testing.assert_allclose(y2 / y1, 2.5, rtol=1e-9)


# North up (issue #51): the south-up drawing turned 180°, never mirrored.


def test_north_up_is_the_south_up_drawing_turned_180_degrees():
    alt = np.array([20.0, 45.0, 70.0])
    az = np.array([45.0, 135.0, 300.0])
    xs, ys = project(alt, az)
    xn, yn = project(alt, az, north_up=True)
    np.testing.assert_allclose(xn, -xs)
    np.testing.assert_allclose(yn, -ys)


def test_north_up_sun_due_south_casts_shadow_due_north_which_is_up():
    x, y = project(np.array([45.0]), np.array([180.0]), north_up=True)
    assert x[0] == pytest.approx(0.0, abs=1e-12)
    assert y[0] == pytest.approx(1.0, rel=1e-6)


def test_north_up_sun_due_east_casts_shadow_due_west_which_is_left():
    x, y = project(np.array([45.0]), np.array([90.0]), north_up=True)
    assert x[0] == pytest.approx(-1.0, rel=1e-6)
    assert y[0] == pytest.approx(0.0, abs=1e-12)


def test_north_up_is_a_rotation_of_the_ground_not_a_mirror_image():
    alt = np.array([45.0, 45.0])
    x, y = project(alt, np.array([270.0, 180.0]), north_up=True)  # shadows due east, then due north
    east, north = np.array([x[0], y[0]]), np.array([x[1], y[1]])
    assert east[0] * north[1] - east[1] * north[0] == pytest.approx(1.0)
