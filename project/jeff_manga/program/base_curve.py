"""
Fit a rotating-disk model (mangaRotCurves.velocity_field) to the velocity map
and extract the rotation curve: rotation speed vs radius along the major axis.
"""

import sys
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from scipy.optimize import least_squares

#CHANGE: the instructor's module is a copy in this folder, so the program
#does not depend on the manga/ folder next to it.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mangaRotCurves

#CHANGE: figures are saved in each galaxy's folder (velocity_map.figure_path).
from velocity_map import figure_path

#extra velocity error (km/s) added in quadrature to every spaxel for the fit.
#the measured errors include only the noise in the spectrum, but the gas also
#has random and non-circular motions of roughly 10 km/s that a pure rotating
#disk cannot describe. without this floor, the few spaxels with very small
#errors (about 2 km/s) control the fit; in 8079-12704 they pulled the centre
#to the edge of its allowed range. 10 and 15 km/s give nearly the same fit.
ERROR_FLOOR_KMS = 10.0

#limits for the 7 velocity-field parameters, in the order of velocity_field.par_name:
#x0, y0 (pixels), PA (deg), inclination (deg), Vmax (km/s), h (pixels), bulk velocity (km/s).
#main.check_velocity_field flags a fit that ends on one of these limits.
LOWER_BOUNDS = [-10, -10, 0, 5, 1, 0.1, -np.inf]
UPPER_BOUNDS = [10, 10, 360, 85, 500, 100, np.inf]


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

    #CHANGE: guess the centre from the data instead of fixing it at the cube
    #centre: the average position of the measured spaxels. H-alpha usually
    #surrounds the galaxy's centre, so this lands near it; the fit refines it.
    x0, y0 = np.mean(x), np.mean(y)

    #return the seven guesses in the model's parameter order.
    return np.array([x0, y0, pa, inc, v_max, h, v_bulk])


'''
Fit the 7-parameter mangaRotCurves disk model to the velocity map.
Return the velocity_field object and the best-fit parameters.
'''
def fit_velocity_field(x, y, v, ve, ba):

    #create the velocity field object for fitting.
    #CHANGE: the errors include ERROR_FLOOR_KMS added in quadrature:
    #sqrt(ve^2 + floor^2). vf.ve (used for the rotation-curve errors) includes it too.
    ve_fit = np.sqrt(ve**2 + ERROR_FLOOR_KMS**2)
    vf = mangaRotCurves.velocity_field(x, y, v, ve_fit)

    #set starting guesses for the seven model parameters.
    #CHANGE: guesses come from initial_guesses(), which uses the data and b/a.
    guess_par = initial_guesses(x, y, v, ba)

    #set limits for the fitted parameters.
    #CHANGE: the limits are now the constants LOWER_BOUNDS and UPPER_BOUNDS.
    lower_bounds = LOWER_BOUNDS
    upper_bounds = UPPER_BOUNDS

    #move any guess outside the limits onto the nearest limit.
    #least_squares stops with an error if a starting guess is outside the limits.
    #CHANGE: needed because initial_guesses can give Vmax above 500 km/s.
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
Save the measured rotation speeds and the best-fit curve in the galaxy's folder.
kpc_per_pixel converts radii (pixels) to kiloparsecs, so the plot uses the
same distance units as the disk vs. halo plot.
'''
def plot_rotation_curve(vf, best_par, r, v_rot, v_rot_err, plateifu, kpc_per_pixel):

    #CHANGE: radii in kpc instead of pixels.
    to_kpc = kpc_per_pixel
    r_model = np.linspace(0, r.max(), 200)
    v_model = vf.rotation_curve(r_model, best_par[4:6])

    fig, ax = plt.subplots(figsize=(8, 6))
    ax.errorbar(r * to_kpc, v_rot, yerr=v_rot_err, fmt="o", ms=3, color="tab:blue",
                ecolor="0.75", elinewidth=0.8, alpha=0.7, label="Measured (one point per spaxel)")
    ax.plot(r_model * to_kpc, v_model, color="black", lw=2,
            label=r"Fitted spinning disk: $V_{max} \tanh(r/h)$")
    ax.axhline(0, color="0.6", lw=0.8)
    ax.set_xlabel("Distance from centre (kpc)")
    ax.set_xlim(0, None)
    ax.set_ylabel("Orbital speed (km/s)")
    ax.legend(loc="lower right")

    #CHANGE: the subtitle states the fitted tilt and top speed.
    from velocity_map import add_titles
    add_titles(ax, "How fast the gas orbits",
               f"{plateifu}  ·  tilt {best_par[3]:.0f}°, top speed {best_par[4]:.0f} km/s")

    fig.savefig(figure_path("rotation_curve", plateifu), dpi=200)
    plt.close(fig)
