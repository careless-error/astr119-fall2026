"""
Load a MaNGA data cube, find H-alpha, and measure the gas velocity in each spaxel.

A spaxel ("spatial pixel") is one 0.5" x 0.5" position on the sky in the data
cube. Each spaxel has its own full spectrum, so each gives one velocity.

H-alpha can appear in a spectrum in two ways:
  - emission (a spike): glowing gas lit up by young, hot stars. This is
    common in the disk, and it is what the velocities are measured from.
  - absorption (a dip): light absorbed in the atmospheres of older stars.
    This is common in the bulge at the centre, where there may be no
    H-alpha emission spike at all.
Spaxels whose H-alpha spike is too weak (S/N below 5) are rejected, so most
kept spaxels are in the star-forming disk rather than the centre.
"""

from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from astropy.io import fits
from astropy.constants import c

#CHANGE: one clean look for every figure the program makes
#(base_curve and disk_vs_halo import this module, so they get it too).
plt.rcParams.update({
    "font.size": 12,
    "axes.titlesize": 14,
    "axes.titleweight": "bold",
    "axes.labelsize": 12,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "legend.frameon": False,
    "savefig.bbox": "tight",
})

#size of one spaxel on the sky, in arcseconds.
SPAXEL_ARCSEC = 0.5

#find folders from this file's location so the script runs from any directory.
#CHANGE: paths no longer depend on the folder the script is run from.
#CHANGE: everything the program needs is inside its own folder, so the
#folder can be moved or copied anywhere and still runs.
HERE = Path(__file__).resolve().parent
CATALOG_FILE = HERE / "catalog" / "drpall-v3_1_1.fits"
#CHANGE: each galaxy has its own folder, galaxies/<plateifu>/, for its
#figures and (if kept) its result row. replaces the shared figures/ folder.
GALAXY_DIR = HERE / "galaxies"

#CHANGE: data cubes are downloaded to, and read from, the cubes/ folder here.
CUBE_DIR = HERE / "cubes"

#use H-alpha's vacuum wavelength, in angstroms.
#H-alpha is light from hydrogen when its electron drops from level 3 to level 2.
#it is strongest where young, hot stars ionize the gas around them.
HALPHA = 6564.632

#[N II] is ionized nitrogen (N+, nitrogen missing one electron).
#the square brackets mean a "forbidden" line: a slow transition that only
#shows up in very thin gas, like the gas between stars.
#[N II] comes from the same gas as H-alpha, so it has the same velocity
#and its two lines always sit about 15 and 21 Å on either side of H-alpha.
#the 6585 line is always about 3 times stronger than the 6550 line.
#in galaxy centres [N II] 6585 can be brighter than H-alpha, so it must
#stay outside the H-alpha search window (vacuum wavelengths, angstroms).
NII_BLUE = 6549.86
NII_RED = 6585.27

#get the speed of light in kilometers per second.
C_KMS = c.to("km/s").value


#address of the MaNGA cubes on the SDSS Science Archive Server (data release 17).
#Marvin (https://magrathea.sdss.org/marvin/) shows the same DR17 cubes.
#the version v3_1_1 matches the drpall-v3_1_1 catalog.
SAS_CUBE_URL = ("https://data.sdss.org/sas/dr17/manga/spectro/redux/v3_1_1/"
                "{plate}/stack/manga-{plateifu}-LOGCUBE.fits.gz")



'''
Return the edges of a cube image in arcseconds from the cube centre, as
[left, right, bottom, top] for imshow(extent=...). shape is (ny, nx).
'''
def sky_extent(shape):
    ny, nx = shape
    half_x, half_y = nx / 2 * SPAXEL_ARCSEC, ny / 2 * SPAXEL_ARCSEC
    return [-half_x, half_x, -half_y, half_y]


'''
Write a figure's title in bold with a smaller grey line under it (the galaxy
ID and a short note), so every figure says what it shows and for which galaxy.
'''
def add_titles(ax, title, subtitle):
    ax.set_title(title, loc="left", pad=22)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=10, color="0.4",
            va="bottom")


'''
Return this galaxy's folder, galaxies/<plateifu>/. The folder is created the
first time it is needed; after that the same folder is reused.
'''
def galaxy_dir(plateifu):
    folder = GALAXY_DIR / plateifu
    folder.mkdir(parents=True, exist_ok=True)
    return folder


'''
Return the path of one of a galaxy's figures, e.g.
figure_path("velocity_map", "8138-9101") -> galaxies/8138-9101/velocity_map_8138-9101.png
'''
def figure_path(name, plateifu):
    return galaxy_dir(plateifu) / f"{name}_{plateifu}.png"

'''
Return the path to the galaxy's LOGCUBE file in CUBE_DIR (cubes/ in this folder).
astropy reads the uncompressed .fits and the compressed .fits.gz the same way.
If neither exists, returns the .fits.gz path that download_cube would create
(the SDSS archive only provides .fits.gz). The cube files are large and are
not committed (see .gitignore).
'''
def cube_file(plateifu):
    #CHANGE: any cube in CUBE_DIR is used, .fits or .fits.gz.
    plain = CUBE_DIR / f"manga-{plateifu}-LOGCUBE.fits"
    if plain.exists():
        return plain
    return CUBE_DIR / f"manga-{plateifu}-LOGCUBE.fits.gz"


'''
Return the plateifu of every cube already in CUBE_DIR, as a sorted list.
'''
def downloaded_galaxies():
    names = {path.name.split("-LOGCUBE")[0].removeprefix("manga-")
             for path in CUBE_DIR.glob("manga-*-LOGCUBE.fits*")
             if not path.name.endswith(".part")}   #skip unfinished downloads
    return sorted(names)


'''
Download the galaxy's LOGCUBE (about 100-200 MB) from the SDSS archive into
CUBE_DIR (cubes/ in this folder), unless it is already there. Returns the path to the cube.
The file is written under a temporary ".part" name and renamed only when the
download is complete, so an interrupted download is never used as a cube.
astropy reads the compressed .fits.gz file directly.
'''
def download_cube(plateifu):
    import requests

    path = cube_file(plateifu)
    if path.exists():
        return path

    #the plate number is the part of plateifu before the dash.
    plate = plateifu.split("-")[0]
    url = SAS_CUBE_URL.format(plate=plate, plateifu=plateifu)
    part = path.with_name(path.name + ".part")

    #create the cubes folder the first time a cube is downloaded.
    CUBE_DIR.mkdir(exist_ok=True)

    print(f"Downloading {url}")
    with requests.get(url, stream=True, timeout=60) as response:
        #stop with an error if the file is missing (404) or the server fails.
        response.raise_for_status()
        total = int(response.headers.get("content-length", 0))
        done = 0
        next_report = 0.1

        #write the file in 1 MB pieces, printing progress every 10%.
        with open(part, "wb") as out:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                out.write(chunk)
                done += len(chunk)
                if total and done / total >= next_report:
                    print(f"  {100 * done / total:.0f}% of {total / 1e6:.0f} MB")
                    next_report += 0.1

    #check that the whole file arrived before using it.
    if total and done != total:
        raise IOError(f"Download incomplete: {done} of {total} bytes.")
    part.rename(path)

    # TODO (storage stage): each cube uses 100-200 MB of disk space. decide
    #   whether to delete it after the galaxy's results and figures are saved.
    return path


'''
Return the galaxy's redshift, catalog stellar mass, and axis ratio b/a.
'''
def catalog_values(plateifu):

    #CHANGE: one catalog lookup for every value the pipeline needs.
    #CHANGE: also reads the axis ratio b/a, used for the inclination guess.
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


'''
Return flux (masked), ivar, and wave from the galaxy's data cube.
'''
def load_cube(plateifu):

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


'''
Return x, y, v, ve as 2-D maps (rejected spaxels are NaN).

After removing the galaxy's redshift, shifts in the H-alpha peak
show gas moving toward or away from us. Only strong signals are
used. Each velocity comes from the flux-weighted centre (centroid)
of the H-alpha line, and its error comes from the cube's noise (ivar).
'''
def measure_velocities(flux, ivar, wave, z, snr_min=5):
    nwave, ny, nx = flux.shape
    xc = nx // 2
    yc = ny // 2

    #remove the galaxy's overall redshift from the wavelengths.
    wave_rest = wave / (1 + z)

    #search within 10 angstroms on either side of H-alpha.
    #the [N II] lines are 15 and 21 Å away, so they fall outside this window.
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
        #CHANGE: the peak must be at least 2 bins from the window edges,
        #so the 5 bins used for the centroid all lie inside the window.
        & (peak_index >= 2)
        & (peak_index <= len(line_wave) - 3)
    )

    #CHANGE: measure the line centre with a flux-weighted centroid instead
    #of using the brightest bin. the brightest bin only allows velocities in
    #steps of one bin (about 69 km/s), so the velocities came out in a few
    #fixed values. the centroid can fall between bins.
    #use the peak bin and 2 bins on each side (about 3 angstroms each way).
    offsets = np.arange(-2, 3)
    window_index = np.clip(peak_index[None, :, :] + offsets[:, None, None],
                           0, len(line_wave) - 1)

    #signal, wavelength, and inverse variance in the 5 bins of each spaxel.
    window_signal = line_signal.filled(np.nan)[window_index, rows, cols]
    window_wave = line_wave[window_index]
    window_ivar = ivar[line_region][window_index, rows, cols]

    #total line signal in the window (the centroid's weight sum).
    total_signal = np.sum(window_signal, axis=0)
    good &= np.isfinite(total_signal) & (total_signal > 0)

    #centroid wavelength: lambda_c = sum(lambda_i * s_i) / sum(s_i).
    with np.errstate(invalid="ignore", divide="ignore"):
        centroid_wave = np.sum(window_wave * window_signal, axis=0) / total_signal

        #error propagation: each bin's flux error moves the centroid by
        #(lambda_i - lambda_c) / sum(s), so
        #sigma_c^2 = sum( ((lambda_i - lambda_c) / sum(s))^2 / ivar_i ).
        centroid_var = np.sum(
            ((window_wave - centroid_wave) / total_signal) ** 2 / window_ivar,
            axis=0,
        )

    #convert the wavelength shifts to velocities relative to the galaxy (km/s).
    #v = c (lambda - lambda_0) / lambda_0
    v = C_KMS * (centroid_wave - HALPHA) / HALPHA

    #convert the centroid error to a velocity error (km/s).
    #this includes only the flux noise in the line, not the noise in the
    #background estimate, so it is a slight underestimate.
    ve = C_KMS * np.sqrt(centroid_var) / HALPHA

    #replace rejected measurements with missing values.
    v = np.where(good, v, np.nan)
    ve = np.where(good, ve, np.nan)

    #create pixel coordinates centered on the middle of the cube.
    y, x = np.indices((ny, nx), dtype=float)
    x -= xc
    y -= yc

    return x, y, v, ve


'''
Keep spaxels with valid velocities and positive errors, as 1-D arrays.
'''
def valid_spaxels(x, y, v, ve):

    #select measurements with valid velocities and positive errors.
    valid = (
        np.isfinite(v)
        & np.isfinite(ve)
        & (ve > 0)
    )
    return x[valid], y[valid], v[valid], ve[valid]


'''
Save the H-alpha velocity map in the galaxy's folder.

Blue shows gas moving toward us and red shows gas moving away,
relative to the galaxy's median velocity.
'''
def plot_velocity_map(v, ve, plateifu):

    #subtract the median velocity, so the galaxy as a whole is at 0 and only
    #the rotation is left: one side moves away (red), the other toward us (blue).
    v_display = v - np.nanmedian(v)

    #equal colour limits on both sides, ignoring the most extreme 2%.
    limit = max(
        float(np.nanpercentile(np.abs(v_display), 98)),
        float(np.nanmedian(ve))
    )

    fig, ax = plt.subplots(figsize=(7, 6))
    ax.set_facecolor("0.93")   #light grey where no velocity was measured

    im = ax.imshow(
        np.ma.masked_invalid(v_display),
        origin="lower",
        cmap="RdBu_r",
        vmin=-limit,
        vmax=limit,
        extent=sky_extent(v.shape),
    )
    ax.set_xlabel("Distance from centre (arcsec)")
    ax.set_ylabel("Distance from centre (arcsec)")
    add_titles(ax, "How the gas is moving",
               f"{plateifu}  ·  grey: H-alpha too weak to measure")

    colorbar = fig.colorbar(im, ax=ax)
    colorbar.set_label("Velocity along our line of sight (km/s)\n"
                       "blue = toward us          red = away from us")

    fig.savefig(figure_path("velocity_map", plateifu), dpi=200)
    plt.close(fig)


'''
Save an image of the galaxy, made by averaging the cube over wavelength.
flux is the masked cube, arranged as (wavelength, y, x).
'''
def plot_reconstructed_image(flux, plateifu):

    #average over wavelength to make a two-dimensional image.
    image = np.ma.mean(flux, axis=0)

    #use valid values to choose a useful brightness range.
    values = image.compressed()
    vmin, vmax = np.percentile(values, [5, 99])

    fig, ax = plt.subplots(figsize=(7, 6))
    ax.set_facecolor("black")   #outside the fibre bundle there is no data
    im = ax.imshow(image, origin="lower", cmap="inferno", vmin=vmin, vmax=vmax,
                   extent=sky_extent(image.shape))
    ax.set_xlabel("Distance from centre (arcsec)")
    ax.set_ylabel("Distance from centre (arcsec)")
    add_titles(ax, "What the galaxy looks like",
               f"{plateifu}  ·  MaNGA light averaged over 3600-10300 Å")
    fig.colorbar(im, ax=ax, label=r"Brightness ($10^{-17}$ erg s$^{-1}$ cm$^{-2}$ Å$^{-1}$)")

    fig.savefig(figure_path("reconstructed_image", plateifu), dpi=200)
    plt.close(fig)


'''
Save the spectrum of the spaxel with the strongest H-alpha emission, with a
zoom on H-alpha and [N II]. This checks the velocity measurement:
H-alpha and both [N II] lines should sit on the dashed lines.
  - the central spaxel is not used, because the centre can show H-alpha in
    absorption, with no emission spike to compare against.
  - the expected lines are shifted by the spaxel's own measured velocity,
    not just the galaxy's redshift z. Rotation moves each part of the disk
    toward or away from us, which shifts its lines by a few angstroms
    (about 2 Å for every 100 km/s).
  - the check needs the velocity map, so it runs after the velocities
    are measured.

flux is the masked cube; wave is the observed wavelength in angstroms.
z is the galaxy's redshift. v is the 2-D velocity map from
measure_velocities (km/s, NaN where rejected).
'''
def plot_halpha_spectrum(flux, wave, z, v, plateifu):

    #CHANGE: use the strongest H-alpha spaxel instead of the central spaxel.
    #galaxy centres often show H-alpha in absorption from old stars,
    #so the central spaxel may have no H-alpha emission line at all.
    wave_rest = wave / (1 + z)
    line_region = np.abs(wave_rest - HALPHA) <= 10
    continuum_region = (
        ((wave_rest >= HALPHA - 45) & (wave_rest <= HALPHA - 30))
        | ((wave_rest >= HALPHA + 35) & (wave_rest <= HALPHA + 50))
    )

    #height of the H-alpha peak above the background, in every spaxel.
    continuum = np.ma.median(flux[continuum_region], axis=0)
    line_height = (np.ma.max(flux[line_region], axis=0) - continuum).filled(np.nan)

    #only consider spaxels that passed the velocity measurement.
    passed = line_height.copy()
    passed[~np.isfinite(v)] = np.nan

    #CHANGE: if no spaxel passed, still plot the spaxel with the highest
    #H-alpha peak (or the centre if there is none), with the expected line
    #at the galaxy's redshift only, so the spectrum can always be checked.
    if np.any(np.isfinite(passed)):
        row, col = np.unravel_index(np.nanargmax(passed), passed.shape)
        v_spaxel = v[row, col]
        subtitle = (f"{plateifu}  ·  spaxel with the brightest H-alpha, gas moving "
                    f"{v_spaxel:+.0f} km/s relative to the galaxy")
    else:
        if np.any(np.isfinite(line_height)):
            row, col = np.unravel_index(np.nanargmax(line_height), line_height.shape)
        else:
            row, col = line_height.shape[0] // 2, line_height.shape[1] // 2
        v_spaxel = 0.0
        subtitle = (f"{plateifu}  ·  no spaxel has strong enough H-alpha; "
                    "lines drawn at the galaxy's own speed")
    spectrum = flux[:, row, col]

    #CHANGE: shift the expected lines by this spaxel's velocity,
    #since rotation moves the lines away from the galaxy's redshift.
    shift = (1 + z) * (1 + v_spaxel / C_KMS)

    #predict where H-alpha appears in this spaxel's observed spectrum.
    halpha_observed = HALPHA * shift

    #top: the whole spectrum; bottom: a zoom on H-alpha and the two [N II] lines.
    fig, axes = plt.subplots(2, 1, figsize=(10, 7.5),
                             gridspec_kw={"height_ratios": [1, 1.3]})
    flux_label = r"Flux ($10^{-17}$ erg s$^{-1}$ cm$^{-2}$ Å$^{-1}$)"

    axes[0].plot(wave, spectrum, color="0.25", lw=0.7)
    axes[0].axvspan(halpha_observed - 50, halpha_observed + 50, color="tab:red",
                    alpha=0.12, label="zoomed below")
    axes[0].set_xlabel("Observed wavelength (Å)")
    axes[0].set_ylabel(flux_label)
    axes[0].legend(loc="upper right")
    add_titles(axes[0], "The light from one spaxel in the galaxy", subtitle)

    #zoom on H-alpha: the dashed lines are where the three lines should be
    #for the measured velocity (they share the gas's velocity, so all three
    #shift together).
    zoom = np.abs(wave - halpha_observed) < 50
    axes[1].step(wave[zoom], spectrum[zoom], where="mid", color="0.25")
    zoom_flux = spectrum[zoom].compressed()
    pad = 0.08 * (zoom_flux.max() - zoom_flux.min())
    top = zoom_flux.max() + 3 * pad
    for name, rest, color in (("[N II]", NII_BLUE, "0.5"), ("H-alpha", HALPHA, "tab:red"),
                              ("[N II]", NII_RED, "0.5")):
        axes[1].axvline(rest * shift, color=color, ls="--", lw=1.2)
        axes[1].text(rest * shift, top, name, color=color, ha="center", va="top",
                     fontsize=11, fontweight="bold",
                     bbox=dict(facecolor="white", edgecolor="none", pad=1))
    axes[1].set_xlim(halpha_observed - 50, halpha_observed + 50)
    axes[1].set_ylim(zoom_flux.min() - pad, top + pad)
    axes[1].set_xlabel("Observed wavelength (Å)")
    axes[1].set_ylabel(flux_label)
    axes[1].set_title("Zoom on H-alpha and the two nitrogen [N II] lines", loc="left")

    fig.tight_layout()
    fig.savefig(figure_path("halpha_spectrum", plateifu), dpi=200)
    plt.close(fig)
