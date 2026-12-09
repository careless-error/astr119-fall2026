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
              - the checks flag bad fits; their limits are judgment calls
                (see the constants above screen_velocity_map).
              - no conclusion is drawn yet ("needs a halo" or not).
              - results are saved to data/results.csv only if kept (asked at
                the end); "find a new galaxy" skips galaxies already in it.
              - figures all go into one figures/ folder, not one per galaxy.
    TODO (interface stage): command line only.
"""

import sys
import textwrap
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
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
    #no results file yet: nothing is finished.
    if not RESULTS_FILE.exists():
        return set()
    #every galaxy with a kept row is finished, whatever its status.
    #dtype=str keeps IDs such as "8138-9101" as text.
    return set(pd.read_csv(RESULTS_FILE, dtype={"plateifu": str})["plateifu"])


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
    #CHANGE: leave out the findings text (kept only for the browser page).
    row = {key: value for key, value in row.items() if not isinstance(value, dict)}
    new = pd.DataFrame([row])
    if RESULTS_FILE.exists():
        new = pd.concat([pd.read_csv(RESULTS_FILE), new], ignore_index=True)
    RESULTS_FILE.parent.mkdir(exist_ok=True)
    new.to_csv(RESULTS_FILE, index=False)
    #CHANGE: also save this galaxy's row in its own folder, next to its figures.
    galaxy_file = velocity_map.galaxy_dir(row["plateifu"]) / "result.csv"
    pd.DataFrame([row]).to_csv(galaxy_file, index=False)
    print(f"Saved to {RESULTS_FILE.relative_to(HERE)} and {galaxy_file.relative_to(HERE)}")


'''
Ask whether to keep or discard this galaxy's results.
Keep: append the row to RESULTS_FILE (and the galaxy's folder).
Discard: save nothing and delete this run's figures (the cube is kept).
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
            #CHANGE: discarding also deletes the figures from this run.
            delete_figures(row["plateifu"])
            print("Discarded: nothing saved, figures deleted.")
            return False
        print("Please type k or d.")


# ========== checks (each returns a list of flags; empty means "ok") ==========

#limits used by the checks. they are judgment calls; the reason for each is
#given here and in the check that uses it.
MIN_SPAXELS = 100          #fewest valid spaxels worth fitting
MIN_ROTATION_TO_NOISE = 5  #rotation amplitude must be 5x the spaxel noise
MIN_CURVE_POINTS = 30      #fewest rotation-curve points worth fitting
MIN_CURVE_RADIUS = 10      #pixels (5 arcsec): the curve must reach at least this far
MAX_RELATIVE_ERROR = 1.0   #a parameter whose error is larger than its value is undetermined
CHI2_RED_LOW, CHI2_RED_HIGH = 0.2, 3.0   #acceptable reduced chi-squared range


'''
Return True if value sits on (within 0.1% of) the lower or upper limit.
Infinite limits are ignored.
'''
def at_limit(value, low, high):
    for limit in (low, high):
        if np.isfinite(limit) and abs(value - limit) <= 1e-3 * max(abs(limit), 1e-12):
            return True
    return False


#plain names for fitted numbers, used in the warning messages instead of
#variable names (velocity-field names from mangaRotCurves, then fit_models keys).
PLAIN_NAMES = {
    "x0": "the centre's left-right position",
    "y0": "the centre's up-down position",
    "inclination": "the tilt",
    "Asymptotic rotation": "the top orbital speed",
    "Rotation scale": "the distance over which the speed rises",
    "disk_R_d": "how spread out the stars are (stars-alone model)",
    "halo_R_d": "how spread out the stars are (halo model)",
    "halo_rho0": "the halo's central density",
    "halo_r_c": "the halo's core size",
}


'''
Checks before fitting: is there enough data and a clear rotation gradient?
Returns a list of flags (empty means "ok"); any flag skips the galaxy.
'''
def screen_velocity_map(x, y, v, ve):
    flags = []

    #1. enough valid spaxels to fit 7 parameters reliably.
    if len(v) < MIN_SPAXELS:
        flags.append(f"a speed could be measured at only {len(v)} spots, and at "
                     f"least {MIN_SPAXELS} are needed for a reliable fit")

    #2. is the galaxy rotating fast enough to measure? the rotation seen is
    #estimated as half the difference between the fastest gas moving away and
    #the fastest gas moving toward us (the 95th and 5th percentile velocities,
    #so the most extreme 5% on each side is ignored). each measured speed is
    #uncertain by about `noise` km/s: the typical measurement error combined
    #with the 10 km/s allowance for random gas motions used in the fit. if the
    #rotation is less than MIN_ROTATION_TO_NOISE times that, the red/blue
    #pattern in the map is mostly scatter, and the disk fit cannot find the
    #centre and tilt from it.
    amplitude = (np.percentile(v, 95) - np.percentile(v, 5)) / 2
    noise = np.sqrt(np.median(ve)**2 + base_curve.ERROR_FLOOR_KMS**2)
    if amplitude < MIN_ROTATION_TO_NOISE * noise:
        flags.append(f"the rotation is too weak to measure: the gas speeds vary by "
                     f"only about {amplitude:.0f} km/s across the galaxy, less than "
                     f"{MIN_ROTATION_TO_NOISE} times the measurement noise of "
                     f"{noise:.0f} km/s")
    return flags


'''
Checks after the velocity-field fit: did any geometry parameter end on its limit?
The position angle (wraps around at 0/360) and bulk velocity (no limit) are not checked.
Returns a list of flags (empty means "ok"); flags mark the galaxy for review.
'''
def check_velocity_field(best_par, names):
    flags = []
    for i, (name, value) in enumerate(zip(names, best_par)):
        if name == "PA":
            continue
        if at_limit(value, base_curve.LOWER_BOUNDS[i], base_curve.UPPER_BOUNDS[i]):
            plain = PLAIN_NAMES.get(name, name)
            flags.append(f"in the spinning-disk fit, {plain} ended at the edge of its "
                         f"allowed range ({value:.2f}), so the fit may not have found "
                         "a real answer")
    return flags


'''
Checks before the disk/halo fit: enough points, enough radial range?
Returns a list of flags (empty means "ok"); any flag skips the galaxy.
A curve that is still rising at its last point is not skipped: it can
still be fitted, but the halo core radius is then undetermined, which
check_fit flags through its large error.
'''
def screen_rotation_curve(r, v_rot, v_rot_err):
    flags = []
    if len(r) < MIN_CURVE_POINTS:
        flags.append(f"there are only {len(r)} orbital-speed measurements, and at "
                     f"least {MIN_CURVE_POINTS} are needed")
    if len(r) > 0 and r.max() < MIN_CURVE_RADIUS:
        flags.append(f"the rotation curve only reaches {r.max():.1f} spaxels from the "
                     f"centre, and at least {MIN_CURVE_RADIUS} are needed to see how "
                     "the speed behaves far out")
    return flags


'''
Short answer to "does this galaxy need dark matter?", from the data: does
stars plus a dark-matter halo fit the rotation curve better than stars alone?
Uses the BIC difference (BIC of disk only minus BIC of disk + halo; positive
favours the halo). BIC is chi-squared plus a penalty for each extra parameter,
so the halo only wins if it improves the fit by more than its two extra
parameters (rho0, r_c) would by chance. Strength levels are the standard ones:
above 10 very strong, 6-10 strong, 2-6 positive, -2 to 2 no preference.
fit is the dict from disk_vs_halo.fit_models. Returns a string.
'''
def conclusion(fit):
    dbic = fit["delta_bic"]
    if dbic > 10:
        return ("Yes. The stars alone cannot explain how fast this galaxy's gas "
                "orbits; adding a dark-matter halo fits far better.")
    if dbic > 6:
        return "Probably. Adding a dark-matter halo fits clearly better than the stars alone."
    if dbic > 2:
        return "Possibly. Adding a dark-matter halo fits a little better than the stars alone."
    if dbic >= -2:
        return "Cannot tell. The stars alone and stars plus a halo fit about equally well."
    return "No. The stars alone explain the rotation; a dark-matter halo is not needed."


'''
Explain how the answer from conclusion() was decided, with this galaxy's BIC
difference. Returns text in the paragraph layout used by explain/to_markdown.
'''
def how_decided(fit):
    dbic = fit["delta_bic"]
    if dbic >= 0:
        result = (f"For this galaxy, the stars-alone model's BIC is larger by "
                  f"{dbic:.0f}, which favours the halo model.")
    else:
        result = (f"For this galaxy, the halo model's BIC is larger by "
                  f"{-dbic:.0f}, which favours the stars-alone model.")
    return f"""
        How the answer is decided: the program compares the two fits with the BIC
        (Bayesian information criterion). The BIC adds up how badly a model misses
        the data, plus a penalty for each adjustable number the model uses. The
        halo model has two more adjustable numbers than the stars-alone model, the
        halo's central density and its core size. The penalty is there because a
        model with more adjustable numbers can always match the data a little
        better, even when the extra numbers do not describe anything real.

        {result} A difference above 10 counts as decisive, 6 to 10 as strong, 2 to
        6 as weak, and below 2 as no real preference.
        """


'''
Checks after the disk/halo fit. fit is the dict from disk_vs_halo.fit_models.
Returns a list of flags (empty means "ok"); flags mark the galaxy for review.
'''
def check_fit(fit):
    flags = []

    #the fitted parameters and their limits from disk_vs_halo.
    params = [("disk_R_d", disk_vs_halo.DISK_BOUNDS, 0),
              ("halo_R_d", disk_vs_halo.HALO_BOUNDS, 0),
              ("halo_rho0", disk_vs_halo.HALO_BOUNDS, 1),
              ("halo_r_c", disk_vs_halo.HALO_BOUNDS, 2)]

    #CHANGE: when r_c lies outside the data, it is reported as a limit
    #(fit_models sets halo_r_c_limit), so it is not checked here. if the halo
    #is flat everywhere ("upper"), only rho0 * r_c^2 is measured, so rho0 is
    #not checked either; the halo speed (check 5) is checked instead.
    limit = fit["halo_r_c_limit"]
    skip = {"lower": {"halo_r_c"}, "upper": {"halo_r_c", "halo_rho0"}}.get(limit, set())

    for key, (low, high), i in params:
        if key in skip:
            continue
        value, err = fit[key], fit[key + "_err"]

        #1. parameter stuck at a fit limit.
        if at_limit(value, low[i], high[i]):
            flags.append(f"{PLAIN_NAMES[key]} ended at the edge of its allowed range "
                         f"({value:.3g}), so the fit may not have found a real answer")

        #2. error larger than the value: the data do not determine it.
        if err > MAX_RELATIVE_ERROR * abs(value):
            flags.append(f"{PLAIN_NAMES[key]} is not pinned down by the data: its "
                         f"uncertainty ({err:.2g}) is larger than its value ({value:.3g})")

    #3. reduced chi-squared far from 1: the model does not describe the data
    #(too high), or the errors are much larger than the scatter (too low).
    chi2_red = fit["halo_chi2_red"]
    if not CHI2_RED_LOW <= chi2_red <= CHI2_RED_HIGH:
        flags.append(f"the halo model's reduced chi-squared is {chi2_red:.2f}, outside "
                     f"the range {CHI2_RED_LOW} to {CHI2_RED_HIGH} expected when a model "
                     "matches the data")

    #4. a different disk + halo solution fits about as well, so the best-fit
    #parameters are not unique. fit_models decides which solutions count
    #(rule: disk_vs_halo.SIMILAR_SOLUTIONS); they are drawn dashed on the plot.
    n = fit["n_similar_solutions"]
    if n > 0:
        flags.append(f"{n} quite different set(s) of halo numbers fit the data about "
                     "as well (drawn on the plot), so the halo's density and core size "
                     "are not uniquely determined")

    #5. the halo speed at the last radius must be measured, whatever r_c is:
    #it is what shows whether a halo is needed.
    if fit["v_halo_outer_err"] > MAX_RELATIVE_ERROR * fit["v_halo_outer"]:
        flags.append(f"the halo's speed at the last measured point is not pinned down "
                     f"by the data: {fit['v_halo_outer']:.0f} ± "
                     f"{fit['v_halo_outer_err']:.0f} km/s")
    return flags


# ========== pipeline ==========

'''
Return the next plateifu to analyze, or None if there are none left.
'''
def pick_galaxy():

    #rank the blue, tilted disks with good data, best first.
    #CHANGE: read the FITS catalog instead of the CSV.
    drpall = load_catalog()
    candidates = rotation_candidates(drpall)
    print(f"{len(drpall)} galaxies in the catalog; {len(candidates)} are blue, "
          "tilted disks with good data (ranked by IFU size, then b/a near 0.5).")

    #skip galaxies that are already in the results file.
    #CHANGE: also skip galaxies already downloaded, so the pick is a new galaxy.
    done = load_done() | set(velocity_map.downloaded_galaxies())
    plateifu = next_galaxy(candidates, done)
    print(f"Best new candidate: {plateifu}")
    return plateifu


#the reference galaxy from notebooks 1-3, always listed first in the menu.
FIRST_GALAXY = "8138-9101"


'''
Ask which galaxy to analyze: one already downloaded (FIRST_GALAXY first,
then the rest), or a new one chosen from the catalog by pick_galaxy.
Returns the plateifu, or None if no new galaxy is left.
'''
def choose_galaxy():

    #show the menu again after a deletion, so the list is up to date.
    while True:

        #list the downloaded galaxies with the reference galaxy first.
        downloaded = velocity_map.downloaded_galaxies()
        if FIRST_GALAXY in downloaded:
            downloaded.remove(FIRST_GALAXY)
            downloaded.insert(0, FIRST_GALAXY)

        print("\nDownloaded galaxies:")
        for number, plateifu in enumerate(downloaded, start=1):
            print(f"  {number}. {plateifu}")
        print("  n. find a new galaxy from the catalog (downloads its cube)")
        print(f"  d. delete all downloaded galaxies except {FIRST_GALAXY}")

        #ask until the answer is a listed number, n, or d.
        while True:
            answer = input("Choose: ").strip().lower()
            if answer == "n":
                return pick_galaxy()
            if answer == "d":
                delete_other_galaxies()
                break   #back to the top: show the updated menu
            if answer.isdigit() and 1 <= int(answer) <= len(downloaded):
                return downloaded[int(answer) - 1]
            print(f"Please type a number from 1 to {len(downloaded)}, n, or d.")


'''
Return the files that belong to every downloaded galaxy except FIRST_GALAXY:
cubes in cubes/ (including unfinished .part downloads) and figures in figures/.
'''
def other_galaxy_files():
    files = []
    for path in sorted(velocity_map.CUBE_DIR.glob("manga-*-LOGCUBE.fits*")):
        if not path.name.startswith(f"manga-{FIRST_GALAXY}-"):
            files.append(path)
    #CHANGE: figures are in each galaxy's folder. kept result.csv files are
    #not deleted (they are the saved results).
    for path in sorted(velocity_map.GALAXY_DIR.glob("*/*.png")):
        if path.parent.name != FIRST_GALAXY:
            files.append(path)
    return files


'''
Remove galaxy folders that are empty (e.g. after their figures were deleted).
'''
def remove_empty_galaxy_folders():
    for folder in velocity_map.GALAXY_DIR.glob("*"):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


'''
Delete one galaxy's figures (the .png files in galaxies/<plateifu>/), and its
folder if nothing else is left in it. A kept result.csv is not deleted.
'''
def delete_figures(plateifu):
    for path in (velocity_map.GALAXY_DIR / plateifu).glob("*.png"):
        path.unlink()
    remove_empty_galaxy_folders()


'''
Delete every downloaded galaxy except FIRST_GALAXY (the files listed by
other_galaxy_files). Lists the files and asks for confirmation first.
The results file is not changed.
'''
def delete_other_galaxies():

    #collect the files that belong to other galaxies.
    #CHANGE: the list comes from other_galaxy_files, shared with the browser interface.
    files = other_galaxy_files()

    if not files:
        print(f"Nothing to delete: only {FIRST_GALAXY} is on disk.")
        return

    #show what will be deleted, then ask.
    total_mb = sum(path.stat().st_size for path in files) / 1e6
    print(f"\nThese {len(files)} files ({total_mb:.0f} MB) will be deleted:")
    for path in files:
        print(f"  {path.relative_to(HERE)}")
    answer = input("Delete them? [y/n]: ").strip().lower()
    if answer not in ("y", "yes"):
        print("Nothing deleted.")
        return

    for path in files:
        path.unlink()
    remove_empty_galaxy_folders()
    print(f"Deleted {len(files)} files. {FIRST_GALAXY} was kept.")


# ========== text shared by the terminal and the browser interface ==========

#the texts below are split into short paragraphs (separated by a blank line)
#and bullet lists (lines starting with "- "); text_blocks reads that layout.

#what each part of a run is about, explained before its results are shown.
EXPLAIN = {
    "intro": """
        The question for each galaxy is whether its stars alone can hold it
        together, or whether it needs extra, invisible mass: dark matter.

        Gas in a disk galaxy orbits the centre, and how fast it orbits at each
        distance tells us how much mass lies inside that distance. This works the
        same way as planets orbiting the Sun: the more mass there is inside an
        orbit, the stronger the pull toward the centre, and the faster something
        has to move to stay in that orbit.

        So we measure the orbital speed of the gas across the galaxy and compare
        it with what the stars could produce on their own. If the stars cannot
        supply enough mass to explain the measured speeds, the rest must be mass
        that gives off no light, which is what astronomers call dark matter.
        """,
    "galaxy": """
        The MaNGA catalog tells us three things about the galaxy:

        - How far away it is, from its redshift: how much the expansion of the
          universe has stretched its light. The farther away a galaxy is, the more
          its light has been stretched. The distance is needed to turn sizes on
          the sky, measured in arcseconds, into real sizes in kiloparsecs
          (1 kiloparsec is about 3,260 light-years).
        - How much mass is in its stars, estimated from how much light the galaxy
          gives off and from its colours. The colours show what kinds of stars are
          making the light, and so how much mass in stars it takes to make that
          much light.
        - How oval it looks. A round disk seen at a tilt looks oval, so the oval
          shape gives a first estimate of how tilted the disk is: the oval's short
          side divided by its long side equals the cosine of the tilt angle.
        """,
    "gas": """
        MaNGA recorded a full spectrum, the light spread out by colour, at
        thousands of spots across the galaxy. Hydrogen gas glows at one exact
        colour called H-alpha, red light with a wavelength of 656.5 nanometres.

        If the gas at a spot is moving away from us, that glow is shifted slightly
        toward red; if it is moving toward us, toward blue. This is the Doppler
        effect, the same effect that makes a passing siren sound higher as it
        comes toward you and lower as it moves away. A shift of 0.1 nanometres
        means the gas is moving at about 46 km/s toward or away from us.

        Before measuring the shift, the program removes the stretching caused by
        the galaxy's distance, so the shift that is left comes only from the gas
        moving within the galaxy. The size of the shift gives the speed, so
        measuring it at every spot gives a map of how the gas is moving. At spots
        where the H-alpha glow is too faint to measure reliably, no speed is
        recorded.
        """,
    "disk": """
        A spinning disk seen at a tilt has a recognisable pattern: one side moves
        away from us, the other toward us, and the speeds change smoothly in
        between. The program finds the disk that best reproduces the measured
        map, which gives its centre, its tilt and its top orbital speed.

        The measured speeds are smaller than the true orbital speeds, because we
        only see the part of the motion that points toward or away from us. How
        much is hidden depends on two things:

        - The tilt. A disk seen exactly face-on would show no motion toward or
          away from us at all.
        - Where a spot sits in the disk. Spots along the disk's long axis on the
          sky move straight toward or away from us, while spots along the short
          axis move across our view, so their motion is hidden.

        With the tilt known, the program divides each measured speed by the
        fraction of the motion that is visible at that spot, which gives the true
        orbital speed at that distance from the centre. It uses only spots within
        30 degrees of the long axis, because closer to the short axis so little of
        the motion is visible that dividing by it would greatly magnify the
        measurement errors. Orbital speed against distance is called the rotation
        curve.
        """,
    "halo": """
        Gravity sets how fast things orbit: the more mass inside an orbit, the
        faster the orbit. In numbers, the orbital speed squared equals G times the
        mass inside the orbit divided by the orbit's radius, v^2 = G M / r, where
        G is the gravitational constant.

        The program fits two ideas to the rotation curve and compares how well
        each one matches:

        - Stars alone. The stars' total mass is fixed at the catalog value, and
          the fit can only change how spread out the stars are. Almost all the
          stars are in the bright inner disk, so beyond it the mass inside an
          orbit stops growing while the radius keeps growing. The orbital speed
          should therefore rise through the bright part of the disk and then drop
          off: at four times the distance, the speed is half as large.
        - Stars plus a dark-matter halo. The same stars sit inside a roughly
          spherical cloud of dark matter. The cloud has a nearly constant density
          in its centre, a region called the core, and outside the core its
          density falls off as one over the distance squared. That falloff makes
          the cloud's mass grow in step with radius, which keeps the orbital speed
          level far from the centre. The fit adjusts the halo's central density
          and core size, along with how spread out the stars are.

        If the speed stays high far from the centre, something unseen is adding
        mass there, and the halo model will match much better. In the halo model
        the stars and the halo both pull on the gas, and the square of the total
        speed is the sum of the squares of the speed each would produce alone.
        """,
    "checks": """
        Finally, the program looks for signs that a fit should not be trusted:

        - A value stuck at the edge of the range it was allowed to take. This
          usually means the fit wanted to go further and did not find a real
          answer.
        - An uncertainty larger than the value itself. The data do not pin that
          value down.
        - A model that matches the data poorly, judged by its reduced
          chi-squared.
        - A quite different solution that fits just as well. The data cannot
          tell the two apart.

        The reduced chi-squared is the average of the squared differences between
        the model and the data, with each difference measured in units of that
        point's measurement error. A value near 1 means the model misses the data
        by about as much as the measurement errors would explain. A value well
        above 1 means the model does not describe the data, and a value well below
        1 usually means the measurement errors were overestimated.
        """,
}

#what each figure shows (printed under it in the terminal, shown with it in the browser).
CAPTION = {
    "reconstructed_image": """
        The galaxy as an ordinary picture, made by adding up all the light MaNGA
        recorded at each spot. The bright centre is the dense bulge of older
        stars, and the fainter light around it is the disk. The six-sided outline
        is the shape of MaNGA's bundle of fibres.
        """,
    "halpha_spectrum": """
        The light from the spot where the hydrogen glows brightest. In the zoom,
        the H-alpha spike and its two [N II] neighbours should sit on the dashed
        lines, which mark where the measured speed says they should be.

        [N II] is nitrogen that has lost one electron. It glows at two
        wavelengths on either side of H-alpha, and because it is in the same gas
        clouds, it moves at the same speed. If all three spikes sit on their
        dashed lines, the measured speed is right.
        """,
    "velocity_map": """
        Gas on the red side is moving away from us and gas on the blue side toward
        us: the disk is spinning. The colours are relative to the galaxy as a
        whole.

        The white band between the red and blue halves is where the gas moves
        across our view, so we see no motion toward or away from us there. Grey
        squares are spots where the H-alpha glow was too faint to measure.
        """,
    "rotation_curve": """
        Each dot is the orbital speed at one spot; the black curve is the
        best-fitting spinning disk. In a typical disk galaxy the speed rises
        steeply near the centre and then levels off.
        """,
    "disk_vs_halo": """
        Red is the best the stars alone can do; blue is stars plus a dark-matter
        halo. Where the dots sit above the red curve, the stars do not have enough
        gravity to hold the gas in orbit.

        The dotted blue curve shows the speed the stars alone produce in the halo
        model, and the dashed blue curve shows the speed the halo alone produces.
        """,
}

#the two places where a fit can go wrong in a way that is easiest to see by
#eye. only these are asked about.
QUESTION = {
    "rotation_curve": """
        Does the black curve follow the dots, rising and then levelling off?
        (Dots below zero or split into two bands mean the disk fit found the wrong
        centre or tilt.) If the centre or tilt is wrong, the orbital speeds and
        everything after them are wrong too.
        """,
    "disk_vs_halo": """
        Does the blue curve follow the dots at all distances? If it runs clearly
        above or below the dots over a range of distances, the halo model has not
        matched the data, and the answer should not be trusted.
        """,
}


'''
Split one of the texts above into blocks: a paragraph becomes a string, and a
bullet list becomes a list of strings (one per bullet). Paragraphs are
separated by blank lines; a bullet starts with "- " and may continue onto the
next lines. Line breaks inside a paragraph or bullet are removed.
'''
def text_blocks(text):
    blocks = []
    for chunk in text.strip().split("\n\n"):
        lines = [line.strip() for line in chunk.strip().splitlines() if line.strip()]
        if not lines:
            continue
        if lines[0].startswith("- "):
            bullets = []
            for line in lines:
                if line.startswith("- "):
                    bullets.append(line[2:])
                else:
                    bullets[-1] += " " + line
            blocks.append(bullets)
        else:
            blocks.append(" ".join(lines))
    return blocks


'''
Turn one of the texts above into Markdown for the browser page: paragraphs
separated by blank lines, bullets as a Markdown list.
'''
def to_markdown(text):
    parts = []
    for block in text_blocks(text):
        if isinstance(block, list):
            parts.append("\n".join(f"- {item}" for item in block))
        else:
            parts.append(block)
    return "\n\n".join(parts)


'''
Print one of the texts above in the terminal: each paragraph wrapped and
indented, bullets with a hanging indent, and a blank line between blocks.
say is the function that shows the text (print by default).
'''
def explain(text, say=print):
    for i, block in enumerate(text_blocks(text)):
        if i > 0:
            say("")
        if isinstance(block, list):
            for item in block:
                say(textwrap.fill(item, width=88, initial_indent="   - ",
                                  subsequent_indent="     "))
        else:
            say(textwrap.fill(block, width=88, initial_indent="   ",
                              subsequent_indent="   "))


'''
Print a section heading, underlined, e.g.
    How the gas is moving
    ---------------------
'''
def heading(title, say=print):
    say(f"\n{title}\n{'-' * len(title)}")


'''
Put several of a galaxy's saved figures side by side in one image and save it
in the galaxy's folder as <title>_<plateifu>.png (e.g. data_8138-9101.png).
names are the figure names without the galaxy ID, left to right.
Each panel's width follows its figure's shape, so nothing is stretched.
Returns the path of the combined image.
'''
def combine_figures(title, names, plateifu):
    images = [plt.imread(velocity_map.figure_path(name, plateifu)) for name in names]

    #width of each panel relative to its height (width / height of the image).
    ratios = [image.shape[1] / image.shape[0] for image in images]
    fig, axes = plt.subplots(1, len(images), figsize=(5 * sum(ratios), 5),
                             gridspec_kw={"width_ratios": ratios}, squeeze=False)
    for ax, image in zip(axes[0], images):
        ax.imshow(image)
        ax.axis("off")
    fig.tight_layout()

    path = velocity_map.figure_path(title, plateifu)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


'''
Open one combined image (from combine_figures) in a window, print what each
panel shows, and ask the QUESTION for each panel that has one.
The window stays open while the program continues, so it can still be looked
at later in the run; all windows are closed after the last question.
Returns a list of flags, one for each fit the person said looks wrong.
title: "data" or "fits"; names: the panels in it, left to right.
'''
def review_figure(title, names, plateifu):
    path = velocity_map.figure_path(title, plateifu)

    #open the image without stopping the program.
    image = plt.imread(path)
    fig, ax = plt.subplots(figsize=(14, 14 * image.shape[0] / image.shape[1]))
    ax.imshow(image)
    ax.axis("off")
    fig.tight_layout()
    plt.show(block=False)
    plt.pause(0.5)

    #what each panel shows, labelled by its position, with a blank line between.
    positions = {1: [""], 2: ["Left", "Right"], 3: ["Left", "Middle", "Right"]}[len(names)]
    print(f"\n   Figure window ({path.name}):")
    for position, name in zip(positions, names):
        print(f"\n   {position}" if position else "")
        explain(CAPTION[name])

    #ask only about the fits.
    flags = []
    for name in [name for name in names if name in QUESTION]:
        print("")
        explain(QUESTION[name])
        while True:
            answer = input("   [y/n]: ").strip().lower()
            if answer in ("y", "yes", "n", "no"):
                break
            print("   Please type y or n.")
        if answer.startswith("n"):
            note = input("   What looks wrong? (press Enter to skip): ").strip()
            fit_name = {"rotation_curve": "the spinning-disk fit",
                        "disk_vs_halo": "the dark-matter halo fit"}[name]
            flags.append(f"{fit_name} looked wrong by eye" + (f": {note}" if note else ""))
    if any(name in QUESTION for name in names):
        plt.close("all")
    return flags


'''
Combine the figures into one image and review it (helper for run).
Returns a list of flags (empty if nothing was marked wrong).
'''
def show_combined(title, names, plateifu, review):
    combine_figures(title, names, plateifu)
    return review(title, names, plateifu) or []


'''
Describe a reduced chi-squared in words. About 1 means the model matches the
data as well as the measurement errors allow; much larger means it misses.
'''
def fit_quality(chi2_red):
    if chi2_red < 1.5:
        return "matches the data well"
    if chi2_red < 3:
        return "matches the data reasonably"
    return "misses the data"


'''
Run every step on one galaxy and return one row for the results file.
Each part first explains what is being done, then says what was found, then
shows its figures: one image of the data (galaxy, spectrum, velocity map) and
one image of the fits (rotation curve, stars vs. halo), whose two fits are
checked by eye.
What was found in each part is also kept in row["findings"] (section title ->
text), so the browser page can show it; save_result leaves it out of the file.

say:    function that shows each message (print by default; the browser
        interface can collect the messages instead).
review: function(title, names, plateifu) that shows one combined image and
        returns a list of flags (default review_figure asks in the terminal;
        the browser interface passes one that returns nothing and asks on its
        page instead).
'''
def run(plateifu, say=print, review=None):

    #start the row that will be saved for this galaxy.
    row = {"plateifu": plateifu, "date": date.today().isoformat(),
           "status": "", "flags": "", "notes": ""}

    #CHANGE: how figures are reviewed can be chosen; the terminal asks y/n.
    if review is None:
        review = review_figure

    #flags from the figure reviews and the fit checks; any flag means "needs review".
    review_flags = []

    #what was found in each section, printed now and kept for the browser page.
    findings = {}
    row["findings"] = findings

    def found(title, text):
        findings[title] = text
        say("\n   For this galaxy:\n")
        explain(text, say)

    say(f"\n=== Does galaxy {plateifu} need dark matter? ===\n")
    explain(EXPLAIN["intro"], say)

    # ---------- the galaxy ----------

    heading("The galaxy", say)
    explain(EXPLAIN["galaxy"], say)
    z, mass_catalog, ba = velocity_map.catalog_values(plateifu)
    row.update(z=z, mass_catalog=mass_catalog, ba=ba,
               inclination_guess=float(np.degrees(np.arccos(ba))))
    distance_mly = disk_vs_halo.cosmo.comoving_distance(z).value * 3.262   #Mpc -> million light-years
    stars = mass_catalog / disk_vs_halo.cosmo.h**2
    kpc_per_arcsec = disk_vs_halo.cosmo.kpc_proper_per_arcmin(z).to(
        disk_vs_halo.u.kpc / disk_vs_halo.u.arcsec).value
    found("The galaxy", f"""
        - It is at redshift {z:.3f}, about {distance_mly:,.0f} million light-years
          away. At this distance, 1 arcsecond on the sky is {kpc_per_arcsec:.2f}
          kiloparsecs across.
        - Its stars add up to about {stars / 1e9:,.0f} billion times the mass of
          the Sun.
        - It looks {ba:.2f} times as wide as it is long, which means the disk is
          tilted about {np.degrees(np.arccos(ba)):.0f}° from face-on.
        """)

    #CHANGE: download the data cube if it is not already on disk.
    velocity_map.download_cube(plateifu)
    flux, ivar, wave = velocity_map.load_cube(plateifu)
    velocity_map.plot_reconstructed_image(flux, plateifu)

    # ---------- how the gas is moving ----------

    heading("How the gas is moving", say)
    explain(EXPLAIN["gas"], say)
    x_map, y_map, v_map, ve_map = velocity_map.measure_velocities(flux, ivar, wave, z)

    #keep only spaxels with valid velocities, as 1-D arrays.
    x, y, v, ve = velocity_map.valid_spaxels(x_map, y_map, v_map, ve_map)
    row.update(n_spaxels=len(v), n_spaxels_total=v_map.size)
    if len(v) > 0:
        row.update(v_min=float(np.min(v)), v_max=float(np.max(v)), ve_median=float(np.median(ve)))
        found("How the gas is moving", f"""
            The hydrogen glow was bright enough to measure at {len(v)} of the
            {v_map.size} spots. The gas speeds range from {-np.min(v):.0f} km/s
            toward us to {np.max(v):.0f} km/s away from us, each measured to about
            ±{np.median(ve):.0f} km/s.
            """)

    #CHANGE: plot the H-alpha spectrum before the skip checks,
    #so it is shown for every galaxy, including ones that are skipped.
    velocity_map.plot_halpha_spectrum(flux, wave, z, v_map, plateifu)

    #a skipped galaxy still gets its data image (without the velocity map,
    #which needs measured spaxels).
    data_panels = ["reconstructed_image", "halpha_spectrum"]

    #stop if no spaxel has a strong enough H-alpha line to measure,
    #for example a galaxy with little gas or star formation.
    if len(v) == 0:
        show_combined("data", data_panels, plateifu, review)
        found("How the gas is moving", """
            No spot has a strong enough hydrogen glow to measure, so this galaxy
            has too little gas for this method. It is skipped.
            """)
        row.update(status="skipped", flags="no usable H-alpha spaxels")
        return row

    #stop early if the map is not good enough to fit.
    flags = screen_velocity_map(x, y, v, ve)
    if flags:
        show_combined("data", data_panels, plateifu, review)
        found("How the gas is moving", "The velocity map is not good enough to fit, "
              "so this galaxy is skipped: " + "; ".join(flags) + ".")
        row.update(status="skipped", flags=";".join(flags))
        return row

    velocity_map.plot_velocity_map(v_map, ve_map, plateifu)
    review_flags += show_combined("data", data_panels + ["velocity_map"], plateifu, review)

    # ---------- the rotation curve ----------

    heading("The rotation curve", say)
    explain(EXPLAIN["disk"], say)
    vf, best_par = base_curve.fit_velocity_field(x, y, v, ve, ba)
    x0, y0, pa, inc, v_top, h, v_bulk = best_par
    r, v_rot, v_rot_err = base_curve.extract_rotation_curve(vf, best_par)
    row.update(r_min_pix=float(r.min()), r_max_pix=float(r.max()))

    #CHANGE: distances in kpc (from the redshift), shared by both curve plots.
    r_kpc, stellar_mass = disk_vs_halo.to_physical_units(r, z, mass_catalog)
    kpc_per_pixel = r_kpc[0] / r[0]
    inc_guess = np.degrees(np.arccos(ba))
    geometry = ("This is close to the estimate from the galaxy's shape, which is a "
                "sign the fit found the right geometry."
                if abs(inc - inc_guess) < 10 else
                "This differs from the estimate from the galaxy's shape by more than "
                "10°, so the fitted geometry is worth checking.")
    found("The rotation curve", f"""
        - The best-fitting disk is tilted {inc:.0f}° from face-on (the catalog's
          oval shape suggested {inc_guess:.0f}°). {geometry}
        - Its gas speeds up to a top orbital speed of {v_top:.0f} km/s, reached
          about {2 * h * kpc_per_pixel:.0f} kpc from the centre.
        - That gives {len(r)} orbital-speed measurements from {r_kpc.min():.1f} to
          {r_kpc.max():.1f} kpc from the centre.
        """)
    base_curve.plot_rotation_curve(vf, best_par, r, v_rot, v_rot_err, plateifu,
                                   kpc_per_pixel=kpc_per_pixel)

    #save the geometry so it can be compared with the catalog later.
    row.update(dict(zip(vf.par_name, best_par)))

    #CHANGE: flag a velocity-field fit that ended on one of its limits.
    review_flags += check_velocity_field(best_par, vf.par_name)

    #stop early if the rotation curve is not good enough to fit.
    flags = screen_rotation_curve(r, v_rot, v_rot_err)
    if flags:
        #a skipped galaxy still gets its fits image (rotation curve only).
        show_combined("fits", ["rotation_curve"], plateifu, review)
        found("The rotation curve", "The rotation curve is not good enough for the "
              "mass models, so this galaxy is skipped: " + "; ".join(flags) + ".")
        row.update(status="skipped", flags=";".join(flags))
        return row

    # ---------- stars alone, or stars plus dark matter ----------

    heading("Stars alone, or stars plus dark matter?", say)
    explain(EXPLAIN["halo"], say)
    fit = disk_vs_halo.fit_models(r_kpc, v_rot, v_rot_err, stellar_mass)

    #CHANGE: the halo's size described in words; a limit when the data cannot pin it down.
    if fit["halo_r_c_limit"] == "lower":
        core = (f"The halo's core is larger than {fit['r_outer_kpc']:.0f} kpc: the "
                "curve is still rising at the last point, so the data do not reach "
                "the edge of the core.")
    elif fit["halo_r_c_limit"] == "upper":
        core = (f"The halo's core is smaller than {fit['r_inner_kpc']:.1f} kpc, too "
                "small for the data to resolve.")
    else:
        core = (f"The halo's core, the central region where its density is nearly "
                f"constant, is about {fit['halo_r_c']:.1f} ± {fit['halo_r_c_err']:.1f} "
                "kpc across.")

    #CHANGE: the speed the stars and the halo would each give at the last point,
    #and the two combined (squares add), instead of "the halo supplies X".
    r_last = np.array([fit["r_outer_kpc"]])
    v_stars_last = disk_vs_halo.v_disk(r_last, fit["halo_R_d"], fit["stellar_mass"])[0]
    v_both_last = np.hypot(v_stars_last, fit["v_halo_outer"])
    found("Stars alone, or stars plus dark matter?", f"""
        - Stars alone: the best they can do {fit_quality(fit['disk_chi2_red'])}
          (reduced chi-squared {fit['disk_chi2_red']:.1f}; about 1 is a good fit).
          On average, this model misses each point by about
          {np.sqrt(fit['disk_chi2_red']):.1f} times that point's measurement error.
        - Stars plus a dark-matter halo: {fit_quality(fit['halo_chi2_red'])}
          (reduced chi-squared {fit['halo_chi2_red']:.1f}), missing each point by
          about {np.sqrt(fit['halo_chi2_red']):.1f} times its measurement error.
        - At the last measured point, {fit['r_outer_kpc']:.0f} kpc from the centre,
          the halo's gravity alone would keep gas orbiting at
          {fit['v_halo_outer']:.0f} ± {fit['v_halo_outer_err']:.0f} km/s, and the
          stars' gravity alone at {v_stars_last:.0f} km/s. Combined, they give
          {v_both_last:.0f} km/s.
        - {core}
        """)
    disk_vs_halo.plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu)
    review_flags += show_combined("fits", ["rotation_curve", "disk_vs_halo"], plateifu, review)

    # ---------- check the fits ----------

    heading("Can the fits be trusted?", say)
    explain(EXPLAIN["checks"], say)
    flags = review_flags + check_fit(fit)
    if flags:
        found("Can the fits be trusted?",
              "Warning signs found, so this result needs a closer look:\n\n" +
              "\n".join(f"- {flag}" for flag in flags))
    else:
        found("Can the fits be trusted?", "No warning signs.")

    #the alternative solutions are arrays, not single numbers, so they are
    #left out of the results row (their count is kept).
    fit.pop("similar_solutions")
    row.update(fit)
    row.update(status="needs review" if flags else "ok", flags=";".join(flags))

    #CHANGE: a direct answer, then how it was decided; the answer is saved in the row.
    row["conclusion"] = conclusion(fit)
    heading("Answer", say)
    explain(row["conclusion"], say)
    say("")
    explain(how_decided(fit), say)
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

    #run the pipeline; record failures instead of crashing silently.
    #save errors with status "error" so the galaxy is not picked again.
    #removing its row from results.csv allows it to be run again.
    try:
        row = run(plateifu)
    except Exception as err:
        row = {"plateifu": plateifu, "date": date.today().isoformat(),
               "status": "error", "flags": "", "notes": repr(err)}

    #CHANGE: the results were already described in words during the run, so
    #the row is not printed; only an error is reported.
    if row["status"] == "error":
        print(f"\nThe analysis stopped with an error: {row['notes']}")

    #ask whether to keep the results (saved only if kept).
    plt.close("all")
    ask_keep_or_discard(row)
