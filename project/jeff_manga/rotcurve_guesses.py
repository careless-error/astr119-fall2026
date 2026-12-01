"""Starting guesses for fitting mangaRotCurves.velocity_field to a velocity map."""

import numpy as np


def initial_guesses(x, y, v, ba):
    """
    Return the 7 starting parameters, in the order of velocity_field.par_name:
    x0, y0 (pixels), PA (deg), inclination (deg), Vmax (km/s), h (pixels),
    bulk velocity (km/s).

    x, y : spaxel positions measured from the cube centre (pixels)
    v    : line-of-sight velocities (km/s)
    ba   : catalog axis ratio b/a (nsa_elpetro_ba)
    """
    # TODO(human): inclination in degrees from the axis ratio ba.
    #   Hint: how does a circle tilted by angle i look on the sky?
    #   Clip it to the fit bounds, 5 to 85 degrees.
    inc = None
    if inc is None:
        raise NotImplementedError("fill in the inclination step")

    # Plane fit v = a*x + b*y + c; (a, b) points toward the receding side.
    plane = np.column_stack((x, y, np.ones_like(x)))
    a, b, _ = np.linalg.lstsq(plane, v, rcond=None)[0]
    pa = np.degrees(np.arctan2(a, b)) % 360

    v_bulk = np.median(v)
    v_max = np.percentile(np.abs(v - v_bulk), 95) / np.sin(np.radians(inc))
    h = 0.2 * np.max(np.hypot(x, y))

    return np.array([0.0, 0.0, pa, inc, v_max, h, v_bulk])
