"""
Compare two models of the rotation curve: a stellar disk alone, and a stellar
disk plus a pseudo-isothermal dark-matter halo. Same method as notebook 3.

Assumptions:
  - all of the catalog stellar mass is in one thin exponential disk
    (no bulge, no gas), and that mass is held fixed.
  - the halo is pseudo-isothermal: constant density in the core,
    falling as 1/r^2 far outside it.
"""

from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from astropy.cosmology import Planck18 as cosmo
from astropy import units as u
from scipy.optimize import curve_fit
from scipy.special import ive, kve

HERE = Path(__file__).resolve().parent
#CHANGE: figures are saved in each galaxy's folder (velocity_map.figure_path).
from velocity_map import figure_path

#gravitational constant in kpc (km/s)^2 per solar mass.
G = 4.30091e-6

#fit limits: (lower, upper) for [R_d] in the disk-only fit and for
#[R_d (kpc), rho0 (solar masses/pc^3), r_c (kpc)] in the disk + halo fit.
#main.check_fit flags a fit that ends on one of these limits.
DISK_BOUNDS = ([0.05], [100])
HALO_BOUNDS = ([0.05, 1e-10, 0.05], [100, 100, 100])

#another disk + halo solution "fits about equally well" if its chi-squared is
#within this amount of the best, after dividing by the reduced chi-squared so
#the difference is in units of the actual scatter (4 is about 2 sigma).
SIMILAR_SOLUTIONS = 4


'''
Return radii in kpc and the stellar mass in solar masses.
'''
def to_physical_units(r, z, mass_catalog):

    #calculate how many kiloparsecs correspond to one arcsecond.
    kpc_per_arcsec = cosmo.kpc_proper_per_arcmin(z).to(u.kpc / u.arcsec)

    #convert radii from pixels to kiloparsecs using 0.5 arcseconds per pixel.
    r_kpc = r * 0.5 * kpc_per_arcsec.value

    #apply the catalog's little-h correction to get stellar mass in solar masses.
    stellar_mass = mass_catalog / cosmo.h**2

    return r_kpc, stellar_mass


# ---------- Model A: stellar disk only ----------

'''
Rotation speed (km/s) of a thin exponential disk at radius r_kpc (kpc).
R_d is the disk scale length (kpc); stellar_mass is the disk mass (solar masses).
Uses v^2 = 4 pi G Sigma0 R_d y^2 [I0(y)K0(y) - I1(y)K1(y)], with y = r / (2 R_d).
'''
def v_disk(r_kpc, R_d, stellar_mass):

    #central surface mass density of the disk (solar masses per kpc^2).
    sigma0 = stellar_mass / (2 * np.pi * R_d**2)

    #dimensionless radius.
    y = r_kpc / (2 * R_d)

    #modified Bessel function terms. ive and kve include factors of
    #exp(-y) and exp(+y) that cancel in each product, which avoids overflow.
    bessel = ive(0, y) * kve(0, y) - ive(1, y) * kve(1, y)

    return np.sqrt(4 * np.pi * G * sigma0 * R_d * y**2 * bessel)


# ---------- Model B: disk + pseudo-isothermal halo ----------

'''
Rotation speed (km/s) of a pseudo-isothermal halo at radius r_kpc (kpc).
rho0 is the central density (solar masses per cubic parsec); r_c is the core radius (kpc).
Uses v^2 = 4 pi G rho0 r_c^2 [1 - (r_c / r) arctan(r / r_c)].
'''
def v_halo(r_kpc, rho0, r_c):

    #convert the central density to solar masses per cubic kpc.
    rho0_kpc = rho0 * 1e9

    #dimensionless radius.
    x = r_kpc / r_c

    return np.sqrt(4 * np.pi * G * rho0_kpc * r_c**2 * (1 - np.arctan(x) / x))


'''
Disk + halo rotation speed (km/s). The two speeds add in quadrature,
because the gravitational pulls (v^2 / r) of the two parts add.
'''
def v_total(r_kpc, R_d, rho0, r_c, stellar_mass):
    return np.sqrt(v_disk(r_kpc, R_d, stellar_mass)**2 + v_halo(r_kpc, rho0, r_c)**2)


# ---------- Fitting and comparison ----------

'''
Starting guesses for the disk scale length R_d (kpc) in the disk-only fit,
based on the outermost radius of this galaxy's rotation curve (r_kpc, in kpc).
'''
def disk_guesses(r_kpc):
    #CHANGE: based on this galaxy's data instead of fixed values.
    #MaNGA usually reaches 1.5-2.5 half-light radii, about 2.5-4 disk scale
    #lengths, so R_d is likely near 0.25-0.4 of the outermost radius.
    #0.1, 0.25 and 0.5 of it cover small to large disks.
    r_outer = r_kpc.max()
    return [float(np.clip(f * r_outer, DISK_BOUNDS[0][0], DISK_BOUNDS[1][0]))
            for f in (0.1, 0.25, 0.5)]


'''
Starting guesses [R_d (kpc), rho0 (solar masses/pc^3), r_c (kpc)] for the
disk + halo fit, based on this galaxy's own rotation curve. Several are tried
because the fit can have more than one solution.

disk_R_d is the disk-only fit's scale length (kpc).
  - R_d: 0.5, 1 and 2 times disk_R_d (adding a halo usually changes R_d).
  - r_c: 0.1, 0.3, 1 and 3 times the outermost radius, from a small core
    to one larger than the data reach.
  - rho0: chosen so the halo supplies the speed the disk cannot at the
    outermost radius: v_halo^2 = v_outer^2 - v_disk^2. If the disk alone is
    already too fast there, the halo is given half the outer speed instead.
Returns a list of 12 guesses, each clipped to HALO_BOUNDS.
'''
def halo_guesses(r_kpc, v_rot, stellar_mass, disk_R_d):

    #outer speed: median of the outermost 10% of points (km/s).
    r_outer = r_kpc.max()
    outer = r_kpc >= np.percentile(r_kpc, 90)
    v_outer = np.median(v_rot[outer])

    guesses = []
    for R_d in (0.5 * disk_R_d, disk_R_d, 2 * disk_R_d):
        #speed the halo must add at the outermost radius, in quadrature.
        v_need2 = v_outer**2 - v_disk(r_outer, R_d, stellar_mass)**2
        v_need2 = max(v_need2, (0.5 * v_outer)**2)

        for r_c in (0.1 * r_outer, 0.3 * r_outer, r_outer, 3 * r_outer):
            #invert v_halo^2 = 4 pi G rho0 r_c^2 (1 - arctan(x)/x), x = r/r_c,
            #and convert from solar masses per kpc^3 to per pc^3.
            x = r_outer / r_c
            rho0 = v_need2 / (4 * np.pi * G * r_c**2 * (1 - np.arctan(x) / x)) / 1e9
            guess = np.clip([R_d, rho0, r_c], HALO_BOUNDS[0], HALO_BOUNDS[1])
            guesses.append(list(guess))
    return guesses


'''
Fit both models to the rotation curve.

r_kpc, v_rot, v_rot_err: radius (kpc), rotation speed and its error (km/s).
stellar_mass: catalog stellar mass (solar masses), fixed in both models.

Returns a dict of plain numbers (one row of the results file): best-fit
parameters and errors, chi-squared, reduced chi-squared, BIC, and the halo
speed at the outermost radius. Parameter errors are scaled by
sqrt(reduced chi-squared), so they match the actual scatter of the points.
'''
def fit_models(r_kpc, v_rot, v_rot_err, stellar_mass):

    #chi-squared between the data and a model curve.
    def chi_squared(v_model):
        return np.sum(((v_rot - v_model) / v_rot_err)**2)

    #wrap the models so the fixed stellar mass is not a fit parameter.
    def disk_model(r, R_d):
        return v_disk(r, R_d, stellar_mass)

    def halo_model(r, R_d, rho0, r_c):
        return v_total(r, R_d, rho0, r_c, stellar_mass)

    # ----- model A: try each starting guess, keep the lowest chi-squared -----
    best_disk = None
    for guess in disk_guesses(r_kpc):
        par, cov = curve_fit(disk_model, r_kpc, v_rot, p0=[guess],
                             sigma=v_rot_err, absolute_sigma=True,
                             bounds=DISK_BOUNDS)
        chi = chi_squared(disk_model(r_kpc, *par))
        if best_disk is None or chi < best_disk[0]:
            best_disk = (chi, par, cov)

    # ----- model B: same, and keep every solution to check for disagreement -----
    #CHANGE: the starting guesses come from this galaxy's data (halo_guesses).
    #a starting guess that fails to converge is skipped.
    halo_results = []
    for guess in halo_guesses(r_kpc, v_rot, stellar_mass, best_disk[1][0]):
        try:
            par, cov = curve_fit(halo_model, r_kpc, v_rot, p0=guess,
                                 sigma=v_rot_err, absolute_sigma=True,
                                 bounds=HALO_BOUNDS,
                                 x_scale="jac", max_nfev=10000)
        except RuntimeError:
            continue
        halo_results.append((chi_squared(halo_model(r_kpc, *par)), par, cov))
    if not halo_results:
        raise RuntimeError("no disk + halo starting guess converged")
    halo_results.sort(key=lambda result: result[0])
    best_halo = halo_results[0]

    chi_disk, disk_par, disk_cov = best_disk
    chi_halo, halo_par, halo_cov = best_halo

    #reduced chi-squared (chi-squared per degree of freedom) and BIC.
    #BIC = chi-squared + k ln(N); lower is better, and it penalizes extra parameters.
    n = len(r_kpc)
    chi_red_disk = chi_disk / (n - 1)
    chi_red_halo = chi_halo / (n - 3)
    bic_disk = chi_disk + 1 * np.log(n)
    bic_halo = chi_halo + 3 * np.log(n)

    #scale the covariance so the errors match the actual scatter.
    disk_cov = disk_cov * chi_red_disk
    halo_cov = halo_cov * chi_red_halo

    #halo speed at the outermost radius, with its error from the covariance.
    #the gradient is found numerically with small steps in rho0 and r_c.
    R_d, rho0, r_c = halo_par
    r_outer = r_kpc.max()
    step_rho0, step_r_c = rho0 * 1e-5, r_c * 1e-5
    dv_drho0 = (v_halo(r_outer, rho0 + step_rho0, r_c)
                - v_halo(r_outer, rho0 - step_rho0, r_c)) / (2 * step_rho0)
    dv_dr_c = (v_halo(r_outer, rho0, r_c + step_r_c)
               - v_halo(r_outer, rho0, r_c - step_r_c)) / (2 * step_r_c)
    gradient = np.array([0, dv_drho0, dv_dr_c])   #halo speed does not depend on R_d
    v_halo_outer_err = np.sqrt(gradient @ halo_cov @ gradient)

    #chi-squared of the second-best distinct disk + halo solution, to show
    #whether the starting guesses found different answers.
    #TODO: "distinct" here means R_d differs by more than 10%; check this rule.
    chi_halo_alt = np.nan
    for chi, par, _ in halo_results[1:]:
        if abs(par[0] - R_d) > 0.1 * R_d:
            chi_halo_alt = chi
            break

    #CHANGE: keep every distinct solution that fits about equally well, so it
    #can be drawn on the plot and flagged. a clean fit has none.
    similar = []
    for chi, par, _ in halo_results[1:]:
        close = (chi - chi_halo) / chi_red_halo < SIMILAR_SOLUTIONS
        new = all(abs(par[0] - kept[0]) > 0.1 * kept[0] for kept in [halo_par] + similar)
        if close and new:
            similar.append(par)

    disk_err = np.sqrt(np.diag(disk_cov))
    halo_err = np.sqrt(np.diag(halo_cov))

    #CHANGE: when r_c is undetermined (error larger than its value), decide
    #whether it is only a limit because the core lies outside the data:
    #  - r_c beyond the last point: the curve is still rising, every point is
    #    inside the core, and only rho0 is measured -> r_c > r_outer ("lower").
    #  - r_c inside the first point: the halo is already flat everywhere, and
    #    only rho0 * r_c^2 (the flat speed) is measured -> r_c < r_inner ("upper").
    #an undetermined r_c inside the data range is a real problem (no limit).
    r_inner = r_kpc.min()
    r_c_limit = ""
    if halo_err[2] > abs(r_c):
        if r_c > r_outer:
            r_c_limit = "lower"
        elif r_c < r_inner:
            r_c_limit = "upper"

    return {
        "n_points": n,
        "stellar_mass": stellar_mass,
        "r_outer_kpc": r_outer,
        #model A
        "disk_R_d": disk_par[0], "disk_R_d_err": disk_err[0],
        "disk_chi2": chi_disk, "disk_chi2_red": chi_red_disk, "disk_bic": bic_disk,
        #model B
        "halo_R_d": R_d, "halo_R_d_err": halo_err[0],
        "halo_rho0": rho0, "halo_rho0_err": halo_err[1],
        "halo_r_c": r_c, "halo_r_c_err": halo_err[2],
        #"lower": r_c > r_outer_kpc; "upper": r_c < r_inner_kpc; "": measured.
        "halo_r_c_limit": r_c_limit, "r_inner_kpc": r_inner,
        "halo_chi2": chi_halo, "halo_chi2_red": chi_red_halo, "halo_bic": bic_halo,
        "halo_chi2_alt": chi_halo_alt,
        "n_similar_solutions": len(similar),
        #parameter arrays [R_d, rho0, r_c] of those solutions, for the plot.
        #not a plain number, so main.run removes it before saving the results row.
        "similar_solutions": similar,
        #speeds at the outermost radius (km/s)
        "v_disk_only_outer": float(v_disk(r_outer, disk_par[0], stellar_mass)),
        "v_halo_outer": float(v_halo(r_outer, rho0, r_c)),
        "v_halo_outer_err": float(v_halo_outer_err),
        "v_total_outer": float(v_total(r_outer, R_d, rho0, r_c, stellar_mass)),
        #positive means disk + halo is preferred
        "delta_bic": bic_disk - bic_halo,
    }


'''
Plot the rotation curve with both best-fit models and save it in the galaxy's folder.
fit is the dict returned by fit_models.
'''
def plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu):

    #smooth model curves from the best-fit parameters.
    r_model = np.linspace(r_kpc.min(), r_kpc.max(), 200)
    m = fit["stellar_mass"]
    v_model_disk = v_disk(r_model, fit["disk_R_d"], m)
    v_model_halo = v_total(r_model, fit["halo_R_d"], fit["halo_rho0"], fit["halo_r_c"], m)

    #CHANGE: the two parts of the halo model drawn separately (faint), so the
    #share of the speed from the stars and from the halo can be seen.
    v_stars_part = v_disk(r_model, fit["halo_R_d"], m)
    v_halo_part = v_halo(r_model, fit["halo_rho0"], fit["halo_r_c"])

    fig, ax = plt.subplots(figsize=(8, 6))
    ax.errorbar(r_kpc, v_rot, yerr=v_rot_err, fmt="o", ms=3, color="0.35",
                ecolor="0.8", elinewidth=0.8, alpha=0.6, label="Measured")
    ax.plot(r_model, v_model_disk, color="tab:red", lw=2.5,
            label="Stars only (exponential disk)")
    ax.plot(r_model, v_model_halo, color="tab:blue", lw=2.5,
            label="Stars + pseudo-isothermal dark-matter halo")
    ax.plot(r_model, v_stars_part, color="tab:blue", lw=1.2, ls=":",
            label="   stars' share in that model")
    ax.plot(r_model, v_halo_part, color="tab:blue", lw=1.2, ls="--",
            label="   halo's share in that model")

    #other disk + halo solutions that fit about equally well (nothing extra
    #is drawn for a clean fit).
    for i, par in enumerate(fit.get("similar_solutions", [])):
        R_d, rho0, r_c = par
        label = "Other halo solution that fits about as well" if i == 0 else None
        ax.plot(r_model, v_total(r_model, R_d, rho0, r_c, m), color="tab:purple",
                ls="-.", alpha=0.7, label=label)

    ax.set_xlim(0, None)
    ax.set_ylim(0, None)
    ax.set_xlabel("Distance from centre (kpc)")
    ax.set_ylabel("Orbital speed (km/s)")
    ax.legend(loc="lower right", fontsize=10)
    from velocity_map import add_titles
    add_titles(ax, "Can the stars alone explain the rotation?",
               #CHANGE: a fact about the input, not a verdict (the plot is shown
               #before the person is asked whether the fits look right).
               f"{plateifu}  ·  stars' mass from the catalog: "
               f"{fit['stellar_mass'] / 1e9:.0f} billion Suns")

    fig.savefig(figure_path("disk_vs_halo", plateifu), dpi=200)
    plt.close(fig)
