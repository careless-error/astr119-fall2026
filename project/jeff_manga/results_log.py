"""Keep track of finished galaxies so the pipeline does not pick one twice.

New file: the new pieces from the plan, still to be written.
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS_FILE = HERE / "data" / "results.csv"


'''
Return the set of plateifu values already in RESULTS_FILE.
'''
def load_done():
    # TODO:
    #   1. if RESULTS_FILE does not exist, return an empty set
    #   2. otherwise read it and return the plateifu column as a set
    raise NotImplementedError


'''
Return the first plateifu in candidates (already ranked by
rotation_candidates) that is not in done and has a cube on disk.
'''
def next_galaxy(candidates, done):
    # TODO:
    #   1. loop over candidates['plateifu'] in order
    #   2. skip IDs in done, and IDs whose cube file is missing
    #      (velocity_map.cube_file(plateifu).exists())
    #   3. return the first one left, or None if none are left
    raise NotImplementedError


'''
Append one dict (plateifu, status, parameters, chi2, flags, notes) to RESULTS_FILE.
'''
def save_result(row):
    # TODO:
    #   1. append, don't overwrite: write the header only if the file is new
    #   2. save skipped galaxies too, with the reason in 'notes'
    raise NotImplementedError
