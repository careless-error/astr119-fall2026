"""
Run the MaNGA rotation-curve pipeline on one galaxy.

Usage (from any folder):
    python main.py             #pick the next unfinished candidate
    python main.py 8138-9101   #run a specific galaxy

Steps:
    1. pick a galaxy        (galaxy_select, results_log)
    2. velocity map         (velocity_map      <- notebook 1)
    3. velocity-field fit   (base_curve        <- notebook 2)
    4. disk vs disk + halo  (disk_vs_halo      <- notebook 3)
    5. check, then save     (fit_checks, results_log)
"""

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import velocity_map
import base_curve
import disk_vs_halo
import fit_checks
import results_log
from galaxy_select import rotation_candidates

HERE = Path(__file__).resolve().parent

#the CSV version of the catalog, used by galaxy_select (lowercase column names).
#CHANGE: same path as in galaxy_select.py's __main__ block.
CATALOG_CSV = HERE.parents[1] / "module-5" / "drpall-v3_1_1.csv"


def pick_galaxy():
    """Return the next plateifu to analyze, or None if there are none left."""

    #rank the blue, tilted disks with good data, best first.
    drpall = pd.read_csv(CATALOG_CSV)
    candidates = rotation_candidates(drpall)

    #skip galaxies that are already in the results file.
    done = results_log.load_done()
    return results_log.next_galaxy(candidates, done)


def run(plateifu):
    """Run every step on one galaxy and return one row for the results file."""

    #start the row that will be saved for this galaxy.
    row = {"plateifu": plateifu, "date": date.today().isoformat(),
           "status": "", "flags": "", "notes": ""}

    #read the redshift, stellar mass, and axis ratio from the catalog.
    z, mass_catalog, ba = velocity_map.catalog_values(plateifu)

    # ---------- notebook 1: velocity map ----------

    #load the cube and measure the H-alpha velocity in each spaxel.
    flux, ivar, wave = velocity_map.load_cube(plateifu)
    x, y, v, ve = velocity_map.measure_velocities(flux, ivar, wave, z)
    velocity_map.plot_velocity_map(v, ve, plateifu)

    #keep only spaxels with valid velocities, as 1-D arrays.
    x, y, v, ve = velocity_map.valid_spaxels(x, y, v, ve)

    #stop early if the map is not good enough to fit.
    flags = fit_checks.screen_velocity_map(x, y, v, ve)
    if flags:
        row.update(status="skipped", flags=";".join(flags))
        return row

    # ---------- notebook 2: velocity-field fit ----------

    #fit the disk geometry and extract speeds near the major axis.
    vf, best_par = base_curve.fit_velocity_field(x, y, v, ve, ba)
    r, v_rot, v_rot_err = base_curve.extract_rotation_curve(vf, best_par)
    base_curve.plot_rotation_curve(vf, best_par, r, v_rot, v_rot_err, plateifu)

    #save the geometry so it can be compared with the catalog later.
    row.update(dict(zip(vf.par_name, best_par)))

    #stop early if the rotation curve is not good enough to fit.
    flags = fit_checks.screen_rotation_curve(r, v_rot, v_rot_err)
    if flags:
        row.update(status="skipped", flags=";".join(flags))
        return row

    # ---------- notebook 3: disk vs disk + halo ----------

    #convert radii to kpc and the catalog mass to solar masses.
    r_kpc, stellar_mass = disk_vs_halo.to_physical_units(r, z, mass_catalog)

    #fit both models and plot them.
    fit = disk_vs_halo.fit_models(r_kpc, v_rot, v_rot_err, stellar_mass)
    disk_vs_halo.plot_models(r_kpc, v_rot, v_rot_err, fit, plateifu)

    # ---------- check the fit ----------

    #flag fits that need review by hand.
    #CHANGE: assumes fit_models returns a dict of numbers that can go in the row.
    flags = fit_checks.check_fit(fit)
    row.update(fit)
    row.update(status="needs review" if flags else "ok", flags=";".join(flags))
    return row


if __name__ == "__main__":

    #use the galaxy given on the command line, or pick the next one.
    if len(sys.argv) > 1:
        plateifu = sys.argv[1]
    else:
        plateifu = pick_galaxy()

    #stop if every candidate with a local cube is done.
    if plateifu is None:
        print("No galaxies left to analyze.")
        sys.exit()

    print(f"Analyzing {plateifu}")

    #run the pipeline; record failures instead of crashing silently.
    #CHANGE: an error is saved as status "error" so the galaxy isn't retried forever.
    #delete its row from results.csv to try again after fixing the problem.
    try:
        row = run(plateifu)
    except Exception as err:
        row = {"plateifu": plateifu, "date": date.today().isoformat(),
               "status": "error", "flags": "", "notes": repr(err)}

    #save the row and mark the galaxy as done.
    results_log.save_result(row)
    print(row)
