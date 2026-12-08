"""
Test the whole program on a new galaxy:
    1. select a galaxy whose data cube is not on disk yet
    2. download its cube from the SDSS archive
    3. run the pipeline on the new cube
    4. print the results and show the figures

Run from the jeff_manga folder:
    python test_pipeline.py

Each run downloads one new cube (about 100-200 MB) into jeff_manga/cubes.
Close the figure window to finish.
"""

import matplotlib.pyplot as plt

import main
import velocity_map


'''
Show the figures the pipeline saved for one galaxy, all in one window.
'''
def show_galaxy_figures(plateifu):
    names = ["reconstructed_image", "velocity_map", "halpha_spectrum",
             "rotation_curve", "disk_vs_halo"]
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
Stages 1 and 2: select a new galaxy, download it, and run the pipeline.
'''
def run_select_download_analyze():

    # ---------- 1. select ----------
    candidates = main.rotation_candidates(main.load_catalog())
    print(f"{len(candidates)} candidates. Top 5:")
    print(candidates[["plateifu", "nsa_z", "nsa_elpetro_ba", "ifudesignsize"]]
          .head(5).to_string(index=False))

    #treat galaxies whose cube is already on disk as done, so a new one is picked.
    # TODO (stage 3): use main.load_done() once the results file exists.
    done = {plateifu for plateifu in candidates["plateifu"]
            if velocity_map.cube_file(plateifu).exists()}
    plateifu = main.next_galaxy(candidates, done)
    print(f"\nAlready on disk: {sorted(done)}")
    print(f"Selected: {plateifu}")

    # ---------- 2 and 3. download and analyze ----------
    #main.run downloads the cube first, then runs every step.
    row = main.run(plateifu)
    print(f"Cube saved: {velocity_map.cube_file(plateifu)}")

    # ---------- 4. results ----------
    print("\nResults:")
    for key, value in row.items():
        print(f"  {key}: {value}")

    show_galaxy_figures(plateifu)

    #ask whether to keep (save to main.RESULTS_FILE) or discard the results.
    main.ask_keep_or_discard(row)


if __name__ == "__main__":

    #comment out a line to skip that stage.
    run_select_download_analyze()

    # TODO (stage 3): conclusions, results file, per-galaxy folders.
    # TODO (stage 4): user interface.
