# Does this galaxy need dark matter?

This program measures how fast the gas in a MaNGA galaxy orbits at each distance
from its centre, then tests whether the gravity of the galaxy's stars alone can
explain those speeds, or whether adding a dark-matter halo fits much better.

It comes in two versions that do the same analysis:

- **Terminal version** (`manga_analysis.py`): runs in the terminal and shows the figures in windows.
- **Browser version** (`manga_app.py`): runs as a web page in your browser, using Streamlit.

## 1. Install Python and the packages (once)

You need conda, which comes with
[Miniconda](https://docs.conda.io/en/latest/miniconda.html) or Anaconda.

In a terminal, create an environment named `astr119` with Python 3.12 and the
packages the program uses:

```
conda create -n astr119 -c conda-forge python=3.12 numpy scipy matplotlib pandas astropy requests "streamlit>=1.40" "starlette>=0.40,<1"
```

If you have the course repository, this gives the same environment:

```
conda env create -f environment.yml
```

Run that from the repository's top folder, where `environment.yml` is.

Keep starlette below version 1. Starlette is the web server Streamlit runs on,
and starlette 1.x makes the browser version show a blank page.

## 2. Get the galaxy catalog (once)

The program picks galaxies from the MaNGA catalog file `drpall-v3_1_1.fits`
(about 72 MB). It must be in the `catalog/` folder next to `manga_analysis.py`:

```
program/catalog/drpall-v3_1_1.fits
```

If it is missing (it is not stored in git, because it is a large file), download it
from the SDSS archive and put it in `catalog/`:

https://data.sdss.org/sas/dr17/manga/spectro/redux/v3_1_1/drpall-v3_1_1.fits

## 3. Run it

Every time, first activate the environment and go into this folder:

```
conda activate astr119
cd path/to/program
```

**Terminal version**

```
python manga_analysis.py
```

- Choose a galaxy from the menu, or type `n` to find and download a new one.
- To run one galaxy directly: `python manga_analysis.py 8138-9101`
- After each galaxy you can keep or discard the results, then analyze another.

**Browser version**

```
streamlit run manga_app.py
```

- It opens in your browser. If it does not, go to http://localhost:8501
- To stop it, press `Ctrl+C` in the terminal.

**Reference check (optional)**

```
python test_pipeline.py
```

This runs galaxy 8138-9101 and compares the results with known values, to
confirm everything is installed and working. It should print
`Reference check passed.`

## What the program saves

- `cubes/`: each galaxy's MaNGA data cube, downloaded from SDSS the first time
  it is analyzed (about 100-400 MB each). It is reused on later runs.
- `galaxies/<id>/`: for each galaxy you **keep**, its results (`result.csv`) and
  one image with all its figures (`summary_<id>.png`).
- `data/results.csv`: one row for every kept galaxy, so finished galaxies are
  not picked again.

Discarding a galaxy deletes its figures and saves nothing. To free disk space,
the menu's delete option (terminal: `d`; browser: the sidebar) removes every
downloaded cube except 8138-9101.

## Files

- `manga_analysis.py`: the program, terminal version
- `manga_app.py`: the browser version
- `velocity_map.py`: download the data and measure the gas speeds
- `base_curve.py`: fit a spinning disk and get the rotation curve
- `disk_vs_halo.py`: fit stars alone vs. stars plus a dark-matter halo
- `mangaRotCurves.py`: the course's rotating-disk model
- `test_pipeline.py`: the reference check
