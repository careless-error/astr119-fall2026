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


'''
Checks before fitting: is there enough data and a clear rotation gradient?
Returns a list of flags (empty means "ok"); any flag skips the galaxy.
'''
def screen_velocity_map(x, y, v, ve):
    flags = []

    #1. enough valid spaxels to fit 7 parameters reliably.
    if len(v) < MIN_SPAXELS:
        flags.append(f"only {len(v)} valid spaxels (need {MIN_SPAXELS})")

    #2. the rotation must stand out from the noise. the amplitude is half the
    #spread between the 5th and 95th percentile velocities; the noise is the
    #typical spaxel error with the fit's error floor added in quadrature.
    amplitude = (np.percentile(v, 95) - np.percentile(v, 5)) / 2
    noise = np.sqrt(np.median(ve)**2 + base_curve.ERROR_FLOOR_KMS**2)
    if amplitude < MIN_ROTATION_TO_NOISE * noise:
        flags.append(f"rotation too weak: amplitude {amplitude:.0f} km/s is less than "
                     f"{MIN_ROTATION_TO_NOISE} x noise ({noise:.0f} km/s)")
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
            flags.append(f"velocity-field {name} = {value:.2f} is at its fit limit")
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
        flags.append(f"only {len(r)} rotation-curve points (need {MIN_CURVE_POINTS})")
    if len(r) > 0 and r.max() < MIN_CURVE_RADIUS:
        flags.append(f"rotation curve only reaches {r.max():.1f} pixels (need {MIN_CURVE_RADIUS})")
    return flags


'''
One-sentence conclusion from the data: does the disk + dark-matter halo fit
the rotation curve better than the stars alone?
Uses the BIC difference (BIC of disk only minus BIC of disk + halo; positive
favours the halo). BIC is chi-squared plus a penalty for each extra parameter,
so the halo only wins if it improves the fit by more than its two extra
parameters (rho0, r_c) would by chance. Strength levels are the standard ones:
above 10 very strong, 6-10 strong, 2-6 positive, -2 to 2 no preference.
fit is the dict from disk_vs_halo.fit_models. Returns a string.
'''
def conclusion(fit):
    dbic = fit["delta_bic"]
    numbers = (f"(BIC difference {dbic:.0f}; reduced chi-squared "
               f"{fit['halo_chi2_red']:.1f} with halo vs {fit['disk_chi2_red']:.1f} stars only)")
    if dbic > 10:
        verdict = "The dark-matter halo fit is much better than the stars alone"
    elif dbic > 6:
        verdict = "The dark-matter halo fit is better than the stars alone"
    elif dbic > 2:
        verdict = "The dark-matter halo fit is slightly better than the stars alone"
    elif dbic >= -2:
        verdict = "The data cannot tell the halo fit and the stars alone apart"
    else:
        verdict = "The stars alone fit better; the halo is not needed"
    return f"{verdict} {numbers}."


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
            flags.append(f"{key} = {value:.3g} is at its fit limit")

        #2. error larger than the value: the data do not determine it.
        if err > MAX_RELATIVE_ERROR * abs(value):
            flags.append(f"{key} undetermined: {value:.3g} +/- {err:.2g}")

    #3. reduced chi-squared far from 1: the model does not describe the data
    #(too high), or the errors are much larger than the scatter (too low).
    chi2_red = fit["halo_chi2_red"]
    if not CHI2_RED_LOW <= chi2_red <= CHI2_RED_HIGH:
        flags.append(f"disk + halo reduced chi-squared {chi2_red:.2f} is outside "
                     f"{CHI2_RED_LOW}-{CHI2_RED_HIGH}")

    #4. a different disk + halo solution fits about as well, so the best-fit
    #parameters are not unique. fit_models decides which solutions count
    #(rule: disk_vs_halo.SIMILAR_SOLUTIONS); they are drawn dashed on the plot.
    n = fit["n_similar_solutions"]
    if n > 0:
        flags.append(f"{n} other disk + halo solution(s) fit about equally well "
                     "(dashed on the plot): R_d, rho0 and r_c are not unique")

    #5. the halo speed at the last radius must be measured, whatever r_c is:
    #it is what shows whether a halo is needed.
    if fit["v_halo_outer_err"] > MAX_RELATIVE_ERROR * fit["v_halo_outer"]:
        flags.append(f"halo speed at the last radius undetermined: "
                     f"{fit['v_halo_outer']:.0f} +/- {fit['v_halo_outer_err']:.0f} km/s")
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

#explanation shown at the start of each step (with some of the science).
EXPLAIN = {
    "catalog": """The redshift z says how much the expansion of the universe has
        stretched the galaxy's light: every wavelength is longer by a factor (1 + z).
        It also gives the distance, which converts angles on the sky into kpc.
        The stellar mass is estimated from the galaxy's brightness and colours.
        The axis ratio b/a is how round the galaxy looks: a circular disk tilted
        by an angle i looks squashed to b/a = cos(i), which gives a first guess
        for the tilt (inclination).""",
    "cube": """MaNGA observes each galaxy through a bundle of optical fibres,
        so it records a full spectrum at every position. The data cube has two
        sky directions (spaxels, 0.5 arcsec each) and one wavelength direction.
        Averaging over wavelength turns the cube back into an ordinary picture.""",
    "velocities": """H-alpha is light at 6564.6 Å from hydrogen gas that young, hot
        stars have ionized. After removing the galaxy's redshift, any remaining
        shift of the line is a Doppler shift from the gas moving toward us
        (shorter wavelength, blue) or away from us (longer, red):
        v = c (lambda - lambda_0) / lambda_0. The line centre is found as the
        flux-weighted average wavelength of the 5 brightest bins. Spaxels where
        the line is weak (signal-to-noise below 5) are left out.""",
    "disk_fit": """The model is a thin, tilted, rotating disk. Gas at radius r moves
        in a circle at speed V(r) = Vmax tanh(r / h), rising and then levelling
        off. We only see the part of that motion along our line of sight:
        v_observed = v_bulk + V(r) sin(i) cos(theta), where i is the tilt and theta
        the angle around the disk from the major axis. The fit finds the
        centre, position angle, inclination, Vmax, h and bulk velocity.""",
    "rotation_curve": """Using the fitted tilt and centre, each spaxel's velocity is
        corrected back to its true circular speed. Only spaxels near the major
        axis are used: near the minor axis cos(theta) is close to 0, so dividing
        by it would blow up the noise.""",
    "disk_vs_halo": """For circular motion, gravity sets the speed: v^2 = G M(<r) / r,
        where M(<r) is the mass inside radius r. If the stars were all the mass,
        the speed would fall again beyond the bright disk (model A, red). In
        real galaxies the speed often stays high far out, as Vera Rubin found
        in the 1970s, which needs extra unseen mass: a dark-matter halo
        (model B, blue). BIC compares the two fits and penalises the halo
        model's two extra parameters.""",
    "checks": """Automatic checks look for fits that should not be trusted: a
        parameter stuck at its allowed limit, a parameter whose error is larger
        than its value, a poor reduced chi-squared, or two different solutions
        that fit equally well. Any figure you marked as wrong is listed too.""",
}

#what a correct version of each figure looks like.
LOOK_FOR = {
    "reconstructed_image": """a galaxy near the middle of a hexagon (the fibre bundle's shape),
        brightest at its centre and fading outward, and roughly as squashed as
        b/a suggests. An empty or patchy image means a problem with the cube.""",
    "halpha_spectrum": """in the zoomed panel, three emission spikes: H-alpha in the middle and
        the two weaker [N II] lines on either side (the right one about 3 times
        stronger than the left). Each spike should sit on its dashed line,
        which shows that the measured velocity is right. A galaxy with no
        spikes has too little star-forming gas to measure.""",
    "velocity_map": """one side of the galaxy red (moving away) and the opposite side blue
        (moving toward us), with a smooth white band through the centre: the
        pattern of a rotating disk. Speckled or random colours mean the
        velocities are noise.""",
    "rotation_curve": """points that rise from near 0 at the centre and level off, following
        the red curve. Negative speeds, or two separate bands of points, mean
        the fitted centre or tilt is off.""",
    "disk_vs_halo": """the blue curve passing through the points at all radii. If the red
        curve (stars only) falls below the outer points, the stars alone
        cannot hold the gas in orbit at that speed: evidence for dark matter.""",
}

# ========== explanations and figure reviews ==========

'''
Print an explanation paragraph, wrapped and indented to fit the terminal.
say is the function that shows the text (print by default).
'''
def explain(text, say=print):
    say(textwrap.fill(" ".join(text.split()), width=88,
                      initial_indent="   ", subsequent_indent="   "))


'''
Show one saved figure, say what a correct one looks like, and ask whether it
looks correct. Returns a flag string if the answer is no, otherwise None.
name is the figure's file name without the galaxy ID (e.g. "velocity_map").
'''
def review_figure(name, plateifu, look_for):
    path = velocity_map.figure_path(name, plateifu)

    #open the figure without stopping the program, so it stays visible
    #while the question is answered.
    fig, ax = plt.subplots(figsize=(9, 7))
    ax.imshow(plt.imread(path))
    ax.axis("off")
    fig.tight_layout()
    plt.show(block=False)
    plt.pause(0.5)

    print(f"\n   CHECK {path.name}")
    explain("What a correct plot looks like: " + look_for)
    while True:
        answer = input("   Does this look correct? [y/n]: ").strip().lower()
        if answer in ("y", "yes", "n", "no"):
            break
        print("   Please type y or n.")
    plt.close(fig)

    if answer.startswith("y"):
        return None
    note = input("   What looks wrong? (press Enter to skip): ").strip()
    return f"{name} looked wrong to the user" + (f": {note}" if note else "")


'''
Run every step on one galaxy and return one row for the results file.
Each step explains what it does, and each figure is shown for review.

say:    function that shows each message (print by default; the browser
        interface can collect the messages instead).
review: function(name, plateifu, look_for) that reviews one figure and returns
        a flag string or None (default review_figure asks y/n in the terminal;
        the browser interface passes one that returns None and reviews the
        figures on its results page instead).
'''
def run(plateifu, say=print, review=None):

    #start the row that will be saved for this galaxy.
    row = {"plateifu": plateifu, "date": date.today().isoformat(),
           "status": "", "flags": "", "notes": ""}

    #CHANGE: each step prints what it is doing and what it found.
    say(f"\n=== Analyzing {plateifu} ===")

    #CHANGE: how figures are reviewed can be chosen; the terminal asks y/n.
    if review is None:
        review = review_figure

    #flags from the figure reviews and the fit checks; any flag means "needs review".
    review_flags = []

    #read the redshift, stellar mass, and axis ratio from the catalog.
    say("\n1. Reading catalog values ...")
    explain(EXPLAIN["catalog"], say)
    z, mass_catalog, ba = velocity_map.catalog_values(plateifu)
    row.update(z=z, mass_catalog=mass_catalog, ba=ba,
               inclination_guess=float(np.degrees(np.arccos(ba))))
    say(f"   redshift z = {z:.4f}, catalog mass = {mass_catalog:.3g} (solar masses / h^2), b/a = {ba:.2f}")
    say(f"   so the inclination guess is arccos({ba:.2f}) = {np.degrees(np.arccos(ba)):.0f} deg")

    #CHANGE: download the data cube if it is not already on disk.
    say("\n2. Getting the data cube ...")
    velocity_map.download_cube(plateifu)

    # ---------- velocity map ----------

    #load the cube and save an image of the galaxy as a check.
    say("\n3. Loading the cube ...")
    explain(EXPLAIN["cube"], say)
    flux, ivar, wave = velocity_map.load_cube(plateifu)
    say(f"   {flux.shape[1]} x {flux.shape[2]} spaxels, {flux.shape[0]} wavelengths "
          f"({wave[0]:.0f}-{wave[-1]:.0f} Å)")
    velocity_map.plot_reconstructed_image(flux, plateifu)

    flag = review("reconstructed_image", plateifu, LOOK_FOR["reconstructed_image"])
    if flag:
        review_flags.append(flag)

    #measure the H-alpha velocity in each spaxel, as 2-D maps (NaN where rejected).
    say("\n4. Measuring the H-alpha velocity in each spaxel ...")
    explain(EXPLAIN["velocities"], say)
    x_map, y_map, v_map, ve_map = velocity_map.measure_velocities(flux, ivar, wave, z)

    #keep only spaxels with valid velocities, as 1-D arrays.
    x, y, v, ve = velocity_map.valid_spaxels(x_map, y_map, v_map, ve_map)
    row.update(n_spaxels=len(v), n_spaxels_total=v_map.size)
    if len(v) > 0:
        row.update(v_min=float(np.min(v)), v_max=float(np.max(v)), ve_median=float(np.median(ve)))
    if len(v) > 0:
        say(f"   kept {len(v)} of {v_map.size} spaxels (H-alpha S/N >= 5); "
              f"velocities {np.min(v):.0f} to {np.max(v):.0f} km/s, typical error {np.median(ve):.1f} km/s")

    #CHANGE: plot and review the H-alpha spectrum before the skip checks,
    #so it is shown for every galaxy, including ones that are skipped.
    velocity_map.plot_halpha_spectrum(flux, wave, z, v_map, plateifu)
    flag = review("halpha_spectrum", plateifu, LOOK_FOR["halpha_spectrum"])
    if flag:
        review_flags.append(flag)

    #stop if no spaxel has a strong enough H-alpha line to measure,
    #for example a galaxy with little gas or star formation.
    #CHANGE: recorded as "skipped" instead of failing in the plots below.
    if len(v) == 0:
        say("   no spaxel has a strong enough H-alpha line: galaxy skipped")
        row.update(status="skipped", flags="no usable H-alpha spaxels")
        return row

    #stop early if the map is not good enough to fit.
    flags = screen_velocity_map(x, y, v, ve)
    if flags:
        say("   skipped: " + "; ".join(flags))
        row.update(status="skipped", flags=";".join(flags))
        return row

    #save the velocity map, and check that the lines in the strongest
    #H-alpha spaxel sit where its measured velocity predicts.
    #CHANGE: plotted after the checks, so there is always a spaxel to plot.
    velocity_map.plot_velocity_map(v_map, ve_map, plateifu)
    flag = review("velocity_map", plateifu, LOOK_FOR["velocity_map"])
    if flag:
        review_flags.append(flag)

    # ---------- velocity-field fit ----------

    #fit the disk geometry and extract speeds near the major axis.
    say("\n5. Fitting a rotating-disk model to the velocity map ...")
    explain(EXPLAIN["disk_fit"], say)
    vf, best_par = base_curve.fit_velocity_field(x, y, v, ve, ba)
    for name, value in zip(vf.par_name, best_par):
        say(f"   {name}: {value:.2f}")

    say("\n6. Extracting the rotation curve (spaxels within 30 deg of the major axis) ...")
    explain(EXPLAIN["rotation_curve"], say)
    r, v_rot, v_rot_err = base_curve.extract_rotation_curve(vf, best_par)
    row.update(r_min_pix=float(r.min()), r_max_pix=float(r.max()))
    say(f"   {len(r)} points, radius {r.min():.1f} to {r.max():.1f} pixels")
    base_curve.plot_rotation_curve(vf, best_par, r, v_rot, v_rot_err, plateifu)
    flag = review("rotation_curve", plateifu, LOOK_FOR["rotation_curve"])
    if flag:
        review_flags.append(flag)

    #save the geometry so it can be compared with the catalog later.
    row.update(dict(zip(vf.par_name, best_par)))

    #CHANGE: flag a velocity-field fit that ended on one of its limits.
    review_flags += check_velocity_field(best_par, vf.par_name)

    #stop early if the rotation curve is not good enough to fit.
    flags = screen_rotation_curve(r, v_rot, v_rot_err)
    if flags:
        say("   skipped: " + "; ".join(flags))
        row.update(status="skipped", flags=";".join(flags))
        return row

    # ---------- disk vs disk + halo ----------

    #convert radii to kpc and the catalog mass to solar masses.
    r_kpc, stellar_mass = disk_vs_halo.to_physical_units(r, z, mass_catalog)

    #fit both models and plot them.
    say("\n7. Fitting stellar disk vs. disk + dark-matter halo ...")
    explain(EXPLAIN["disk_vs_halo"], say)
    say(f"   radius {r_kpc.min():.1f} to {r_kpc.max():.1f} kpc; stellar mass {stellar_mass:.3g} solar masses")
    fit = disk_vs_halo.fit_models(r_kpc, v_rot, v_rot_err, stellar_mass)
    say(f"   disk only:   reduced chi-squared {fit['disk_chi2_red']:.1f}")
    say(f"   disk + halo: reduced chi-squared {fit['halo_chi2_red']:.1f}")
    say(f"   BIC difference {fit['delta_bic']:.0f} (above 10 strongly prefers disk + halo)")
    say(f"   halo speed at {fit['r_outer_kpc']:.1f} kpc: {fit['v_halo_outer']:.0f} +/- {fit['v_halo_outer_err']:.0f} km/s")

    #CHANGE: report the core radius as a limit when the data cannot measure it.
    if fit["halo_r_c_limit"] == "lower":
        say(f"   halo core radius: larger than {fit['r_outer_kpc']:.1f} kpc (the curve is still "
              "rising at the last point, so the core is bigger than the data reach)")
    elif fit["halo_r_c_limit"] == "upper":
        say(f"   halo core radius: smaller than {fit['r_inner_kpc']:.1f} kpc (the halo is "
              "already flat at the first point, so the core is smaller than the data resolve)")
    else:
        say(f"   halo core radius: {fit['halo_r_c']:.2f} +/- {fit['halo_r_c_err']:.2f} kpc")
    disk_vs_halo.plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu)
    flag = review("disk_vs_halo", plateifu, LOOK_FOR["disk_vs_halo"])
    if flag:
        review_flags.append(flag)

    # ---------- check the fit ----------

    #flag fits that need review by hand.
    #fit_models returns a dict of numbers for the results row.
    say("\n8. Checking the fits ...")
    explain(EXPLAIN["checks"], say)
    flags = review_flags + check_fit(fit)
    for flag in flags:
        say(f"   FLAG: {flag}")
    if not flags:
        say("   no problems found")
    #the alternative solutions are arrays, not single numbers, so they are
    #left out of the results row (their count is kept).
    fit.pop("similar_solutions")
    row.update(fit)
    row.update(status="needs review" if flags else "ok", flags=";".join(flags))
    say(f"   status: {row['status']}")

    #CHANGE: brief conclusion from the BIC difference, also saved in the row.
    row["conclusion"] = conclusion(fit)
    say(f"\nConclusion: {row['conclusion']}")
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

    #show the results, then ask whether to keep them.
    #CHANGE: the row is saved only if the user chooses to keep it.
    for key, value in row.items():
        print(f"  {key}: {value}")
    ask_keep_or_discard(row)
