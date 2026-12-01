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

    #stop if the catalog axis ratio is missing or impossible.
    if not np.isfinite(ba) or not (0 < ba <= 1):
        raise ValueError(f"Invalid axis ratio b/a = {ba}; expected 0 < b/a <= 1.")

    #estimate inclination from the axis ratio of a tilted circular disk.
    inc = np.degrees(np.arccos(ba))

    #keep the inclination within the fit bounds.
    inc = np.clip(inc, 5, 85)

    #fit a plane to find the direction in which velocities increase.
    plane = np.column_stack((x, y, np.ones_like(x)))
    a, b, _ = np.linalg.lstsq(plane, v, rcond=None)[0]

    #convert that direction to a position angle in degrees.
    pa = np.degrees(np.arctan2(a, b)) % 360

    #estimate the bulk velocity using the median.
    v_bulk = np.median(v)

    #estimate the rotation speed and correct for inclination.
    v_max = np.percentile(np.abs(v - v_bulk), 95) / np.sin(np.radians(inc))

    #estimate the rotation scale as one fifth of the largest measured radius.
    h = 0.2 * np.max(np.hypot(x, y))

    #return the seven guesses in the model's parameter order.
    return np.array([0.0, 0.0, pa, inc, v_max, h, v_bulk])