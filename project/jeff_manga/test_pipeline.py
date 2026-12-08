"""
Test the whole program:
    1. choose a downloaded galaxy, or find a new one (its cube is downloaded
       from the SDSS archive into jeff_manga/cubes, about 100-200 MB)
    2. run the pipeline on it
    3. print the results and show the figures
    4. keep or discard the results

Run from the jeff_manga folder:
    python test_pipeline.py

Close the figure window to continue to the keep/discard question.
"""

import matplotlib.pyplot as plt

import main
import velocity_map


'''
Show the figures the pipeline saved for one galaxy, all in one window.
'''
def show_galaxy_figures(plateifu):
    names = ["sdss_image", "reconstructed_image", "halpha_spectrum",
             "velocity_map", "rotation_curve", "disk_vs_halo"]
    fig, axes = plt.subplots(2, 3, figsize=(16, 9))
    for ax in axes.flat:
        ax.axis("off")
    for ax, name in zip(axes.flat, names):
        path = velocity_map.FIG_DIR / f"{name}_{plateifu}.png"
        if path.exists():
            ax.imshow(plt.imread(path))
            ax.set_title(name)
        else:
            ax.set_title(f"{name}: not made")
    fig.suptitle(f"Pipeline figures: {plateifu}")
    fig.tight_layout()
    plt.show()


'''
Stages 1 and 2: choose a galaxy (downloaded or new), then run the pipeline.
'''
def run_select_download_analyze():

    # ---------- 1. choose ----------
    plateifu = main.choose_galaxy()
    if plateifu is None:
        print("No new galaxies left in the catalog.")
        return
    print(f"Selected: {plateifu}")

    # ---------- 2. download (if new) and analyze ----------
    #main.run downloads the cube first if it is not in cubes/, then runs every step.
    row = main.run(plateifu)
    print(f"Cube used: {velocity_map.cube_file(plateifu)}")

    # ---------- 3. results ----------
    print("\nResults:")
    for key, value in row.items():
        print(f"  {key}: {value}")

    show_galaxy_figures(plateifu)

    # ---------- 4. keep or discard ----------
    #ask whether to keep (save to main.RESULTS_FILE) or discard the results.
    main.ask_keep_or_discard(row)


if __name__ == "__main__":

    #comment out a line to skip that stage.
    run_select_download_analyze()

    # TODO (stage 3): conclusions, results file, per-galaxy folders.
    # TODO (stage 4): user interface.
