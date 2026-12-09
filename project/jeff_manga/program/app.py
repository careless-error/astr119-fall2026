"""
Browser version of the MaNGA dark-matter program.

Start it with (from this folder, or give the full path to app.py):
    streamlit run app.py
and it opens in the browser (usually at http://localhost:8501).

The science is done by main.run, the same code the terminal version uses.
This file only lays the results out on a page, in the same order as the
terminal: the question, then each part (what is being done, what was found,
then its figures), then the answer with the four key figures side by side,
and finally the checks and the choice to keep or discard the result.
"""

#do not write __pycache__ folders: they would only clutter this folder.
import sys
sys.dont_write_bytecode = True

#pyarrow (used by pandas and Streamlit for tables) has its own memory
#allocator, mimalloc, which crashed Streamlit (the whole server closed) on the
#first table made after a click. this makes pyarrow use the system's allocator.
#it must be set before pyarrow is loaded, so it comes before every other import.
import os
os.environ["ARROW_DEFAULT_MEMORY_POOL"] = "system"

import matplotlib
matplotlib.use("Agg")   #figures are only saved to files here, never opened in windows

import pandas as pd
import streamlit as st

import main
import velocity_map

st.set_page_config(page_title="Does this galaxy need dark matter?", layout="wide")


# ========== helpers ==========

#each function's explanation is inside it (first lines), not above it: Streamlit
#shows any text standing on its own line in this file on the page.

def downloaded_galaxies():
    '''
    Make the list of galaxies shown in the sidebar.
    Returns the IDs (plate-IFU, e.g. "8138-9101") of the galaxies whose data cubes
    are in cubes/, with the starter galaxy 8138-9101 first.
    '''
    galaxies = velocity_map.downloaded_galaxies()
    if main.FIRST_GALAXY in galaxies:
        galaxies.remove(main.FIRST_GALAXY)
        galaxies.insert(0, main.FIRST_GALAXY)
    return galaxies


def analyze(plateifu):
    '''
    Analyze one galaxy and store the results for the page to show.
    Input: plateifu, the galaxy's ID (e.g. "8138-9101"). Its data cube is
    downloaded first if it is not in cubes/.
    Returns nothing: the results are stored in st.session_state, Streamlit's
    memory, which keeps them when the page reloads after each click.
    '''
    with st.spinner(f"Analyzing {plateifu}. A new galaxy first downloads its "
                    "data cube (100-200 MB), which can take a minute or two ..."):
        row = main.run(plateifu, say=lambda *args: None, review=lambda *args: None)
    st.session_state.result = {"plateifu": plateifu, "row": row}
    st.session_state.decision = None


def figure(name, plateifu, caption=True):
    '''
    Show one of the galaxy's figures on the page.
    Inputs: name, which figure (e.g. "velocity_map"); plateifu, the galaxy's ID;
    caption, whether to show the figure's explanation under it.
    Returns nothing. Shows nothing if the figure file does not exist.
    '''
    #build the path directly: figure_path would re-create a deleted folder.
    path = velocity_map.GALAXY_DIR / plateifu / f"{name}_{plateifu}.png"
    if path.exists():
        st.image(str(path))
        if caption:
            st.caption(main.to_markdown(main.CAPTION[name]))


def fit_question(stage, plateifu):
    '''
    Ask whether a fit follows the data (main.QUESTION), with Yes / No buttons
    under its plot.
    Inputs: stage, "rotation" or "halo"; plateifu, the galaxy's ID.
    Returns "Yes", "No", or None if not answered yet.
    '''
    return st.radio(" ".join(main.QUESTION[stage].split()), ["Yes", "No"],
                    index=None, horizontal=True, key=f"question_{plateifu}_{stage}")


def wait_for_answer():
    '''
    Stop drawing the page until the question above is answered (nothing about
    how good the fits are is shown before that). Returns nothing.
    '''
    st.info("Answer the question above to continue.")
    st.stop()


def does_not_fit(row, plateifu):
    '''
    End the page for a galaxy whose fit does not fit (a question answered No):
    what may be wrong, the answer, and the choice to keep or discard it.
    Inputs: row, from main.rotation_does_not_fit or main.halo_does_not_fit;
    plateifu, the galaxy's ID.
    Returns nothing (the rest of the page is not drawn).
    '''
    st.header("What may be wrong")
    show_findings("What may be wrong", row)
    st.header("The answer")
    st.subheader(row["conclusion"])
    keep_or_discard(row, plateifu)
    st.stop()


def section(title, explain_key, row, findings=True):
    '''
    Show one part of the analysis: a heading, the explanation of that step, and
    (unless findings is False) a box with what was found for this galaxy.
    Inputs: title, the heading; explain_key, which explanation to use (from
    main.EXPLAIN); row, this galaxy's results from main.run; findings, whether
    to show the box here (False when it must come after a question).
    Returns nothing.
    '''
    st.header(title)
    st.markdown(main.to_markdown(main.EXPLAIN[explain_key]))
    if findings:
        show_findings(title, row)


def show_findings(title, row):
    '''
    Show the box with what was found for this galaxy in one part of the analysis.
    Inputs: title, the part's heading (main.run stores the findings under it);
    row, this galaxy's results from main.run.
    Returns nothing.
    '''
    text = row.get("findings", {}).get(title)
    if text:
        st.info("**For this galaxy:**\n\n" + main.to_markdown(text))


def keep_or_discard(row, plateifu):
    '''
    Show the choice to keep or discard this galaxy's result, and do it.
    Inputs: row, the result to save if kept (its status, flags and conclusion
    are saved as they are); plateifu, the galaxy's ID.
    Returns nothing.
    '''
    st.header("Keep this result?")
    decision = st.session_state.get("decision")
    if decision:
        st.success(decision)
        #after Keep, the separate figures are replaced by one summary image.
        summary = velocity_map.GALAXY_DIR / plateifu / f"summary_{plateifu}.png"
        if summary.exists():
            st.image(str(summary))
        return
    st.write("Keeping it adds it to the saved results, and this galaxy will not "
             "be offered as a new galaxy again. Discarding deletes its figures; "
             "its data cube is kept so it can be run again.")
    keep_col, discard_col, _ = st.columns([1, 1, 4])
    if keep_col.button("Keep", type="primary", width="stretch"):
        main.save_result(row)
        st.session_state.decision = (
            f"Kept: saved to {os.path.relpath(main.RESULTS_FILE, main.HERE)}.")
        st.rerun()
    if discard_col.button("Discard", width="stretch"):
        main.delete_figures(plateifu)
        st.session_state.decision = "Discarded: nothing saved, figures deleted."
        st.rerun()


# ========== sidebar: choosing a galaxy ==========

st.sidebar.title("Choose a galaxy")

galaxies = downloaded_galaxies()
if galaxies:
    choice = st.sidebar.radio("Already downloaded", galaxies)
    if st.sidebar.button("Analyze this galaxy", type="primary", width="stretch"):
        analyze(choice)
else:
    st.sidebar.write("No galaxies downloaded yet.")

st.sidebar.divider()
st.sidebar.subheader("A new galaxy")
st.sidebar.caption("Takes the next galaxy on a ranked list of MaNGA candidates "
                   "(blue, tilted disks with no data-quality warnings, largest "
                   "fiber bundles first) that has not been downloaded or saved yet.")
if st.sidebar.button("Find a new galaxy", width="stretch"):
    st.session_state.candidate = main.pick_galaxy()
candidate = st.session_state.get("candidate")
if candidate:
    st.sidebar.write(f"Next galaxy on the list: **{candidate}**")
    if st.sidebar.button("Download and analyze it", width="stretch"):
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
        st.write(f"These {len(files)} files ({total_mb:.0f} MB) would be deleted:")
        st.code("\n".join(str(path.relative_to(main.HERE)) for path in files))
        sure = st.checkbox("Yes, delete these files")
        if st.button("Delete", disabled=not sure):
            for path in files:
                path.unlink()
            main.remove_empty_galaxy_folders()
            st.success(f"Deleted {len(files)} files. {main.FIRST_GALAXY} was kept.")
            st.rerun()


# ========== main page ==========

analysis_tab, saved_tab = st.tabs(["Analysis", "Saved results"])

with saved_tab:
    if main.RESULTS_FILE.exists():
        saved = pd.read_csv(main.RESULTS_FILE)
        #CHANGE: the largest average miss of each fitted curve (km/s), to compare
        #galaxies the models describe well with ones needing a better model.
        columns = [c for c in ("plateifu", "date", "status", "conclusion",
                               "rotation_fit_miss", "halo_fit_miss", "flags")
                   if c in saved.columns]
        st.dataframe(saved[columns], width="stretch", hide_index=True)
    else:
        st.write("No results saved yet.")

with analysis_tab:
    result = st.session_state.get("result")

    #before any galaxy is analyzed: say what the project is about.
    if result is None:
        st.title("Does this galaxy need dark matter?")
        st.markdown(main.to_markdown(main.EXPLAIN["intro"]))
        st.markdown("Choose a galaxy on the left and press **Analyze this galaxy**.")
        st.stop()

    plateifu, row = result["plateifu"], result["row"]
    fitted = "delta_bic" in row
    st.title(f"Does galaxy {plateifu} need dark matter?")
    st.markdown(main.to_markdown(main.EXPLAIN["intro"]))

    # ---------- each part: explanation, findings, then figures ----------

    section("The galaxy", "galaxy", row)
    left, _ = st.columns([1, 1])
    with left:
        figure("reconstructed_image", plateifu)

    section("How the gas is moving", "gas", row)
    left, right = st.columns([3, 2])
    with left:
        figure("halpha_spectrum", plateifu)
    with right:
        figure("velocity_map", plateifu)

    #CHANGE: first question, under the rotation curve. a No ends the page here.
    if "inclination" in row:
        section("The rotation curve", "disk", row)
        left, _ = st.columns([3, 2])
        with left:
            figure("rotation_curve", plateifu)
            answer = fit_question("rotation", plateifu) if fitted else "Yes"
        if answer is None:
            wait_for_answer()
        if answer == "No":
            stage_row = main.rotation_does_not_fit(row["after_rotation"])
            stage_row["flags"] = "the rotation curve does not fit (judged by eye)"
            does_not_fit(stage_row, plateifu)

    #CHANGE: second question, under the stars-vs-halo plot; what the fits show
    #comes after it. a No ends the page here.
    if fitted:
        section("Stars alone, or stars plus dark matter?", "halo", row, findings=False)
        left, _ = st.columns([3, 2])
        with left:
            figure("disk_vs_halo", plateifu)
            answer = fit_question("halo", plateifu)
        if answer is None:
            wait_for_answer()
        show_findings("Stars alone, or stars plus dark matter?", row)
        if answer == "No":
            stage_row = main.halo_does_not_fit(row)
            stage_row["flags"] = "the halo model does not fit (judged by eye)"
            does_not_fit(stage_row, plateifu)

    # ---------- can the fits be trusted? ----------
    if fitted:
        st.header("Can the fits be trusted?")
        st.markdown(main.to_markdown(main.EXPLAIN["checks"]))
        show_findings("Can the fits be trusted?", row)

    # ---------- the answer, with the four key figures together ----------
    st.header("The answer")
    with st.container(border=True):
        if fitted:
            st.subheader(row["conclusion"])
            #how the BIC decides is only explained when the answer rests on it.
            if row["status"] == "ok":
                st.markdown(main.to_markdown(main.how_decided(row)))
            c = st.columns(3)
            #the reduced chi-squared values, without a verdict in words.
            c[0].metric("Stars alone: reduced chi-squared", f"{row['disk_chi2_red']:.1f}",
                        "≈1 is a good match", delta_color="off")
            c[1].metric("Stars + halo: reduced chi-squared", f"{row['halo_chi2_red']:.1f}",
                        "≈1 is a good match", delta_color="off")
            c[2].metric(f"Halo's share of the speed at {row['r_outer_kpc']:.0f} kpc",
                        f"{row['v_halo_outer']:.0f} km/s",
                        f"± {row['v_halo_outer_err']:.0f} km/s", delta_color="off")
        else:
            st.subheader("No answer for this galaxy")
            st.write("The data were not good enough to fit: " +
                     str(row.get("flags", "")).replace(";", "; ") + ".")

        #the four figures that tell the story, side by side.
        story = [("reconstructed_image", "The galaxy"),
                 ("velocity_map", "Its gas spins (red away, blue toward us)"),
                 ("rotation_curve", "Orbital speed at each distance"),
                 ("disk_vs_halo", "Stars alone (red) vs. stars + halo (blue)")]
        for column, (name, label) in zip(st.columns(4), story):
            with column:
                st.markdown(f"**{label}**")
                figure(name, plateifu, caption=False)

    keep_or_discard(row, plateifu)
