"""
Run the MaNGA rotation-curve pipeline on one galaxy.

Usage (from any folder):
    python main.py             #pick the next unfinished candidate
    python main.py 8138-9101   #run a specific galaxy

Steps:
    1. pick a galaxy        (galaxy selection + results file, below)
    2. velocity map         (velocity_map.py)
    3. velocity-field fit   (base_curve.py)
    4. disk vs disk + halo  (disk_vs_halo.py)
    5. check, then save     (checks + results file, below)

Status (what works now, and what still needs to be fixed):
    working:  galaxy selection from the catalog, velocity map, velocity-field
              fit, disk vs disk + halo fit, and all figures.
    downloads: a missing cube is downloaded from the SDSS archive into
              jeff_manga/cubes (velocity_map.download_cube).
    TODO (conclusion/storage stage):
              - the checks are placeholders that pass every galaxy.
              - no conclusion is drawn yet ("needs a halo" or not).
              - results are saved to data/results.csv only if kept (asked at
                the end), and load_done does not read that file yet, so
                finished galaxies are not skipped next time.
              - figures all go into one figures/ folder, not one per galaxy.
    TODO (interface stage): command line only.
"""

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from astropy.io import fits

import velocity_map
import base_curve
import disk_vs_halo

HERE = Path(__file__).resolve().parent

#CHANGE: selection now reads the FITS catalog (../manga/drpall-v3_1_1.fits),
#the same file the analysis uses, instead of the CSV copy in module-5.
CATALOG_FILE = velocity_map.CATALOG_FILE

#one row per analyzed galaxy; also the list of galaxies not to pick again.
RESULTS_FILE = HERE / "data" / "results.csv"


# ========== galaxy selection (from galaxy_select.py) ==========

'''
Read the drpall FITS catalog (extension 1, "MANGA") and return a DataFrame
with the columns select_galaxies uses, named in lowercase.
The FITS file stores the absolute magnitudes as one column of 7 values per
galaxy, in the band order F, N, u, g, r, i, z; the N, r, and i bands are
taken from positions 1, 4, and 5.
'''
def load_catalog():
    with fits.open(CATALOG_FILE) as hdul:
        data = hdul[1].data

        #absolute magnitudes: one row of 7 bands per galaxy.
        absmag = np.array(data['NSA_ELPETRO_ABSMAG'], dtype=float)

        #astype converts the FITS (big-endian) numbers to the normal type pandas uses.
        df = pd.DataFrame({
            'mangaid': np.char.strip(data['MANGAID'].astype(str)),
            'plateifu': np.char.strip(data['PLATEIFU'].astype(str)),
            'mngtarg1': data['MNGTARG1'].astype(np.int64),
            'nsa_elpetro_absmag_N': absmag[:, 1],
            'nsa_elpetro_absmag_r': absmag[:, 4],
            'nsa_elpetro_absmag_i': absmag[:, 5],
            'nsa_elpetro_mass': data['NSA_ELPETRO_MASS'].astype(float),
            'nsa_elpetro_ba': data['NSA_ELPETRO_BA'].astype(float),
            'drp3qual': data['DRP3QUAL'].astype(np.int64),
            'ifudesignsize': data['IFUDESIGNSIZE'].astype(np.int64),
            'nsa_z': data['NSA_Z'].astype(float),
        })
    return df


'''
Select galaxies based on their color and mass.

df is the DataFrame containing the galaxy data.
color_min and color_max set the range of color values.
mass_min and mass_max set the range of log mass values.

Return a DataFrame with the selected galaxies, including
their mangaid, plateifu, mass, and N, r, and i magnitudes.
'''
def select_galaxies(df, color_min, color_max, mass_min, mass_max):

    #good sample: main-survey targets with valid N, r, i magnitudes (same cuts as Step 6)
    good = (df['mngtarg1'] > 0) & \
        (df['nsa_elpetro_absmag_N'] > -99) & \
        (df['nsa_elpetro_absmag_r'] > -99) & \
        (df['nsa_elpetro_absmag_i'] > -99) & \
        (df['nsa_elpetro_mass'] > 0)
    sample = df[good].copy()

    #N - i color and log10 of the mass (in solar masses)
    color = sample['nsa_elpetro_absmag_N'] - sample['nsa_elpetro_absmag_i']
    log_mass = np.log10(sample['nsa_elpetro_mass'])

    #keep galaxies inside the color-mass box
    in_box = (color >= color_min) & (color <= color_max) & \
        (log_mass >= mass_min) & (log_mass <= mass_max)
    selected = sample[in_box]

    #columns to return.
    #CHANGE: the b'...' stripping was for the CSV; load_catalog already gives plain IDs.
    cols = ['mangaid', 'plateifu', 'nsa_elpetro_mass',
            'nsa_elpetro_absmag_N', 'nsa_elpetro_absmag_r', 'nsa_elpetro_absmag_i',
            'nsa_elpetro_ba', 'drp3qual', 'ifudesignsize', 'nsa_z']
    result = selected[cols].copy()
    return result


'''
Blue galaxies from select_galaxies that are suitable for a rotation curve,
best candidates first. Returns a DataFrame.
'''
def rotation_candidates(df, color_min=2, color_max=3.5, mass_min=9.5, mass_max=11):
    blue = select_galaxies(df, color_min, color_max, mass_min, mass_max)

    #keep tilted disks with good data and positive redshifts.
    good = (
        (blue['nsa_elpetro_ba'] > 0.35)
        & (blue['nsa_elpetro_ba'] < 0.85)
        & (blue['drp3qual'] == 0)
        & (blue['nsa_z'] > 0)
    )
    candidates = blue[good].copy()

    #measure how close each axis ratio is to 0.5.
    candidates['ba_distance'] = (candidates['nsa_elpetro_ba'] - 0.5).abs()

    #sort by largest ifu first, then axis ratio closest to 0.5.
    candidates = candidates.sort_values(
        ['ifudesignsize', 'ba_distance'],
        ascending=[False, True]
    )

    #remove the sorting column and return the ranked candidates.
    return candidates.drop(columns='ba_distance')


# ========== results file (keeps track of finished galaxies) ==========

'''
Return the set of plateifu values already in RESULTS_FILE.
'''
def load_done():
    # TODO (storage stage): placeholder, nothing is skipped yet.
    #   1. if RESULTS_FILE does not exist, return an empty set
    #   2. otherwise read it and return the plateifu column as a set
    return set()


'''
Return the first plateifu in candidates (already ranked by
rotation_candidates) that is not in done.
'''
def next_galaxy(candidates, done):

    #go through the candidates in ranked order and return the first not done.
    #CHANGE: galaxies without a cube on disk are no longer skipped;
    #run() downloads the cube instead.
    for plateifu in candidates['plateifu']:
        if plateifu in done:
            continue
        return plateifu

    #no candidate is left.
    return None


'''
Append one dict (plateifu, status, parameters, chi2, flags, notes) to RESULTS_FILE.
Earlier rows are kept. Rows can have different columns (a skipped galaxy has
no fit values); missing values are left blank.
'''
def save_result(row):
    new = pd.DataFrame([row])
    if RESULTS_FILE.exists():
        new = pd.concat([pd.read_csv(RESULTS_FILE), new], ignore_index=True)
    RESULTS_FILE.parent.mkdir(exist_ok=True)
    new.to_csv(RESULTS_FILE, index=False)
    print(f"Saved to {RESULTS_FILE}")


'''
Ask whether to keep or discard this galaxy's results.
Keep: append the row to RESULTS_FILE. Discard: save nothing.
Returns True if the results were kept.
'''
def ask_keep_or_discard(row):
    while True:
        try:
            answer = input(f"\nKeep or discard the results for {row['plateifu']}? [k/d]: ")
        except EOFError:
            #no keyboard input available (e.g. run from another program): discard.
            answer = "d"
        answer = answer.strip().lower()
        if answer in ("k", "keep"):
            save_result(row)
            return True
        if answer in ("d", "discard"):
            print("Discarded: nothing saved.")
            # TODO: the figures for this galaxy are still in figures/; decide
            #   whether discarding should delete them too.
            return False
        print("Please type k or d.")


# ========== checks (each returns a list of flags; empty means "ok") ==========

'''
Checks before fitting: is there enough data and a clear rotation gradient?
'''
def screen_velocity_map(x, y, v, ve):
    # TODO (conclusion stage): placeholder, passes every galaxy.
    #   1. flag if too few valid spaxels
    #   2. flag if the velocity range is small compared with typical ve
    return []


'''
Checks before the disk/halo fit: enough points, enough radial range?
'''
def screen_rotation_curve(r, v_rot, v_rot_err):
    # TODO (conclusion stage): placeholder, passes every galaxy.
    #   1. flag if too few points or the curve never turns over
    return []


'''
Checks after the disk/halo fit.
'''
def check_fit(fit):
    # TODO (conclusion stage): placeholder, passes every fit.
    #   fit is the dict from disk_vs_halo.fit_models; the keys to use are noted.
    #   1. parameter stuck at a bound (halo_R_d, halo_rho0, halo_r_c vs the bounds in fit_models)
    #   2. relative error > 100% (e.g. halo_rho0_err / halo_rho0)
    #   3. reduced chi-squared far from 1 (halo_chi2_red)
    #   4. different starting guesses disagree (halo_chi2_alt close to halo_chi2)
    return []


# ========== pipeline ==========

'''
Return the next plateifu to analyze, or None if there are none left.
'''
def pick_galaxy():

    #rank the blue, tilted disks with good data, best first.
    #CHANGE: read the FITS catalog instead of the CSV.
    drpall = load_catalog()
    candidates = rotation_candidates(drpall)

    #skip galaxies that are already in the results file.
    #CHANGE: also skip galaxies already downloaded, so the pick is a new galaxy.
    done = load_done() | set(velocity_map.downloaded_galaxies())
    return next_galaxy(candidates, done)


#the reference galaxy from notebooks 1-3, always listed first in the menu.
FIRST_GALAXY = "8138-9101"


'''
Ask which galaxy to analyze: one already downloaded (FIRST_GALAXY first,
then the rest), or a new one chosen from the catalog by pick_galaxy.
Returns the plateifu, or None if no new galaxy is left.
'''
def choose_galaxy():

    #list the downloaded galaxies with the reference galaxy first.
    downloaded = velocity_map.downloaded_galaxies()
    if FIRST_GALAXY in downloaded:
        downloaded.remove(FIRST_GALAXY)
        downloaded.insert(0, FIRST_GALAXY)

    print("Downloaded galaxies:")
    for number, plateifu in enumerate(downloaded, start=1):
        print(f"  {number}. {plateifu}")
    print("  n. find a new galaxy from the catalog (downloads its cube)")

    #ask until the answer is a listed number or n.
    while True:
        answer = input("Choose: ").strip().lower()
        if answer == "n":
            return pick_galaxy()
        if answer.isdigit() and 1 <= int(answer) <= len(downloaded):
            return downloaded[int(answer) - 1]
        print(f"Please type a number from 1 to {len(downloaded)}, or n.")


'''
Run every step on one galaxy and return one row for the results file.
'''
def run(plateifu):

    #start the row that will be saved for this galaxy.
    row = {"plateifu": plateifu, "date": date.today().isoformat(),
           "status": "", "flags": "", "notes": ""}

    #read the redshift, stellar mass, and axis ratio from the catalog.
    z, mass_catalog, ba = velocity_map.catalog_values(plateifu)

    #CHANGE: download the data cube if it is not already on disk.
    velocity_map.download_cube(plateifu)

    # ---------- velocity map ----------

    #load the cube and save an image of the galaxy as a check.
    flux, ivar, wave = velocity_map.load_cube(plateifu)
    velocity_map.plot_reconstructed_image(flux, plateifu)

    #measure the H-alpha velocity in each spaxel, as 2-D maps (NaN where rejected).
    x_map, y_map, v_map, ve_map = velocity_map.measure_velocities(flux, ivar, wave, z)

    #keep only spaxels with valid velocities, as 1-D arrays.
    x, y, v, ve = velocity_map.valid_spaxels(x_map, y_map, v_map, ve_map)

    #stop if no spaxel has a strong enough H-alpha line to measure,
    #for example a galaxy with little gas or star formation.
    #CHANGE: recorded as "skipped" instead of failing in the plots below.
    if len(v) == 0:
        row.update(status="skipped", flags="no usable H-alpha spaxels")
        return row

    #stop early if the map is not good enough to fit.
    flags = screen_velocity_map(x, y, v, ve)
    if flags:
        row.update(status="skipped", flags=";".join(flags))
        return row

    #save the velocity map, and check that the lines in the strongest
    #H-alpha spaxel sit where its measured velocity predicts.
    #CHANGE: plotted after the checks, so there is always a spaxel to plot.
    velocity_map.plot_velocity_map(v_map, ve_map, plateifu)
    velocity_map.plot_halpha_spectrum(flux, wave, z, v_map, plateifu)

    # ---------- velocity-field fit ----------

    #fit the disk geometry and extract speeds near the major axis.
    vf, best_par = base_curve.fit_velocity_field(x, y, v, ve, ba)
    r, v_rot, v_rot_err = base_curve.extract_rotation_curve(vf, best_par)
    base_curve.plot_rotation_curve(vf, best_par, r, v_rot, v_rot_err, plateifu)

    #save the geometry so it can be compared with the catalog later.
    row.update(dict(zip(vf.par_name, best_par)))

    #stop early if the rotation curve is not good enough to fit.
    flags = screen_rotation_curve(r, v_rot, v_rot_err)
    if flags:
        row.update(status="skipped", flags=";".join(flags))
        return row

    # ---------- disk vs disk + halo ----------

    #convert radii to kpc and the catalog mass to solar masses.
    r_kpc, stellar_mass = disk_vs_halo.to_physical_units(r, z, mass_catalog)

    #fit both models and plot them.
    fit = disk_vs_halo.fit_models(r_kpc, v_rot, v_rot_err, stellar_mass)
    disk_vs_halo.plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu)

    # ---------- check the fit ----------

    #flag fits that need review by hand.
    #fit_models returns a dict of numbers for the results row.
    # TODO (conclusion stage): decide "needs a halo" or not from delta_bic and
    #   the halo speed, and add that conclusion to the row.
    flags = check_fit(fit)
    row.update(fit)
    row.update(status="needs review" if flags else "ok", flags=";".join(flags))
    return row


if __name__ == "__main__":

    #use the galaxy given on the command line, or ask which one to run.
    #CHANGE: asks to choose a downloaded galaxy or find a new one.
    if len(sys.argv) > 1:
        plateifu = sys.argv[1]
    else:
        plateifu = choose_galaxy()

    #stop if every candidate is done.
    if plateifu is None:
        print("No galaxies left to analyze.")
        sys.exit()

    print(f"Analyzing {plateifu}")

    #run the pipeline; record failures instead of crashing silently.
    #save errors with status "error" so the galaxy is not picked again.
    #removing its row from results.csv allows it to be run again.
    try:
        row = run(plateifu)
    except Exception as err:
        row = {"plateifu": plateifu, "date": date.today().isoformat(),
               "status": "error", "flags": "", "notes": repr(err)}

    #show the results, then ask whether to keep them.
    #CHANGE: the row is saved only if the user chooses to keep it.
    for key, value in row.items():
        print(f"  {key}: {value}")
    ask_keep_or_discard(row)
