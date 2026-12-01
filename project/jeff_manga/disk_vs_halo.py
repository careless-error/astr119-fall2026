"""Notebook 3 as functions: compare a stellar disk with disk + dark-matter halo.

Code moved from 03_disk_vs_halo.ipynb. The model and fitting steps are still
TODO(human), the same as in the notebook.
"""

import numpy as np
from astropy.cosmology import Planck18 as cosmo
from astropy import units as u


def to_physical_units(r, z, mass_catalog):
    """Return radii in kpc and the stellar mass in solar masses."""

    #calculate how many kiloparsecs correspond to one arcsecond.
    kpc_per_arcsec = cosmo.kpc_proper_per_arcmin(z).to(u.kpc / u.arcsec)

    #convert radii from pixels to kiloparsecs using 0.5 arcseconds per pixel.
    r_kpc = r * 0.5 * kpc_per_arcsec.value

    #apply the catalog's little-h correction to get stellar mass in solar masses.
    stellar_mass = mass_catalog / cosmo.h**2

    return r_kpc, stellar_mass


# ---------- Model A: stellar disk only ----------

def v_disk(r_kpc, *params):
    """Rotation speed (km/s) of the stellar disk at radius r_kpc."""
    # TODO(human):
    #   1. write the disk's rotation speed vs radius
    #   2. decide which parameters are free (e.g. scale length, M/L)
    raise NotImplementedError


# ---------- Model B: disk + pseudo-isothermal halo ----------

def v_halo(r_kpc, rho0, r_c):
    """Rotation speed (km/s) of a pseudo-isothermal halo at radius r_kpc."""
    # TODO(human):
    #   1. write the halo's rotation speed vs radius
    raise NotImplementedError


def v_total(r_kpc, *params):
    """Disk + halo rotation speed (km/s)."""
    # TODO(human):
    #   1. combine v_disk and v_halo (speeds add in quadrature)
    raise NotImplementedError


# ---------- Fitting and comparison ----------

def halo_guesses(r_kpc, v_rot, stellar_mass):
    """Starting guesses for the disk + halo fit."""
    # TODO(human):
    #   1. r_c near where the curve flattens; rho0 from the outer speed
    #   2. could move to rotcurve_guesses.py next to initial_guesses()
    raise NotImplementedError


def fit_models(r_kpc, v_rot, v_rot_err, stellar_mass):
    """Fit both models. Return a dict of best parameters, errors, chi-squared."""
    # TODO(human):
    #   1. curve_fit each model with sigma=v_rot_err
    #   2. repeat with several starting guesses and check the results agree
    #   3. compute chi-squared (and BIC) for each model
    #   4. halo speed at the outermost radius and its uncertainty from the covariance
    raise NotImplementedError


def plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu):
    """Plot data with both model curves; save to figures/."""
    # TODO(human):
    #   1. plot data with both model curves; save to figures/
    raise NotImplementedError
