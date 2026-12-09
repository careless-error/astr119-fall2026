"""
Browser interface for the MaNGA rotation-curve program.

Run from the jeff_manga folder:
    streamlit run app.py
Streamlit opens the app in the browser (usually http://localhost:8501).

The analysis itself is main.run, the same code the terminal version uses.
This file only shows the results: each step's explanation, its key numbers,
and its figure with a "does this look correct?" question, then the checks
and a keep/discard choice.
"""

import matplotlib
matplotlib.use("Agg")   #figures are saved to files, never opened in windows

import os

import pandas as pd
import streamlit as st

import main
import velocity_map

st.set_page_config(page_title="MaNGA rotation curves", layout="wide")


# ========== helpers ==========

'''
Return the downloaded galaxies with the starter galaxy (main.FIRST_GALAXY) first.
'''
def downloaded_galaxies():
    galaxies = velocity_map.downloaded_galaxies()
    if main.FIRST_GALAXY in galaxies:
        galaxies.remove(main.FIRST_GALAXY)
        galaxies.insert(0, main.FIRST_GALAXY)
    return galaxies


'''
Run the whole analysis on one galaxy and keep the results for this session.
Figure reviews are not asked during the run; they are answered on the page.
'''
def analyze(plateifu):
    messages = []
    with st.spinner(f"Analyzing {plateifu} (a new galaxy first downloads its "
                    "data cube, about 100-200 MB) ..."):
        row = main.run(plateifu, say=messages.append, review=lambda *args: None)
    st.session_state.result = {"plateifu": plateifu, "row": row, "log": messages}
    st.session_state.decision = None


'''
Show one figure with what a correct version looks like and a review question.
Returns a flag string if the user marks it as wrong, otherwise None.
'''
def figure_with_review(name, plateifu):
    #build the path directly: figure_path would re-create a deleted folder.
    path = velocity_map.GALAXY_DIR / plateifu / f"{name}_{plateifu}.png"
    if not path.exists():
        return None
    st.image(str(path))
    st.caption("What a correct plot looks like: " + " ".join(main.LOOK_FOR[name].split()))
    answer = st.radio("Does this look correct?", ["Not checked", "Yes", "No"],
                      horizontal=True, key=f"review_{plateifu}_{name}")
    if answer == "No":
        note = st.text_input("What looks wrong?", key=f"note_{plateifu}_{name}")
        return f"{name} looked wrong to the user" + (f": {note}" if note else "")
    return None


'''
Show a step's explanation paragraph.
'''
def explanation(key):
    st.markdown(" ".join(main.EXPLAIN[key].split()))


# ========== sidebar: choose a galaxy ==========

st.sidebar.title("Galaxy")

galaxies = downloaded_galaxies()
if galaxies:
    choice = st.sidebar.radio("Downloaded galaxies", galaxies)
    if st.sidebar.button("Analyze", type="primary", width="stretch"):
        analyze(choice)
else:
    st.sidebar.write("No galaxies downloaded yet.")

st.sidebar.divider()
st.sidebar.subheader("New galaxy")
st.sidebar.caption("The best-ranked blue, tilted disk in the catalog that is not "
                   "downloaded or finished yet.")
if st.sidebar.button("Find a new galaxy", width="stretch"):
    st.session_state.candidate = main.pick_galaxy()
candidate = st.session_state.get("candidate")
if candidate:
    st.sidebar.write(f"Candidate: **{candidate}**")
    if st.sidebar.button("Download and analyze", width="stretch"):
        analyze(candidate)
        st.session_state.candidate = None
        st.rerun()

st.sidebar.divider()
with st.sidebar.expander(f"Delete all galaxies except {main.FIRST_GALAXY}"):
    files = main.other_galaxy_files()
    if not files:
        st.write(f"Only {main.FIRST_GALAXY} is on disk.")
    else:
        total_mb = sum(path.stat().st_size for path in files) / 1e6
        st.write(f"{len(files)} files ({total_mb:.0f} MB):")
        st.code("\n".join(str(path.relative_to(main.HERE)) for path in files))
        sure = st.checkbox("Yes, delete these files")
        if st.button("Delete", disabled=not sure):
            for path in files:
                path.unlink()
            st.success(f"Deleted {len(files)} files. {main.FIRST_GALAXY} was kept.")
            st.rerun()


# ========== main page ==========

analysis_tab, saved_tab = st.tabs(["Analysis", "Saved results"])

with saved_tab:
    if main.RESULTS_FILE.exists():
        st.dataframe(pd.read_csv(main.RESULTS_FILE), width="stretch")
    else:
        st.write("No results saved yet.")

with analysis_tab:
    result = st.session_state.get("result")

    if result is None:
        st.title("MaNGA rotation curves")
        st.markdown(
            "Measure how fast the gas in a galaxy rotates at each radius, then test "
            "whether the galaxy's stars alone can hold it in orbit or whether it "
            "needs a dark-matter halo. Choose a galaxy on the left and press "
            "**Analyze**.")
        st.stop()

    plateifu, row = result["plateifu"], result["row"]
    user_flags = []
    st.title(f"Galaxy {plateifu}")

    # ---------- 1. catalog ----------
    st.header("1. Catalog values")
    explanation("catalog")
    c = st.columns(4)
    c[0].metric("Redshift z", f"{row['z']:.4f}")
    c[1].metric("Stellar mass (M☉)", f"{row['mass_catalog'] / main.disk_vs_halo.cosmo.h**2:.2e}")
    c[2].metric("Axis ratio b/a", f"{row['ba']:.2f}")
    c[3].metric("Inclination guess", f"{row['inclination_guess']:.0f}°")

    # ---------- 2. image ----------
    st.header("2. The galaxy")
    explanation("cube")
    left, right = st.columns([3, 2])
    with left:
        user_flags.append(figure_with_review("reconstructed_image", plateifu))

    # ---------- 3. H-alpha velocities ----------
    st.header("3. H-alpha velocities")
    explanation("velocities")
    c = st.columns(3)
    c[0].metric("Spaxels with H-alpha", f"{row['n_spaxels']} of {row['n_spaxels_total']}")
    if "v_min" in row:
        c[1].metric("Velocity range", f"{row['v_min']:.0f} to {row['v_max']:.0f} km/s")
        c[2].metric("Typical velocity error", f"{row['ve_median']:.1f} km/s")
    left, right = st.columns(2)
    with left:
        user_flags.append(figure_with_review("halpha_spectrum", plateifu))
    with right:
        user_flags.append(figure_with_review("velocity_map", plateifu))

    # ---------- 4-6 only exist if the galaxy was not skipped early ----------
    if "inclination" in row:
        st.header("4. Rotating-disk model")
        explanation("disk_fit")
        c = st.columns(4)
        c[0].metric("Inclination", f"{row['inclination']:.1f}°")
        c[1].metric("Position angle", f"{row['PA']:.1f}°")
        c[2].metric("Rotation speed Vmax", f"{row['Asymptotic rotation']:.0f} km/s")
        c[3].metric("Bulk velocity", f"{row['Bulk velocity']:.1f} km/s")

        st.header("5. Rotation curve")
        explanation("rotation_curve")
        left, right = st.columns([3, 2])
        with left:
            user_flags.append(figure_with_review("rotation_curve", plateifu))

    if "delta_bic" in row:
        st.header("6. Stellar disk vs. disk + dark-matter halo")
        explanation("disk_vs_halo")
        c = st.columns(4)
        c[0].metric("Reduced χ², disk only", f"{row['disk_chi2_red']:.1f}")
        c[1].metric("Reduced χ², disk + halo", f"{row['halo_chi2_red']:.1f}")
        c[2].metric("BIC difference", f"{row['delta_bic']:.0f}",
                    help="Above 10 strongly prefers disk + halo.")
        c[3].metric(f"Halo speed at {row['r_outer_kpc']:.1f} kpc",
                    f"{row['v_halo_outer']:.0f} ± {row['v_halo_outer_err']:.0f} km/s")
        if row["halo_r_c_limit"] == "lower":
            st.write(f"**Halo core radius:** larger than {row['r_outer_kpc']:.1f} kpc "
                     "(the curve is still rising at the last point).")
        elif row["halo_r_c_limit"] == "upper":
            st.write(f"**Halo core radius:** smaller than {row['r_inner_kpc']:.1f} kpc "
                     "(the halo is already flat at the first point).")
        else:
            st.write(f"**Halo core radius:** {row['halo_r_c']:.2f} ± {row['halo_r_c_err']:.2f} kpc")
        left, right = st.columns([3, 2])
        with left:
            user_flags.append(figure_with_review("disk_vs_halo", plateifu))

    # ---------- 7. checks and decision ----------
    st.header("7. Checks")
    explanation("checks")
    auto_flags = [flag for flag in str(row.get("flags", "")).split(";") if flag]
    user_flags = [flag for flag in user_flags if flag]
    all_flags = auto_flags + user_flags
    for flag in all_flags:
        st.warning(flag)

    if row["status"] == "skipped":
        status = "skipped"
        st.error("Skipped: this galaxy's data are not good enough to fit.")
    else:
        #the one-sentence, data-based conclusion from main.conclusion.
        st.subheader("Conclusion")
        st.markdown(f"**{row['conclusion']}**")
        status = "needs review" if all_flags else "ok"
        if status == "ok":
            st.success("No problems found. Status: ok")
        else:
            st.info("Status: needs review")

    unchecked = [key for key in st.session_state
                 if key.startswith(f"review_{plateifu}_") and st.session_state[key] == "Not checked"]
    if unchecked:
        st.caption(f"{len(unchecked)} figure(s) not checked yet.")

    st.subheader("Keep or discard")
    decision = st.session_state.get("decision")
    if decision:
        st.success(decision)
    else:
        keep_col, discard_col, _ = st.columns([1, 1, 4])
        if keep_col.button("Keep", type="primary", width="stretch"):
            saved = dict(row, status=status, flags=";".join(all_flags))
            main.save_result(saved)
            st.session_state.decision = (
                f"Kept: saved to {os.path.relpath(main.RESULTS_FILE, main.HERE)}.")
            st.rerun()
        if discard_col.button("Discard", width="stretch"):
            main.delete_figures(plateifu)
            st.session_state.decision = "Discarded: nothing saved, figures deleted."
            st.rerun()
