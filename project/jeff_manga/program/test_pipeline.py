"""
Test the whole program:
    1. choose a downloaded galaxy, or find a new one (its cube is downloaded
       from the SDSS archive into cubes/, about 100-200 MB)
    2. run the pipeline on it
    3. print the results and show the figures
    4. keep or discard the results

Run (from any folder):
    python test_pipeline.py

Close the figure window to continue to the keep/discard question.
"""

#do not write __pycache__ folders: they would only clutter this folder.
import sys
sys.dont_write_bytecode = True

import matplotlib.pyplot as plt

import manga_analysis
import velocity_map


'''
Show the figures the pipeline saved for one galaxy, all in one window.
'''
def show_galaxy_figures(plateifu):
    names = ["reconstructed_image", "halpha_spectrum", "velocity_map",
             "rotation_curve", "disk_vs_halo"]
    fig, axes = plt.subplots(2, 3, figsize=(16, 9))
    for ax in axes.flat:
        ax.axis("off")
    for ax, name in zip(axes.flat, names):
        path = velocity_map.figure_path(name, plateifu)
        if path.exists():
            ax.imshow(plt.imread(path))
            ax.set_title(name)
        else:
            ax.set_title(f"{name}: not made")
    fig.suptitle(f"Pipeline figures: {plateifu}")
    fig.tight_layout()
    plt.show()


#results for the starter galaxy 8138-9101 found with hand-chosen starting
#guesses (the fixed guesses from notebook 3), with the current pipeline
#(centroid velocities, 10 km/s error floor). value and allowed difference.
REFERENCE_GALAXY = "8138-9101"
REFERENCE = {
    "x0": (0.05, 0.1),             #pixels
    "y0": (-0.08, 0.1),            #pixels
    "PA": (321.66, 0.5),           #deg
    "inclination": (43.07, 0.5),   #deg
    "n_points": (481, 0),
    "halo_R_d": (6.21, 0.1),       #kpc
    "halo_rho0": (0.684, 0.01),    #solar masses / pc^3
    "halo_r_c": (1.22, 0.02),      #kpc
    "v_halo_outer": (220.2, 1.0),  #km/s
}


'''
Run the starter galaxy with the automatic starting guesses and compare each
result with the hand-chosen reference. Any difference beyond the allowed
amount means the automation is not finding the known answer.
The figure reviews are skipped here so the comparison runs on its own.
'''
def run_reference_check():
    print(f"\n===== Reference check: {REFERENCE_GALAXY} =====")

    #skip the y/n figure questions for this check (they are part of the main run).
    review = manga_analysis.review_figure
    manga_analysis.review_figure = lambda *args, **kwargs: None
    try:
        row = manga_analysis.run(REFERENCE_GALAXY)
    finally:
        manga_analysis.review_figure = review

    #compare each value with the reference.
    print(f"\n{'quantity':14s} {'reference':>10s} {'automated':>10s} {'difference':>11s}")
    failed = 0
    for key, (value, allowed) in REFERENCE.items():
        diff = row[key] - value
        ok = abs(diff) <= allowed
        failed += not ok
        print(f"{key:14s} {value:10.3f} {row[key]:10.3f} {diff:11.3f}  {'PASS' if ok else 'FAIL'}")
    print(f"status: {row['status']}  (expected ok)")
    print("Reference check passed." if failed == 0 and row["status"] == "ok"
          else f"Reference check FAILED: {failed} value(s) differ from the known answer.")

    #the check's figures are not a result: delete them. if this galaxy's result
    #was kept, its folder keeps only result.csv and its summary image.
    #CHANGE: a kept galaxy's folder no longer collects the check's figures.
    if REFERENCE_GALAXY not in manga_analysis.load_done():
        manga_analysis.delete_figures(REFERENCE_GALAXY)
    else:
        folder = manga_analysis.velocity_map.GALAXY_DIR / REFERENCE_GALAXY
        for path in folder.glob("*.png"):
            if not path.name.startswith("summary_"):
                path.unlink()


'''
Stages 1 and 2: choose a galaxy (downloaded or new), then run the pipeline.
'''
def run_select_download_analyze():

    # ---------- 1. choose ----------
    plateifu = manga_analysis.choose_galaxy()
    if plateifu is None:
        print("No new galaxies left in the catalog.")
        return
    print(f"Selected: {plateifu}")

    # ---------- 2. download (if new) and analyze ----------
    #manga_analysis.run downloads the cube first if it is not in cubes/, then runs every step.
    row = manga_analysis.run(plateifu)
    print(f"Cube used: {velocity_map.cube_file(plateifu)}")

    # ---------- 3. results ----------
    print("\nResults:")
    for key, value in row.items():
        print(f"  {key}: {value}")

    #the run already showed the figures as two combined images (checks, results).
    # show_galaxy_figures(plateifu)

    # ---------- 4. keep or discard ----------
    #ask whether to keep (save to manga_analysis.RESULTS_FILE) or discard the results.
    manga_analysis.ask_keep_or_discard(row)


if __name__ == "__main__":

    #comment out a line to skip that stage.
    run_reference_check()
    run_select_download_analyze()

    # TODO (stage 3): conclusions, results file, per-galaxy folders.
    # TODO (stage 4): user interface.
