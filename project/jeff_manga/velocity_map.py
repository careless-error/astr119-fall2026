"""Notebook 1 as functions: load a MaNGA cube, find H-alpha, and measure velocities.

Code moved from 01_velocity_map.ipynb.
"""

from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from astropy.io import fits
from astropy.constants import c

#folders, found from this file so the script runs from any directory.
#CHANGE: notebooks used "../manga" and "figures", which only work from jeff_manga/.
HERE = Path(__file__).resolve().parent
MANGA_DIR = HERE.parent / "manga"
CATALOG_FILE = MANGA_DIR / "drpall-v3_1_1.fits"
FIG_DIR = HERE / "figures"

#use H-alpha's vacuum wavelength, in angstroms.
HALPHA = 6564.632

#get the speed of light in kilometers per second.
C_KMS = c.to("km/s").value


def cube_file(plateifu):
    """Path to the galaxy's LOGCUBE file (not committed, see .gitignore)."""
    return MANGA_DIR / f"manga-{plateifu}-LOGCUBE.fits"


def catalog_values(plateifu):
    """
    Return the galaxy's redshift, catalog stellar mass, and axis ratio b/a.

    CHANGE: notebooks 1 and 3 each had a copy of this lookup; it is now one
    function. NSA_ELPETRO_BA is new: initial_guesses() needs it.
    """
    with fits.open(CATALOG_FILE) as hdul:
        catalog = hdul[1].data

        #convert galaxy IDs to ordinary strings and remove extra spaces.
        galaxy_ids = np.array([
            value.decode().strip()
            if isinstance(value, bytes)
            else str(value).strip()
            for value in catalog["PLATEIFU"]
        ])

        #find the catalog row for our galaxy.
        matches = np.flatnonzero(galaxy_ids == plateifu)

        #stop if the catalog does not contain exactly one matching row.
        if len(matches) != 1:
            raise ValueError(
                f"Expected one catalog match for {plateifu}; "
                f"found {len(matches)}."
            )

        #read the redshift, stellar mass, and axis ratio from the matching row.
        row = matches[0]
        z = float(catalog["NSA_Z"][row])
        mass_catalog = float(catalog["NSA_ELPETRO_MASS"][row])
        ba = float(catalog["NSA_ELPETRO_BA"][row])

    #stop if the redshift is missing or invalid for this galaxy.
    if not np.isfinite(z) or z <= 0:
        raise ValueError("The catalog redshift is invalid.")

    return z, mass_catalog, ba


def load_cube(plateifu):
    """Return flux (masked), ivar, and wave from the galaxy's data cube."""

    #open the cube and copy the data from the FLUX, IVAR, WAVE, and MASK extensions.
    with fits.open(cube_file(plateifu)) as hdul:
        flux = hdul["FLUX"].data.copy()
        ivar = hdul["IVAR"].data.copy()
        wave = hdul["WAVE"].data.copy()
        mask = hdul["MASK"].data.copy()

    #cube is arranged as (wavelength, y, x).
    #mark measurements that are flagged, missing, or have invalid errors.
    #IVAR is inverse variance: larger values mean smaller uncertainty.
    bad = (
        (mask > 0)
        | (ivar <= 0)
        | ~np.isfinite(flux)
        | ~np.isfinite(ivar)
    )

    #hide bad measurements so calculations and plots skip them.
    flux = np.ma.array(flux, mask=bad)
    return flux, ivar, wave


def measure_velocities(flux, ivar, wave, z, snr_min=5):
    """
    Return x, y, v, ve as 2-D maps (rejected spaxels are NaN).

    After removing the galaxy's redshift, shifts in the H-alpha peak
    show gas moving toward or away from us. Only strong signals are
    used, with velocity errors approximated from one wavelength bin.
    """
    nwave, ny, nx = flux.shape
    xc = nx // 2
    yc = ny // 2

    #remove the galaxy's overall redshift from the wavelengths.
    wave_rest = wave / (1 + z)

    #search within 10 angstroms on either side of H-alpha.
    line_region = np.abs(wave_rest - HALPHA) <= 10

    #select nearby background regions that avoid other emission lines.
    continuum_region = (
        ((wave_rest >= HALPHA - 45) & (wave_rest <= HALPHA - 30))
        | ((wave_rest >= HALPHA + 35) & (wave_rest <= HALPHA + 50))
    )

    #estimate the background at each spaxel using the median flux.
    continuum = np.ma.median(flux[continuum_region], axis=0)

    #select the flux and wavelengths around H-alpha.
    line_flux = flux[line_region]
    line_wave = wave_rest[line_region]

    #subtract the background from each spectrum.
    line_signal = line_flux - continuum

    #find the brightest wavelength bin at each spaxel.
    #negative infinity prevents masked measurements from being selected.
    peak_index = np.argmax(line_signal.filled(-np.inf), axis=0)

    #get the wavelength at each peak.
    peak_wave = line_wave[peak_index]

    #create row and column indices to select each spaxel's peak.
    rows, cols = np.indices((ny, nx))

    #get the background-subtracted signal at each peak.
    peak_signal = line_signal.filled(np.nan)[peak_index, rows, cols]

    #get the inverse variance at each peak.
    peak_ivar = ivar[line_region][peak_index, rows, cols]

    #convert inverse variance to the uncertainty in flux.
    peak_noise = np.full((ny, nx), np.nan)
    positive_ivar = np.isfinite(peak_ivar) & (peak_ivar > 0)
    peak_noise[positive_ivar] = 1 / np.sqrt(peak_ivar[positive_ivar])

    #divide the peak signal by its noise.
    snr = peak_signal / peak_noise

    #keep strong peaks that are inside the search window.
    #edge peaks could mean the line extends outside the window.
    #CHANGE: the S/N cut of 5 is now the argument snr_min.
    good = (
        np.isfinite(snr)
        & (snr >= snr_min)
        & (peak_signal > 0)
        & (peak_index > 0)
        & (peak_index < len(line_wave) - 1)
    )

    #convert the wavelength shifts to velocities relative to the galaxy.
    v = C_KMS * (peak_wave - HALPHA) / HALPHA

    #approximate each velocity error using one wavelength-bin width.
    bin_width = np.gradient(line_wave)[peak_index]
    ve = C_KMS * bin_width / HALPHA

    #replace rejected measurements with missing values.
    v = np.where(good, v, np.nan)
    ve = np.where(good, ve, np.nan)

    #create pixel coordinates centered on the middle of the cube.
    y, x = np.indices((ny, nx), dtype=float)
    x -= xc
    y -= yc

    return x, y, v, ve


def valid_spaxels(x, y, v, ve):
    """Keep spaxels with valid velocities and positive errors, as 1-D arrays."""

    #select measurements with valid velocities and positive errors.
    valid = (
        np.isfinite(v)
        & np.isfinite(ve)
        & (ve > 0)
    )
    return x[valid], y[valid], v[valid], ve[valid]


def plot_velocity_map(v, ve, plateifu):
    """
    Save the H-alpha velocity map to figures/.

    Blue shows gas moving toward us and red shows gas moving away,
    relative to the galaxy's median velocity.
    """

    #subtract the median velocity for display.
    v_display = v - np.nanmedian(v)

    #choose equal color limits, reducing the effect of extreme values.
    limit = max(
        float(np.nanpercentile(np.abs(v_display), 98)),
        float(np.nanmedian(ve))
    )

    fig, ax = plt.subplots(figsize=(7, 6))

    #plot the velocities and hide rejected measurements
    im = ax.imshow(
        np.ma.masked_invalid(v_display),
        origin="lower",
        cmap="RdBu_r",
        vmin=-limit,
        vmax=limit
    )

    ax.set_xlabel("x (pixels)")
    ax.set_ylabel("y (pixels)")
    ax.set_title(f"H-alpha velocity map: {plateifu}")

    #add a color scale showing velocity.
    fig.colorbar(im, ax=ax, label="Velocity relative to median (km/s)")

    #save the map.
    #CHANGE: plt.show() became plt.close(fig) so a batch run doesn't stop at each plot.
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"velocity_map_{plateifu}.png", dpi=200)
    plt.close(fig)

#CHANGE: the reconstructed-image and H-alpha-spectrum plots were left in
#notebook 1. They are checks for a single galaxy, not pipeline steps.
