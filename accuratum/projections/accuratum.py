"""Accuratum projection — vertical plumb on horizontal ground.

Pure math: takes solar (alt, az) angles, returns 2-D shadow coordinates.
No astropy, no datetimes, no spec types. This is the interface that
future sundial types (vertical wall, equatorial, analemmatic) will
parallel.

Convention: the ground seen from above, turned 180° so that +y points
geographic south and +x points west, as the default compass rose (S up)
shows. The sun at az=90° (east) casts the shadow west, to x = +1. It must
stay a rotation, never a mirror image (issue #27).
"""

import numpy as np


def project(
    alt_deg: np.ndarray,
    az_deg: np.ndarray,
    plumb_length: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Project solar angles to the ``(x, y)`` of the plumb's shadow tip.

    The plumb stands at the origin; +x is west and +y south (see the module
    docstring and ``docs/adr/0006-dial-is-a-rotation-not-a-mirror.md``).

    Args:
        alt_deg: Solar altitude in degrees; must be above 0.
        az_deg: Solar azimuth in degrees east of north.
        plumb_length: Height of the plumb; the output is in the same unit.

    Returns:
        ``(x, y)`` arrays shaped like the inputs. Only samples with the sun
        above the horizon are meaningful: ``alt = 0`` gives inf, and
        ``alt < 0`` a finite point on the wrong side of the plumb, so
        callers feed only above-horizon samples (the time grids stop at the
        horizon cut).
    """
    alt_rad = np.deg2rad(alt_deg)
    az_rad = np.deg2rad(az_deg)
    shadow_length = plumb_length / np.tan(alt_rad)
    return shadow_length * np.sin(az_rad), shadow_length * np.cos(az_rad)
