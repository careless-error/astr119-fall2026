"""Notebook 2 as functions: fit the velocity field and extract the rotation curve.

Code moved from 02_base_curve.ipynb, plus initial_guesses() from rotcurve_guesses.py.
"""

import sys
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from scipy.optimize import least_squares

#so the instructor's module can be imported from here
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "manga"))
import mangaRotCurves

FIG_DIR = HERE / "figures"


'''
Return the 7 starting parameters, in the order of velocity_field.par_name:
x0, y0 (pixels), PA (deg), inclination (deg), Vmax (km/s), h (pixels),
bulk velocity (km/s).

x, y : spaxel positions measured from the cube centre (pixels)
v    : line-of-sight velocities (km/s)
ba   : catalog axis ratio b/a (nsa_elpetro_ba)
'''
def initial_guesses(x, y, v, ba):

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


'''
Fit the 7-parameter mangaRotCurves disk model to the velocity map.
Return the velocity_field object and the best-fit parameters.
'''
def fit_velocity_field(x, y, v, ve, ba):

    #create the velocity field object for fitting.
    vf = mangaRotCurves.velocity_field(x, y, v, ve)

    #set starting guesses for the seven model parameters.
    #CHANGE: the notebook used its own plane fit with inclination 45 and Vmax 200.
    #this now calls initial_guesses() above, which does the same plane fit
    #and also takes inclination from b/a.
    guess_par = initial_guesses(x, y, v, ba)

    #set limits for the fitted parameters.
    lower_bounds = [-10, -10, 0, 5, 1, 0.1, -np.inf]
    upper_bounds = [10, 10, 360, 85, 500, 100, np.inf]

    #CHANGE: initial_guesses can return Vmax above the 500 km/s bound, and
    #least_squares fails if a guess is outside the bounds. Clip until you decide.
    guess_par = np.clip(guess_par, lower_bounds, upper_bounds)

    #allow all seven parameters to change during the fit.
    vf.free_par()

    #fit the model to the measured velocities.
    result = least_squares(
        vf.chi,
        guess_par,
        bounds=(lower_bounds, upper_bounds),
        x_scale="jac"
    )

    #stop if the fit did not converge.
    if not result.success:
        raise RuntimeError(result.message)

    #save the best-fit parameters and update the velocity field.
    best_par = result.x.copy()
    vf.fill_par(best_par)
    return vf, best_par


'''
Return r (pixels), v_rot, and v_rot_err for spaxels near the major axis.
'''
def extract_rotation_curve(vf, best_par, wedge_deg=30):

    #calculate each spaxel's radius and angle in the galaxy's disk.
    r, theta = vf.polar_coordinates(best_par[:4])

    #calculate how the disk's tilt and position affect the observed velocity.
    cos_theta = np.cos(np.radians(theta))
    projection = cos_theta * np.sin(np.radians(best_par[3]))

    #keep measurements within 30 degrees of either side of the major axis.
    #velocities near the minor axis cannot be reliably deprojected.
    #CHANGE: the 30 degrees is now the argument wedge_deg.
    keep = (np.abs(cos_theta) >= np.cos(np.radians(wedge_deg))) & (r > 0)

    #subtract the bulk velocity and correct for the viewing angle.
    v_rot = (vf.v[keep] - best_par[6]) / projection[keep]

    #apply the same correction to the measurement errors.
    v_rot_err = vf.ve[keep] / np.abs(projection[keep])
    r = r[keep]

    return r, v_rot, v_rot_err


'''
Save the measured rotation speeds and the best-fit curve to figures/.
'''
def plot_rotation_curve(vf, best_par, r, v_rot, v_rot_err, plateifu):

    #calculate a smooth rotation curve from the best-fit model.
    r_model = np.linspace(0, r.max(), 200)
    v_model = vf.rotation_curve(r_model, best_par[4:6])

    #create the figure.
    fig, ax = plt.subplots(figsize=(8, 6))

    #plot the measured rotation speeds with their errors.
    ax.errorbar(r, v_rot, yerr=v_rot_err, fmt=".", alpha=0.4, label="Measurements")

    #plot the best-fit rotation curve.
    ax.plot(r_model, v_model, color="red", label="Best-fit model")

    #label the plot.
    ax.set_xlabel("Radius (pixels)")
    ax.set_ylabel("Rotation speed (km/s)")
    ax.set_title(f"Rotation curve: {plateifu}")
    ax.legend()

    #save the figure.
    #CHANGE: plt.show() became plt.close(fig) for batch runs.
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"rotation_curve_{plateifu}.png", dpi=200)
    plt.close(fig)
