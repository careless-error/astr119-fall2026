"""
Does a galaxy need dark matter? This program measures how fast the gas in a
MaNGA galaxy orbits at each distance from the centre, and tests whether the
gravity of the galaxy's stars alone can explain those speeds. If the gas
orbits faster than the stars can account for, something unseen must be adding
gravity. A dark-matter halo, a large cloud of invisible mass surrounding the
galaxy, is one plausible explanation, so the program also tests whether stars
plus a halo match the measured speeds.

Run it (from any folder):
    python main.py             #choose a galaxy from a menu
    python main.py 8138-9101   #run one galaxy directly
or in the browser:
    streamlit run app.py

Everything the program needs is in this folder, so the folder can be moved
or copied anywhere:
    main.py           the analysis in order, explanations, checks, results file
    app.py            the browser page (uses main.run)
    velocity_map.py   load a data cube, measure the H-alpha gas velocities
    base_curve.py     fit a spinning disk, extract the rotation curve
    disk_vs_halo.py   fit stars alone and stars + dark-matter halo
    mangaRotCurves.py the instructor's disk model (a copy)
    test_pipeline.py  checks that 8138-9101 still gives its known result
    catalog/          the MaNGA catalog (drpall-v3_1_1.fits)
    cubes/            data cubes, downloaded from SDSS when first needed
    galaxies/<id>/    each galaxy's figures, and its result if kept
    data/results.csv  every kept result (made the first time one is kept)
"""

#do not write __pycache__ folders: they would only clutter this folder.
import sys
sys.dont_write_bytecode = True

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

#CHANGE: selection now reads the FITS catalog (catalog/drpall-v3_1_1.fits),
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
ranked by IFU size (largest first), then by axis ratio closest to 0.5.
Returns a DataFrame.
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

    #CHANGE: one summary image with all the figures goes with the saved data;
    #the separate figures are then deleted, so the folder holds just
    #result.csv and summary_<plateifu>.png.
    answer = row.get("conclusion")
    if not isinstance(answer, str):
        answer = f"skipped ({row.get('flags', '')})".replace(";", "; ")
    summary = make_summary(row["plateifu"], f"{row['plateifu']}: {answer}")
    for path in galaxy_file.parent.glob("*.png"):
        if path != summary:
            path.unlink()
    print(f"Saved to {RESULTS_FILE.relative_to(HERE)}, and {galaxy_file.relative_to(HERE)} "
          f"with {summary.name if summary else 'no figures'}")


'''
Ask whether to keep or discard this galaxy's results.
Keep: append the row to RESULTS_FILE, and save the row and one summary
image in the galaxy's folder (save_result).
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
        flags.append(f"a speed could be measured in only {len(v)} spaxels, and at "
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
        #CHANGE: in spaxels, with the size on the sky in arcseconds.
        arcsec = velocity_map.SPAXEL_ARCSEC
        flags.append(f"the rotation curve only reaches {r.max():.1f} spaxels "
                     f"({r.max() * arcsec:.1f} arcseconds) from the centre, and at least "
                     f"{MIN_CURVE_RADIUS} are needed to see how the speed behaves far out")
    return flags


'''
Find where a fitted curve misses the measured speeds the most, on average.
The points are split by distance into n_ranges ranges holding equal numbers of
points, and the average miss (measured speed minus the curve, km/s) is found
in each. Random scatter averages out within a range, so a large average miss
means the curve has the wrong shape there, not just noisy points.
Inputs: r_kpc, distances from the centre (kpc); v, measured speeds (km/s);
v_model, the curve's speeds at the same distances (km/s).
Returns (miss, r_from, r_to): the largest average miss (km/s; positive when
the dots sit above the curve) and the range of distances (kpc) where it is.
'''
def largest_range_miss(r_kpc, v, v_model, n_ranges=8):
    #range edges chosen so each range holds the same number of points.
    edges = np.quantile(r_kpc, np.linspace(0, 1, n_ranges + 1))
    misses = []
    for r_from, r_to in zip(edges[:-1], edges[1:]):
        in_range = (r_kpc >= r_from) & (r_kpc <= r_to)
        misses.append((np.mean(v[in_range] - v_model[in_range]), r_from, r_to))
    #the range whose average miss is largest, above or below the curve.
    miss, r_from, r_to = max(misses, key=lambda m: abs(m[0]))
    return float(miss), float(r_from), float(r_to)


'''
Describe one result of largest_range_miss in a sentence.
Inputs: name, which curve; miss, r_from, r_to from largest_range_miss.
Returns the sentence (text).
'''
def describe_miss(name, miss, r_from, r_to):
    side = "above" if miss > 0 else "below"
    return (f"{name}: its largest miss is between {r_from:.1f} and {r_to:.1f} kpc, "
            f"where the dots sit on average {abs(miss):.0f} km/s {side} it.")


'''
Mark a galaxy whose rotation curve does not fit (the first question answered
"no"). Then the galaxy's angle or the speed measurements are probably off, so
there is no dark-matter answer. What helps find the cause is described: the
fitted tilt next to the catalog's, the fitted centre and direction, and where
the curve misses.
Input: row, the results up to the rotation curve (main.run keeps them in
row["after_rotation"]).
Returns a copy of row with its status, conclusion and findings["What may be
wrong"] set.
'''
def rotation_does_not_fit(row):
    row = dict(row, findings=dict(row["findings"]))
    row["status"] = "rotation curve does not fit"
    row["conclusion"] = ("No dark-matter answer: the rotation curve does not fit, so the "
                         "galaxy's angle or our speed measurements are probably off. "
                         "Saved to help improve the galaxy selection and the measurements.")
    row["findings"]["What may be wrong"] = f"""
        - Tilt: the fit found {row['inclination']:.0f}°; the catalog's estimate from
          the galaxy's oval shape is {row['inclination_guess']:.0f}°.
        - Centre: {row['x0']:+.1f}, {row['y0']:+.1f} spaxels from the middle of the
          map; position angle (direction of the disk's long axis) {row['PA']:.0f}°.
        - {describe_miss("Spinning-disk curve", row['rotation_fit_miss'],
                         row['rotation_fit_miss_from_kpc'], row['rotation_fit_miss_to_kpc'])}
        """
    return row


'''
Mark a galaxy whose stars-plus-halo model does not follow the rotation curve
(the second question answered "no"). There is no dark-matter answer; the
galaxy is a case for building a better mass model. Where each model misses,
and the fitted halo numbers, are described.
Input: row, the full results of main.run.
Returns a copy of row with its status, conclusion and findings["What may be
wrong"] set.
'''
def halo_does_not_fit(row):
    row = dict(row, findings=dict(row["findings"]))
    row["status"] = "halo model does not fit"
    row["conclusion"] = ("No dark-matter answer: the stars-plus-halo model does not follow "
                         "the rotation curve. Saved as a case for building a better mass model.")
    row["findings"]["What may be wrong"] = f"""
        - {describe_miss("Stars-plus-halo curve", row['halo_fit_miss'],
                         row['halo_fit_miss_from_kpc'], row['halo_fit_miss_to_kpc'])}
        - {describe_miss("Stars-only curve", row['stars_fit_miss'],
                         row['stars_fit_miss_from_kpc'], row['stars_fit_miss_to_kpc'])}
        - Fitted halo: central density {row['halo_rho0']:.2g} ± {row['halo_rho0_err']:.1g}
          Suns per cubic parsec, core radius {row['halo_r_c']:.2g} ±
          {row['halo_r_c_err']:.1g} kpc.
        """
    return row


'''
Short answer to "does this galaxy need dark matter?", from the data: does
stars plus a dark-matter halo fit the rotation curve better than stars alone?
Uses the BIC difference (BIC of disk only minus BIC of disk + halo; positive
favours the halo). BIC is chi-squared plus a penalty for each extra parameter,
so the halo only wins if it improves the fit by more than its two extra
parameters (rho0, r_c) would by chance. Strength levels are the standard ones:
above 10 very strong, 6-10 strong, 2-6 positive, -2 to 2 no preference.
fit is the dict from disk_vs_halo.fit_models; flags is the list of warning
signs (automatic checks and the by-eye questions). With any warning sign the
fits may not describe the data, so there is no reliable answer; the BIC result
is then only reported as what it would mean taken at face value.
Returns a string.
'''
def conclusion(fit, flags=()):
    dbic = fit["delta_bic"]

    #CHANGE: a warning sign means the fits may not describe the data, so the
    #BIC comparison between them is not a reliable answer.
    if flags:
        favoured = "stars plus a dark-matter halo" if dbic >= 0 else "the stars alone"
        return ("No reliable answer for this galaxy: there are warning signs that the "
                "fits do not describe the data (listed under \"Can the fits be "
                f"trusted?\"). Taken at face value, the BIC difference of {dbic:.0f} "
                f"would favour {favoured}.")
    #CHANGE: each answer says how strongly the data support a halo (evidence
    #for or against the idea), not a yes/no verdict.
    if dbic > 10:
        return ("The data strongly support a dark-matter halo. The stars alone "
                "cannot explain how fast this galaxy's gas orbits; adding a halo "
                "(pseudo-isothermal model) fits far better.")
    if dbic > 6:
        return ("The data support a dark-matter halo. Adding a halo "
                "(pseudo-isothermal model) fits clearly better than the stars alone.")
    if dbic > 2:
        return ("The data weakly support a dark-matter halo. Adding a halo "
                "(pseudo-isothermal model) fits only a little better than the stars alone.")
    if dbic >= -2:
        return ("The data cannot tell. The stars alone and stars plus a dark-matter "
                "halo (pseudo-isothermal model) fit about equally well.")
    return ("The data do not support a dark-matter halo. The stars alone match the "
            "rotation, and adding a halo (pseudo-isothermal model) improves the fit "
            "too little to justify it.")


'''
Explain how the answer from conclusion() was decided, with this galaxy's BIC
difference. Returns text in the paragraph layout used by explain/to_markdown.
'''
def how_decided(fit):
    return f"""
        Decided with the BIC, which compares how well the two models fit while
        penalising the halo model for its two extra adjustable numbers. Here the
        difference is {fit['delta_bic']:.0f} in favour of the
        {'halo' if fit['delta_bic'] >= 0 else 'stars-alone'} model; above 10
        counts as strong evidence.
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
        #CHANGE: says what reduced chi-squared means.
        flags.append(f"the halo model's reduced chi-squared is {chi2_red:.2f}, outside "
                     f"the range {CHI2_RED_LOW} to {CHI2_RED_HIGH} expected when a model "
                     "matches the data (reduced chi-squared is the average squared miss "
                     "in units of the measurement error, so about 1 means the curve "
                     "misses the points by about their error bars)")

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

    #rank the blue, tilted disks with no data-quality warnings.
    #CHANGE: read the FITS catalog instead of the CSV.
    drpall = load_catalog()
    candidates = rotation_candidates(drpall)
    #the cuts (in select_galaxies and rotation_candidates): blue, stellar mass
    #10^9.5 to 10^11 Suns, axis ratio b/a 0.35 to 0.85, no data-quality warnings.
    #the ranking is a simple rule (IFU size, then b/a near 0.5), not a judgment
    #of which galaxy is best, so the message only names the next one.

    #skip galaxies that are already in the results file.
    #CHANGE: also skip galaxies already downloaded, so the pick is a new galaxy.
    done = load_done() | set(velocity_map.downloaded_galaxies())
    plateifu = next_galaxy(candidates, done)
    print(f"New galaxy: {plateifu}, a gas-rich, tilted disk from the MaNGA catalog.")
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
cubes in cubes/ (including unfinished .part downloads) and figures in galaxies/.
'''
def other_galaxy_files():
    files = []
    for path in sorted(velocity_map.CUBE_DIR.glob("manga-*-LOGCUBE.fits*")):
        if not path.name.startswith(f"manga-{FIRST_GALAXY}-"):
            files.append(path)
    #CHANGE: figures are in each galaxy's folder. kept results (result.csv
    #and the summary image) are not deleted.
    for path in sorted(velocity_map.GALAXY_DIR.glob("*/*.png")):
        if path.parent.name != FIRST_GALAXY and not path.name.startswith("summary_"):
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
folder if nothing else is left in it. A kept result (result.csv and its
summary image) is not deleted.
'''
def delete_figures(plateifu):
    #CHANGE: the summary image belongs to a kept result, so it is not deleted
    #(discarding a re-run of a kept galaxy used to delete it).
    for path in (velocity_map.GALAXY_DIR / plateifu).glob("*.png"):
        if not path.name.startswith("summary_"):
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
        Does a galaxy need dark matter? This program measures how fast the gas in
        a MaNGA galaxy orbits at each distance from the centre, and tests whether
        the gravity of the galaxy's stars alone can explain those speeds. If the
        gas orbits faster than the stars can account for, that is evidence that
        something unseen is adding gravity. A dark-matter halo, a large cloud of invisible mass
        surrounding the galaxy, is one plausible explanation, so the program also
        tests whether stars plus a halo match the measured speeds.

        Not every galaxy fits these simple models. When the fitted curves do not
        follow the measured speeds, the result can still be kept: it is saved
        marked as not matching, together with where and by how much the curves
        miss, so these galaxies can be analyzed further and used to build a
        better model.
        """,
    "galaxy": """
        The catalog gives the galaxy's distance (from its redshift), the total
        mass of its stars (from how much light they give off), and how tilted its
        disk is (from how oval it looks).
        """,
    "gas": """
        Hydrogen gas glows at one exact wavelength, called H-alpha. Gas moving
        toward us shifts that glow slightly bluer and gas moving away shifts it
        redder (the Doppler effect). MaNGA records a separate spectrum for each
        small square of sky, called a spaxel (0.5 arcseconds across). Measuring the
        shift in every spaxel gives a map of how fast the gas is moving toward or
        away from us.
        """,
    "disk": """
        We only see the part of each orbit that points toward or away from us.
        Fitting a tilted, spinning disk to the map tells us how tilted the disk
        is, so we can undo that and get the true orbital speed at each distance
        from the centre. Speed against distance is the rotation curve.
        """,
    "halo": """
        If the stars were the only mass, the orbital speed would drop off past the
        bright inner disk, because there is little extra mass farther out. If the
        speed stays high instead, that points to unseen mass farther out. We fit two models to
        the rotation curve, stars alone (their mass fixed by the catalog) and
        stars plus a dark-matter halo, and see which matches.

        The stars are modelled as a thin exponential disk: a flat disk whose
        density fades exponentially with distance from the centre. The dark
        matter is modelled as a pseudo-isothermal halo: a sphere with a nearly
        constant density in its centre (the core) that falls off as one over
        distance squared farther out: rho(r) = rho0 / (1 + (r / r_c)^2), where r
        is the distance from the centre, rho0 is the central density, and r_c is
        the core radius. The fit adjusts rho0 and r_c.
        """,
    "checks": """
        The program also looks for signs that a fit is unreliable, such as a
        fitted value stuck at the edge of its allowed range, or an uncertainty
        larger than the value itself.

        It also finds where each fitted curve misses the dots the most, on
        average over a range of distances. Random scatter averages out over a
        range, so a large average miss means the model has the wrong shape
        there. These numbers are saved with each result, so galaxies our models
        describe well can be told apart from ones that need a better model.
        """,
}

#what each figure shows (printed under it in the terminal, shown with it in the browser).
CAPTION = {
    "reconstructed_image": """
        Each spaxel's light, averaged over all wavelengths. The
        bright centre is the dense core of stars; the fainter oval around it is
        the disk, and its oval shape shows the disk is tilted.
        """,
    "halpha_spectrum": """
        The light from the spaxel with the strongest H-alpha, at each wavelength
        (the shaded band is shown enlarged in the lower panel). The spikes
        are light from glowing gas: H-alpha from hydrogen, with a nitrogen line
        ([N II]) on each side. The dashed lines mark where each spike would be
        if the gas moved at the speed the program measured, so spikes sitting
        on their lines mean the speed measurement worked.
        """,
    "velocity_map": """
        Red is gas moving away from us and blue is gas moving toward us; grey
        spaxels have H-alpha too weak to measure. One side of the disk moving away
        and the other toward us is the pattern of a spinning disk. The program fits
        this pattern to find the disk's centre and tilt.
        """,
    "rotation_curve": """
        Each dot is the orbital speed in one spaxel. The black curve is the fitted
        spinning disk, V_max tanh(r/h): the speed rises over a distance h from the
        centre and levels off at a top speed V_max.
        """,
    "disk_vs_halo": """
        The red curve is the orbital speed the stars' gravity alone would give
        at each distance. Where the measured speeds (dots) are above it, the
        stars do not have enough mass, and the blue curve shows how a halo's
        extra gravity can make up the difference.
        """,
}

#CHANGE: one yes/no question at each of the two fits, asked under its plot
#before anything says how good the fit is. a "no" stops the analysis there.
QUESTION = {
    "rotation": """
        Does the black curve follow the dots at every distance? If not, the
        galaxy's angle or our speed measurements are probably off, and the
        analysis stops here.
        """,
    "halo": """
        Does the blue curve (stars plus a dark-matter halo) follow the dots at
        every distance? If not, this model does not describe the galaxy, and
        there is no dark-matter answer.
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
Make one image with all of a galaxy's figures, to keep with its saved result:
the data figures (galaxy, spectrum, velocity map) in the top row and the fits
(rotation curve, stars vs. halo) in the bottom row, with title (the galaxy ID
and the answer) across the top. A skipped galaxy has fewer figures; only the
ones that exist are used. Saved as galaxies/<plateifu>/summary_<plateifu>.png.
Returns its path, or None if the galaxy has no figures.
'''
def make_summary(plateifu, title):
    folder = velocity_map.GALAXY_DIR / plateifu
    rows = [["reconstructed_image", "halpha_spectrum", "velocity_map"],
            ["rotation_curve", "disk_vs_halo"]]
    rows = [[plt.imread(folder / f"{name}_{plateifu}.png") for name in row
             if (folder / f"{name}_{plateifu}.png").exists()] for row in rows]
    rows = [row for row in rows if row]
    if not rows:
        return None

    #every row is the same width; a row's height follows the shape of its
    #figures, so nothing is stretched.
    width = 18
    ratios = [[image.shape[1] / image.shape[0] for image in row] for row in rows]
    heights = [width / sum(row_ratios) for row_ratios in ratios]
    title_height = 1.0
    fig = plt.figure(figsize=(width, sum(heights) + title_height))

    #CHANGE: the title gets its own strip above the figures, so it does not
    #cover them.
    subfigs = fig.subfigures(len(rows) + 1, 1, height_ratios=[title_height] + heights)
    subfigs[0].text(0.5, 0.5, textwrap.fill(title, 110), ha="center", va="center",
                    fontsize=15, fontweight="bold")
    for subfig, images, row_ratios in zip(subfigs[1:], rows, ratios):
        axes = subfig.subplots(1, len(images), squeeze=False,
                               gridspec_kw={"width_ratios": row_ratios})[0]
        for ax, image in zip(axes, images):
            ax.imshow(image)
            ax.axis("off")
        subfig.subplots_adjust(left=0, right=1, bottom=0, top=1, wspace=0.02)

    path = folder / f"summary_{plateifu}.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


'''
Open one combined image (from combine_figures) in a window, print what each
panel shows, and, for the two fit images, ask its QUESTION.
The window stays open while the program continues, so it can still be looked
at later in the run; all windows are closed after the last question.
Returns a list of flags: one if the person answered "no" (the fit does not fit).
title: "data", "rotation", "halo" or "fits"; names: the panels in it, left to right.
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

    #CHANGE: a yes/no question for each of the two fit images.
    flags = []
    if title in QUESTION:
        print("")
        explain(QUESTION[title])
        while True:
            answer = input("   [y/n]: ").strip().lower()
            if answer in ("y", "yes", "n", "no"):
                break
            print("   Please type y or n.")
        if answer.startswith("n"):
            flags.append({"rotation": "the rotation curve does not fit (judged by eye)",
                          "halo": "the halo model does not fit (judged by eye)"}[title])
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
    found("The galaxy", f"""
        About {distance_mly:,.0f} million light-years away, with stars weighing about
        {stars / 1e9:,.0f} billion Suns, and a disk tilted about
        {np.degrees(np.arccos(ba)):.0f}° from face-on.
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
            Gas speeds measured in {len(v)} of the {v_map.size} spaxels, from
            {-np.min(v):.0f} km/s toward us to {np.max(v):.0f} km/s away from us.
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
    found("The rotation curve", f"""
        The fit finds the disk tilted {inc:.0f}° (the catalog's estimate from the
        galaxy's oval shape was {row['inclination_guess']:.0f}°), with gas orbiting
        at up to {v_top:.0f} km/s.
        That gives {len(r)} speed measurements out to {r_kpc.max():.0f} kpc from the
        centre.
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

    #CHANGE: where the spinning-disk curve misses the dots the most (saved, to
    #help find the cause if the rotation curve does not fit).
    v_spin_curve = vf.rotation_curve(r, best_par[4:6])
    rotation_miss = largest_range_miss(r_kpc, v_rot, v_spin_curve)
    row.update(rotation_fit_miss=rotation_miss[0], rotation_fit_miss_from_kpc=rotation_miss[1],
               rotation_fit_miss_to_kpc=rotation_miss[2])

    #CHANGE: first question: does the rotation curve fit? a "no" stops here.
    #the results so far are kept, so the browser can stop here too after
    #running every step.
    row["after_rotation"] = dict(row, findings=dict(findings))
    if show_combined("rotation", ["rotation_curve"], plateifu, review):
        row = rotation_does_not_fit(row["after_rotation"])
        row["flags"] = ";".join(review_flags + ["the rotation curve does not fit (judged by eye)"])
        heading("What may be wrong", say)
        explain(row["findings"]["What may be wrong"], say)
        heading("Answer", say)
        explain(row["conclusion"], say)
        return row

    # ---------- stars alone, or stars plus dark matter ----------

    heading("Stars alone, or stars plus dark matter?", say)
    explain(EXPLAIN["halo"], say)
    fit = disk_vs_halo.fit_models(r_kpc, v_rot, v_rot_err, stellar_mass)
    disk_vs_halo.plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu)

    #the speed the stars would give at the last point (the stars' part of the
    #halo model), compared with the measured speeds there.
    r_last = np.array([fit["r_outer_kpc"]])
    v_stars_last = disk_vs_halo.v_disk(r_last, fit["halo_R_d"], fit["stellar_mass"])[0]

    #CHANGE: the measured speed near the edge is the average of the outermost
    #10% of the points (it used to be the halo model's speed, worded as measured).
    outer = r_kpc >= np.quantile(r_kpc, 0.9)
    v_measured_outer = float(np.mean(v_rot[outer]))

    #CHANGE: where each model's curve misses the dots the most (saved, to help
    #build a better mass model if the halo model does not fit).
    v_halo_curve = disk_vs_halo.v_total(r_kpc, fit["halo_R_d"], fit["halo_rho0"],
                                        fit["halo_r_c"], fit["stellar_mass"])
    v_stars_curve = disk_vs_halo.v_disk(r_kpc, fit["disk_R_d"], fit["stellar_mass"])
    halo_miss = largest_range_miss(r_kpc, v_rot, v_halo_curve)
    stars_miss = largest_range_miss(r_kpc, v_rot, v_stars_curve)
    row.update(halo_fit_miss=halo_miss[0], halo_fit_miss_from_kpc=halo_miss[1],
               halo_fit_miss_to_kpc=halo_miss[2], stars_fit_miss=stars_miss[0],
               stars_fit_miss_from_kpc=stars_miss[1], stars_fit_miss_to_kpc=stars_miss[2])

    #CHANGE: second question: does the stars-plus-halo model fit? asked before
    #anything says how good the fits are.
    halo_no = show_combined("halo", ["disk_vs_halo"], plateifu, review)
    found("Stars alone, or stars plus dark matter?", f"""
        - Near the edge of the measurements ({fit['r_outer_kpc']:.0f} kpc from the
          centre), the stars alone would keep gas orbiting at {v_stars_last:.0f}
          km/s, but the measured speeds there average about {v_measured_outer:.0f}
          km/s.
        - Stars alone: reduced chi-squared {fit['disk_chi2_red']:.1f} (on average
          {np.sqrt(fit['disk_chi2_red']):.1f} times the measurement error away from
          each point).
        - Stars plus a halo: reduced chi-squared {fit['halo_chi2_red']:.1f} (on
          average {np.sqrt(fit['halo_chi2_red']):.1f} times the measurement error
          away). A reduced chi-squared near 1 means a model matches the data to
          within the error bars.
        """)

    #the alternative solutions are arrays, not single numbers, so they are
    #left out of the results row (their count is kept).
    fit.pop("similar_solutions")
    row.update(fit)

    #a "no" stops here: no dark-matter answer.
    if halo_no:
        row = halo_does_not_fit(row)
        row["flags"] = ";".join(review_flags + halo_no)
        heading("What may be wrong", say)
        explain(row["findings"]["What may be wrong"], say)
        heading("Answer", say)
        explain(row["conclusion"], say)
        return row

    # ---------- check the fits ----------

    heading("Can the fits be trusted?", say)
    explain(EXPLAIN["checks"], say)
    flags = review_flags + check_fit(fit)
    misses = ("- " + describe_miss("Spinning-disk curve", *rotation_miss) + "\n"
              "- " + describe_miss("Stars-plus-halo curve", *halo_miss) + "\n\n")
    if flags:
        found("Can the fits be trusted?", misses +
              "Warning signs found, so this result needs a closer look:\n\n" +
              "\n".join(f"- {flag}" for flag in flags))
    else:
        found("Can the fits be trusted?", misses + "No warning signs.")
    row.update(status="needs review" if flags else "ok", flags=";".join(flags))

    #a direct answer, then how it was decided; the answer is saved in the row.
    row["conclusion"] = conclusion(fit, flags)
    heading("Answer", say)
    explain(row["conclusion"], say)
    #how the BIC decides is only explained when the answer rests on it
    #(with warning signs, the answer already gives the BIC difference).
    if not flags:
        say("")
        explain(how_decided(fit), say)
    return row

if __name__ == "__main__":

    #use the galaxy given on the command line first, if there is one.
    plateifu = sys.argv[1] if len(sys.argv) > 1 else None

    #CHANGE: after each galaxy, offer to analyze another one, so several can
    #be done in one session.
    while True:

        #ask which galaxy to run (a downloaded one, or a new one from the catalog).
        if plateifu is None:
            plateifu = choose_galaxy()
        if plateifu is None:
            print("No galaxies left to analyze.")
            break

        #run the pipeline; record failures instead of crashing silently.
        try:
            row = run(plateifu)
        except Exception as err:
            row = {"plateifu": plateifu, "date": date.today().isoformat(),
                   "status": "error", "flags": "", "notes": repr(err)}

        #the results were already described in words during the run, so the
        #row is not printed; only an error is reported.
        if row["status"] == "error":
            print(f"\nThe analysis stopped with an error: {row['notes']}")

        #ask whether to keep the results (saved only if kept).
        plt.close("all")
        ask_keep_or_discard(row)

        #another galaxy? "y" goes back to the menu (which also lists this one).
        answer = input("\nAnalyze another galaxy? [y/n]: ").strip().lower()
        if answer not in ("y", "yes"):
            break
        plateifu = None
