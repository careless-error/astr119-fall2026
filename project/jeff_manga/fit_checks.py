"""Checks that decide whether a galaxy or a fit can be trusted.

New file, still to be written. Each function returns a list of flag
strings; an empty list means "ok".
"""


'''
Checks before fitting: is there enough data and a clear rotation gradient?
'''
def screen_velocity_map(x, y, v, ve):
    # TODO:
    #   1. flag if too few valid spaxels
    #   2. flag if the velocity range is small compared with typical ve
    raise NotImplementedError


'''
Checks before the disk/halo fit: enough points, enough radial range?
'''
def screen_rotation_curve(r, v_rot, v_rot_err):
    # TODO:
    #   1. flag if too few points or the curve never turns over
    raise NotImplementedError


'''
Checks after the disk/halo fit.
'''
def check_fit(fit):
    # TODO:
    #   1. parameter stuck at a bound
    #   2. relative error > 100% (from the covariance diagonal)
    #   3. reduced chi-squared far from 1
    #   4. different starting guesses disagree
    raise NotImplementedError
