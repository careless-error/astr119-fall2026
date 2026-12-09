"""
Browser version of the MaNGA dark-matter program.

Start it with (from this folder, or give the full path to manga_app.py):
    streamlit run manga_app.py
and it opens in the browser (usually at http://localhost:8501).

The science is done by manga_analysis.run, the same code the terminal version uses.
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

import manga_analysis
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
    if manga_analysis.FIRST_GALAXY in galaxies:
        galaxies.remove(manga_analysis.FIRST_GALAXY)
        galaxies.insert(0, manga_analysis.FIRST_GALAXY)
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
        row = manga_analysis.run(plateifu, say=lambda *args: None, review=lambda *args: None)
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
            st.caption(manga_analysis.to_markdown(manga_analysis.CAPTION[name]))


def fit_question(stage, plateifu):
    '''
    Ask whether a fit follows the data (manga_analysis.QUESTION), with Yes / No buttons
    under its plot.
    Inputs: stage, "rotation" or "halo"; plateifu, the galaxy's ID.
    Returns "Yes", "No", or None if not answered yet.
    '''
    #CHANGE: in its own bordered box so the question stands out.
    with st.container(border=True):
        st.markdown("#### Check the fit")
        st.markdown("**" + " ".join(manga_analysis.QUESTION[stage].split()) + "**")
        return st.radio("Your answer", ["Yes", "No"], index=None, horizontal=True,
                        label_visibility="collapsed",
                        key=f"question_{plateifu}_{stage}")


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
    Inputs: row, from manga_analysis.rotation_does_not_fit or manga_analysis.halo_does_not_fit;
    plateifu, the galaxy's ID.
    Returns nothing (the rest of the page is not drawn).
    '''
    st.header("What may be wrong")
    show_findings("What may be wrong", row)
    st.header("Result")
    st.subheader(row["conclusion"])
    keep_or_discard(row, plateifu)
    st.stop()


def section(title, explain_key, row, findings=True):
    '''
    Show one part of the analysis: a heading, the explanation of that step, and
    (unless findings is False) a box with what was found for this galaxy.
    Inputs: title, the heading; explain_key, which explanation to use (from
    manga_analysis.EXPLAIN); row, this galaxy's results from manga_analysis.run; findings, whether
    to show the box here (False when it must come after a question).
    Returns nothing.
    '''
    st.header(title)
    st.markdown(manga_analysis.to_markdown(manga_analysis.EXPLAIN[explain_key]))
    if findings:
        show_findings(title, row)


def show_findings(title, row):
    '''
    Show the box with what was found for this galaxy in one part of the analysis.
    Inputs: title, the part's heading (manga_analysis.run stores the findings under it);
    row, this galaxy's results from manga_analysis.run.
    Returns nothing.
    '''
    text = row.get("findings", {}).get(title)
    if text:
        st.info("**For this galaxy:**\n\n" + manga_analysis.to_markdown(text))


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
    st.write("Keep saves it to the results. Discard deletes its figures.")
    keep_col, discard_col, _ = st.columns([1, 1, 4])
    if keep_col.button("Keep", type="primary", width="stretch"):
        manga_analysis.save_result(row)
        st.session_state.decision = (
            f"Kept: saved to {os.path.relpath(manga_analysis.RESULTS_FILE, manga_analysis.HERE)}.")
        st.rerun()
    if discard_col.button("Discard", width="stretch"):
        manga_analysis.delete_figures(plateifu)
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
st.sidebar.caption("The next galaxy not yet tried, from a ranked list of "
                   "gas-rich, tilted disks in the MaNGA catalog.")
if st.sidebar.button("Find a new galaxy", width="stretch"):
    st.session_state.candidate = manga_analysis.pick_galaxy()
candidate = st.session_state.get("candidate")
if candidate:
    st.sidebar.write(f"Next galaxy on the list: **{candidate}**")
    if st.sidebar.button("Download and analyze it", width="stretch"):
        analyze(candidate)
        st.session_state.candidate = None
        st.rerun()

st.sidebar.divider()
with st.sidebar.expander(f"Delete all galaxies except {manga_analysis.FIRST_GALAXY}"):
    files = manga_analysis.other_galaxy_files()
    if not files:
        st.write(f"Only {manga_analysis.FIRST_GALAXY} is on disk.")
    else:
        total_mb = sum(path.stat().st_size for path in files) / 1e6
        st.write(f"These {len(files)} files ({total_mb:.0f} MB) would be deleted:")
        st.code("\n".join(str(path.relative_to(manga_analysis.HERE)) for path in files))
        sure = st.checkbox("Yes, delete these files")
        if st.button("Delete", disabled=not sure):
            for path in files:
                path.unlink()
            manga_analysis.remove_empty_galaxy_folders()
            st.success(f"Deleted {len(files)} files. {manga_analysis.FIRST_GALAXY} was kept.")
            st.rerun()


# ========== main page ==========

analysis_tab, saved_tab = st.tabs(["Analysis", "Saved results"])

with saved_tab:
    if manga_analysis.RESULTS_FILE.exists():
        saved = pd.read_csv(manga_analysis.RESULTS_FILE)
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
        st.markdown(manga_analysis.to_markdown(manga_analysis.EXPLAIN["intro"]))
        st.markdown("Choose a galaxy on the left and press **Analyze this galaxy**.")
        st.stop()

    plateifu, row = result["plateifu"], result["row"]
    fitted = "delta_bic" in row
    st.title(f"Does galaxy {plateifu} need dark matter?")
    st.markdown(manga_analysis.to_markdown(manga_analysis.EXPLAIN["intro"]))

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
            stage_row = manga_analysis.rotation_does_not_fit(row["after_rotation"])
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
            stage_row = manga_analysis.halo_does_not_fit(row)
            stage_row["flags"] = "the halo model does not fit (judged by eye)"
            does_not_fit(stage_row, plateifu)

    # ---------- automatic warning signs (only if there are any) ----------
    if fitted and row["findings"].get("Warning signs"):
        st.header("Warning signs")
        st.warning(manga_analysis.to_markdown(row["findings"]["Warning signs"]))

    # ---------- the result ----------
    #CHANGE: only the conclusion and the halo's share of the speed (the
    #number the project set out to report); the figures are shown above.
    st.header("Result")
    with st.container(border=True):
        if fitted:
            st.subheader(row["conclusion"])
            st.metric(f"Halo's share of the orbital speed at {row['r_outer_kpc']:.0f} kpc",
                      f"{row['v_halo_outer']:.0f} ± {row['v_halo_outer_err']:.0f} km/s")
        else:
            st.subheader("No answer for this galaxy")
            st.write("The data were not good enough to fit: " +
                     str(row.get("flags", "")).replace(";", "; ") + ".")


    keep_or_discard(row, plateifu)
