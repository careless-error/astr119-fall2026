"""
Tests for the MaNGA rotation-curve pipeline, grouped by project stage.

Run from any folder:
    python test_pipeline.py              #all tests, then show every plot
    python test_pipeline.py --online     #also test the SDSS archive and a real download
    python test_pipeline.py --no-plots   #tests and printed results only

Each test prints PASS or FAIL with what was measured. Most tests use made-up
data where the right answer is known, so a failure points at one piece of
the code. The pipeline test runs every step on 8138-9101 and compares with
the values checked in notebook 3, then prints the full results row and shows
the galaxy's figures.

To add a stage: write its tests and a run_stage_N function, and add one line
at the bottom. To skip a finished stage: comment out its line at the bottom.

Note: the pipeline test re-saves that galaxy's figures in figures/.
"""

import sys

import numpy as np
import matplotlib

#without plots, use a backend that never opens windows.
SHOW_PLOTS = "--no-plots" not in sys.argv
ONLINE = "--online" in sys.argv
if not SHOW_PLOTS:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt

import velocity_map
import disk_vs_halo
import main

#gravitational constant in kpc (km/s)^2 per solar mass (same as disk_vs_halo).
G = disk_vs_halo.G


# ========== physics: limiting cases with known answers ==========

'''
Far outside the disk, almost all of its mass is inside r, so the disk
should rotate like a point mass: v = sqrt(G M / r) (Keplerian).
'''
def test_disk_keplerian_limit():
    mass, R_d, r = 5e10, 3.0, 300.0   #solar masses, kpc, kpc (100 scale lengths)
    v_model = disk_vs_halo.v_disk(r, R_d, mass)
    v_kepler = np.sqrt(G * mass / r)
    assert abs(v_model / v_kepler - 1) < 0.01, f"v_disk {v_model:.2f}, Kepler {v_kepler:.2f} km/s"
    return f"v_disk {v_model:.2f} km/s vs Kepler {v_kepler:.2f} km/s at {r:.0f} kpc"


'''
Far outside its core, a pseudo-isothermal halo has a flat rotation curve:
v -> sqrt(4 pi G rho0 r_c^2).
'''
def test_halo_flat_limit():
    rho0, r_c = 0.05, 3.0                  #solar masses/pc^3, kpc
    v_far = disk_vs_halo.v_halo(3000.0, rho0, r_c)
    v_flat = np.sqrt(4 * np.pi * G * rho0 * 1e9 * r_c**2)
    assert abs(v_far / v_flat - 1) < 0.01, f"v_halo {v_far:.2f}, flat {v_flat:.2f} km/s"
    return f"v_halo {v_far:.2f} km/s vs flat limit {v_flat:.2f} km/s"


'''
Deep inside its core, the halo density is constant, so the halo rotates
like a solid body: v grows in proportion to r. Doubling r doubles v.
'''
def test_halo_solid_body_limit():
    rho0, r_c = 0.05, 3.0
    ratio = disk_vs_halo.v_halo(0.02, rho0, r_c) / disk_vs_halo.v_halo(0.01, rho0, r_c)
    assert abs(ratio - 2) < 0.01, f"ratio {ratio:.4f}"
    return f"v(2r) / v(r) = {ratio:.4f} (expect 2)"


'''
Speeds add in quadrature: v_total^2 = v_disk^2 + v_halo^2.
'''
def test_total_is_quadrature_sum():
    r = np.linspace(0.5, 20, 50)
    mass, R_d, rho0, r_c = 5e10, 3.0, 0.05, 3.0
    v_d = disk_vs_halo.v_disk(r, R_d, mass)
    v_h = disk_vs_halo.v_halo(r, rho0, r_c)
    v_t = disk_vs_halo.v_total(r, R_d, rho0, r_c, mass)
    worst = np.max(np.abs(v_t**2 - v_d**2 - v_h**2))
    assert worst < 1e-6, f"largest difference {worst:.2e} (km/s)^2"
    return f"largest difference {worst:.1e} (km/s)^2"


'''
Unit conversion: at z = 0.0532 (8138-9101), 1 arcsec is about 1.07 kpc,
so a radius of 2 pixels (1 arcsec) should be about 1.07 kpc. The catalog
mass is in solar masses / h^2, so dividing by h^2 (h = 0.677) raises it.
'''
def test_physical_units():
    r_kpc, mass = disk_vs_halo.to_physical_units(np.array([2.0]), 0.0532025, 1e10)
    assert abs(r_kpc[0] - 1.0715) < 0.001, f"r = {r_kpc[0]:.4f} kpc"
    assert abs(mass / 1e10 - 1 / 0.6766**2) < 0.01, f"mass ratio {mass / 1e10:.3f}"
    return f"2 pixels = {r_kpc[0]:.4f} kpc; mass x {mass / 1e10:.3f}"


# ========== velocity measurement on a made-up data cube ==========

'''
Build a small fake cube: flat background plus a Gaussian H-alpha line at a
known velocity in each spaxel, with MaNGA's log wavelength spacing.
Returns flux (masked), ivar, wave, z, and the true velocities (km/s).
'''
def fake_cube(true_v, z=0.05, line_sigma=1.5, noise=0.05, seed=1):
    rng = np.random.default_rng(seed)

    #MaNGA LOGCUBE wavelengths: log10 steps of 1e-4 from 3621.6 Å.
    wave = 10 ** (np.log10(3621.6) + 1e-4 * np.arange(4563))

    ny, nx = 1, len(true_v)
    flux = np.ones((len(wave), ny, nx))
    for i, v in enumerate(true_v):
        #observed line centre: rest wavelength, shifted by z and by v.
        centre = velocity_map.HALPHA * (1 + z) * (1 + v / velocity_map.C_KMS)
        flux[:, 0, i] += 20 * np.exp(-0.5 * ((wave - centre) / line_sigma) ** 2)

    #add noise, and give every pixel the matching inverse variance.
    flux += rng.normal(0, noise, flux.shape)
    ivar = np.full(flux.shape, 1 / noise**2)
    return np.ma.masked_array(flux, mask=False), ivar, wave, z


'''
measure_velocities should recover known velocities, including ones that
fall between wavelength bins (one bin is about 69 km/s).
'''
def test_measure_velocities_recovers_known_velocity():
    true_v = np.array([-200.0, -77.0, 0.0, 13.0, 35.0, 150.0, 260.0])
    flux, ivar, wave, z = fake_cube(true_v)
    _, _, v, ve = velocity_map.measure_velocities(flux, ivar, wave, z)
    error = v[0] - true_v
    worst = np.nanmax(np.abs(error))
    assert np.all(np.isfinite(v)), "some spaxels were rejected"
    assert worst < 10, f"errors (km/s): {np.round(error, 1)}"
    return f"largest error {worst:.1f} km/s over {len(true_v)} velocities; ve about {np.nanmedian(ve):.1f} km/s"


'''
The reported velocity error ve should match the real spread of the
measurements when the same line is measured with many noise patterns.
'''
def test_velocity_error_matches_scatter():
    true_v = np.full(200, 40.0)
    flux, ivar, wave, z = fake_cube(true_v, noise=1.0, seed=2)
    _, _, v, ve = velocity_map.measure_velocities(flux, ivar, wave, z)
    spread = np.nanstd(v[0])
    typical_ve = np.nanmedian(ve[0])
    ratio = spread / typical_ve
    assert 0.7 < ratio < 1.4, f"spread {spread:.2f}, ve {typical_ve:.2f} km/s"
    return f"actual spread {spread:.2f} km/s vs reported ve {typical_ve:.2f} km/s"


'''
A spaxel with no emission line (background and noise only) should be rejected.
'''
def test_no_line_is_rejected():
    flux, ivar, wave, z = fake_cube(np.array([0.0]))
    flux = np.ma.masked_array(np.ones_like(flux.data)
                              + np.random.default_rng(3).normal(0, 0.05, flux.shape), mask=False)
    _, _, v, _ = velocity_map.measure_velocities(flux, ivar, wave, z)
    assert np.all(np.isnan(v)), f"got v = {v}"
    return "spaxel with no line was rejected"


# ========== fitting: made-up rotation curves with known parameters ==========

'''
Make a fake rotation curve from known parameters plus noise.
'''
def fake_rotation_curve(R_d, rho0, r_c, mass, noise=5.0, seed=4):
    rng = np.random.default_rng(seed)
    r = np.linspace(1, 15, 300)
    if rho0 > 0:
        v = disk_vs_halo.v_total(r, R_d, rho0, r_c, mass)
    else:
        v = disk_vs_halo.v_disk(r, R_d, mass)
    return r, v + rng.normal(0, noise, r.size), np.full(r.size, noise)


'''
fit_models should recover the parameters used to make a disk + halo curve,
and BIC should strongly prefer the disk + halo model.
'''
def test_fit_recovers_disk_plus_halo():
    true = {"halo_R_d": 3.0, "halo_rho0": 0.05, "halo_r_c": 3.0}
    mass = 5e10
    r, v, ve = fake_rotation_curve(true["halo_R_d"], true["halo_rho0"], true["halo_r_c"], mass)
    fit = disk_vs_halo.fit_models(r, v, ve, mass)
    report = []
    for key, value in true.items():
        pull = (fit[key] - value) / fit[key + "_err"]   #difference in units of the error
        report.append(f"{key} {fit[key]:.3f} (true {value})")
        assert abs(pull) < 3, f"{key}: fit {fit[key]:.4f} +/- {fit[key + '_err']:.4f}, true {value}"
    assert fit["delta_bic"] > 10, f"delta_bic {fit['delta_bic']:.1f}"
    assert 0.7 < fit["halo_chi2_red"] < 1.3, f"reduced chi2 {fit['halo_chi2_red']:.2f}"
    return "; ".join(report) + f"; delta BIC {fit['delta_bic']:.0f}"


'''
When the curve comes from a disk alone, BIC should NOT prefer adding a halo.
'''
def test_fit_disk_only_does_not_prefer_halo():
    mass = 5e10
    r, v, ve = fake_rotation_curve(3.0, 0, 0, mass)
    fit = disk_vs_halo.fit_models(r, v, ve, mass)
    assert fit["delta_bic"] < 10, f"delta_bic {fit['delta_bic']:.1f} prefers a halo"
    assert abs(fit["disk_R_d"] - 3.0) < 3 * fit["disk_R_d_err"], f"R_d {fit['disk_R_d']:.3f}"
    return f"disk R_d {fit['disk_R_d']:.3f} (true 3.0); delta BIC {fit['delta_bic']:.1f}"


# ========== galaxy selection ==========

'''
The selector should return candidates that pass its own cuts, best first,
and next_galaxy should skip galaxies that are already done.
'''
def test_selector():
    import pandas as pd
    candidates = main.rotation_candidates(pd.read_csv(main.CATALOG_CSV))
    assert len(candidates) > 0, "no candidates"
    ba = candidates["nsa_elpetro_ba"]
    assert ((ba > 0.35) & (ba < 0.85)).all(), "axis ratio outside 0.35-0.85"
    assert (candidates["drp3qual"] == 0).all(), "bad-quality data selected"
    assert candidates["ifudesignsize"].is_monotonic_decreasing, "not sorted by IFU size"
    first = main.next_galaxy(candidates, set())
    second = main.next_galaxy(candidates, {first})
    assert first != second, "next_galaxy did not skip a done galaxy"
    return f"{len(candidates)} candidates; first {first}, next {second}"


'''
The download address should follow the SDSS DR17 pattern.
'''
def test_download_url():
    url = velocity_map.SAS_CUBE_URL.format(plate="8138", plateifu="8138-9101")
    expect = ("https://data.sdss.org/sas/dr17/manga/spectro/redux/v3_1_1/"
              "8138/stack/manga-8138-9101-LOGCUBE.fits.gz")
    assert url == expect, url
    return url


'''
(--online only) The SDSS archive should answer for that address.
Only asks for the file's size; nothing is downloaded.
'''
def test_archive_responds():
    import requests
    url = velocity_map.SAS_CUBE_URL.format(plate="8138", plateifu="8138-9101")
    response = requests.head(url, timeout=30)
    assert response.status_code == 200, f"HTTP {response.status_code}"
    size = int(response.headers.get("content-length", 0)) / 1e6
    return f"HTTP 200, cube is {size:.0f} MB"


# ========== whole pipeline on a known galaxy ==========

'''
Run every step on 8138-9101 and compare with the results checked in notebook 3.
Needs the 8138-9101 cube in ../manga (it is downloaded if missing).
'''
def test_pipeline_8138_9101():
    row = main.run("8138-9101")
    results["row"] = row   #kept so the stage can print it without re-running
    assert row["status"] == "ok", f"status {row['status']}: {row['flags']}"
    expected = {                     #value, allowed difference
        "inclination": (42.74, 0.5),
        "n_points": (482, 0),
        "v_halo_outer": (241.87, 1.0),
        "halo_chi2_red": (7.54, 0.05),
    }
    for key, (value, tolerance) in expected.items():
        assert abs(row[key] - value) <= tolerance, f"{key} = {row[key]:.3f}, expected {value}"
    assert row["delta_bic"] > 10, "disk + halo not preferred"
    return (f"inclination {row['inclination']:.2f} deg, halo speed "
            f"{row['v_halo_outer']:.1f} +/- {row['v_halo_outer_err']:.1f} km/s")


'''
(--online only) Stream the first 5 MB of a real cube and check that it is
a gzip file. Nothing is saved to disk.
'''
def test_download_starts():
    import requests
    plateifu = "8258-12701"   #second-ranked candidate
    url = velocity_map.SAS_CUBE_URL.format(plate=plateifu.split("-")[0], plateifu=plateifu)
    got = 0
    first_bytes = b""
    with requests.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not first_bytes:
                first_bytes = chunk[:2]
            got += len(chunk)
            if got >= 5e6:
                break
    assert got >= 5e6, f"only {got} bytes"
    #a .fits.gz file starts with the gzip marker bytes 1f 8b.
    assert first_bytes == b"\x1f\x8b", f"not a gzip file: starts {first_bytes!r}"
    return f"received {got / 1e6:.0f} MB of {plateifu} (download works)"


# ========== plots of the made-up test data ==========

'''
Plot fake spectra around H-alpha with the true and measured line centres,
so the velocity measurement can be checked by eye.
'''
def plot_fake_velocities():
    true_v = np.array([-200.0, 13.0, 260.0])
    flux, ivar, wave, z = fake_cube(true_v)
    _, _, v, _ = velocity_map.measure_velocities(flux, ivar, wave, z)

    fig, axes = plt.subplots(1, len(true_v), figsize=(13, 4), sharey=True)
    for i, ax in enumerate(axes):
        #convert true and measured velocities back to observed wavelengths.
        true_wave = velocity_map.HALPHA * (1 + z) * (1 + true_v[i] / velocity_map.C_KMS)
        meas_wave = velocity_map.HALPHA * (1 + z) * (1 + v[0, i] / velocity_map.C_KMS)
        zoom = np.abs(wave - true_wave) < 15
        ax.step(wave[zoom], flux[zoom, 0, i], where="mid", color="gray", label="fake spectrum")
        ax.axvline(true_wave, color="green", label="true centre")
        ax.axvline(meas_wave, color="red", ls="--", label="measured centre")
        ax.set_title(f"true {true_v[i]:.0f}, measured {v[0, i]:.1f} km/s")
        ax.set_xlabel("Observed wavelength (Å)")
    axes[0].set_ylabel("Flux")
    axes[0].legend()
    fig.suptitle("Test: velocity measurement on fake spectra")
    fig.tight_layout()


'''
Plot the fake rotation curves with both model fits, so the fits can be
checked by eye: left made with a halo, right made from a disk alone.
'''
def plot_fake_fits():
    mass = 5e10
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    cases = [(axes[0], 0.05, "made from disk + halo"), (axes[1], 0, "made from disk only")]
    for ax, rho0, title in cases:
        r, v, ve = fake_rotation_curve(3.0, rho0, 3.0, mass)
        fit = disk_vs_halo.fit_models(r, v, ve, mass)
        ax.errorbar(r, v, yerr=ve, fmt=".", alpha=0.3, label="fake data")
        ax.plot(r, disk_vs_halo.v_disk(r, fit["disk_R_d"], mass), color="red", label="disk fit")
        ax.plot(r, disk_vs_halo.v_total(r, fit["halo_R_d"], fit["halo_rho0"], fit["halo_r_c"], mass),
                color="blue", label="disk + halo fit")
        ax.set_title(f"{title}: delta BIC {fit['delta_bic']:.0f}")
        ax.set_xlabel("Radius (kpc)")
        ax.set_ylabel("Rotation speed (km/s)")
        ax.legend()
    fig.suptitle("Test: model fits on fake rotation curves")
    fig.tight_layout()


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
            ax.set_title(f"{name}: MISSING")
    fig.suptitle(f"Pipeline figures: {plateifu}")
    fig.tight_layout()


# ========== stages: comment out a line at the bottom to skip that stage ==========

#count of passed and failed tests across all stages
#(the pipeline test also stores its results row here).
results = {"passed": 0, "failed": 0}


'''
Run a list of test functions, printing PASS or FAIL for each.
A failed check or a crash counts as FAIL; the other tests still run.
'''
def run_tests(tests):
    for test in tests:
        try:
            detail = test()
            results["passed"] += 1
            print(f"PASS  {test.__name__}: {detail}")
        except Exception as err:
            results["failed"] += 1
            print(f"FAIL  {test.__name__}: {type(err).__name__}: {err}")


'''
Stage 1: physics, velocity measurement, fitting, and galaxy selection.
'''
def run_stage_1():
    print("\n===== Stage 1: physics, velocities, fits, selection =====")
    run_tests([
        test_disk_keplerian_limit,
        test_halo_flat_limit,
        test_halo_solid_body_limit,
        test_total_is_quadrature_sum,
        test_physical_units,
        test_measure_velocities_recovers_known_velocity,
        test_velocity_error_matches_scatter,
        test_no_line_is_rejected,
        test_fit_recovers_disk_plus_halo,
        test_fit_disk_only_does_not_prefer_halo,
        test_selector,
    ])

    #print the best-ranked candidates so the selection can be checked by eye.
    import pandas as pd
    candidates = main.rotation_candidates(pd.read_csv(main.CATALOG_CSV))
    print("\nTop 10 candidates (largest IFU first, then b/a closest to 0.5):")
    print(candidates[["plateifu", "nsa_z", "nsa_elpetro_ba", "ifudesignsize"]]
          .head(10).to_string(index=False))

    plot_fake_velocities()
    plot_fake_fits()


'''
Stage 2: downloading cubes from the SDSS archive.
'''
def run_stage_2():
    print("\n===== Stage 2: download =====")
    tests = [test_download_url]
    if ONLINE:
        tests += [test_archive_responds, test_download_starts]
    else:
        print("(archive and download tests skipped; run with --online)")
    run_tests(tests)

    #list the cubes already on disk.
    cubes = sorted(velocity_map.MANGA_DIR.glob("manga-*-LOGCUBE.fits*"))
    print("Cubes on disk:")
    for cube in cubes:
        print(f"  {cube.name}  ({cube.stat().st_size / 1e6:.0f} MB)")


'''
Whole pipeline on 8138-9101: compare with notebook 3, print the full
results row, and show every figure the pipeline saved.
'''
def run_pipeline_test():
    print("\n===== Whole pipeline: 8138-9101 =====")
    run_tests([test_pipeline_8138_9101])

    #print every value in the results row (saved by the test above).
    if "row" in results:
        print("\nFull results row:")
        for key, value in results["row"].items():
            print(f"  {key}: {value}")

    show_galaxy_figures("8138-9101")


# TODO (stage 3): run_stage_3 for checks, conclusions, the results file,
#   skipping finished galaxies, and per-galaxy folders.
# TODO (stage 4): run_stage_4 for the user interface.


if __name__ == "__main__":

    #comment out a line to skip that stage.
    run_stage_1()
    run_stage_2()
    run_pipeline_test()

    print(f"\n{results['passed']} of {results['passed'] + results['failed']} tests passed.")

    #open every plot window at the end; close them all to finish.
    if SHOW_PLOTS:
        print("Showing plots: close the windows to finish.")
        plt.show()

    sys.exit(1 if results["failed"] else 0)
