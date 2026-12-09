# Does this galaxy need dark matter?

This program measures how fast the gas in a MaNGA galaxy orbits at each distance
from its centre, then tests whether the gravity of the galaxy's stars alone can
explain those speeds, or whether adding a dark-matter halo fits much better.

It comes in two versions that do the same analysis:

- **Terminal version** (`manga_analysis.py`): runs in the terminal and shows the figures in windows.
- **Browser version** (`manga_app.py`): runs as a web page in your browser, using Streamlit.

Final project for ASTR 119 (UC Santa Cruz, Fall 2026), by Jeff Peterson.

## Requirements

- Python 3.12
- numpy, scipy, matplotlib, pandas, astropy, requests
- streamlit 1.40 or later, with starlette 0.40 or later but below 1 (browser version only)
- About 75 MB of disk space for the catalog, plus 100-400 MB for each galaxy's data cube
- An internet connection the first time each galaxy is analyzed (its cube is downloaded)

## Installation

You need conda, which comes with
[Miniconda](https://docs.conda.io/en/latest/miniconda.html) or Anaconda.

In a terminal, create an environment named `astr119` with the packages above:

```
conda create -n astr119 -c conda-forge python=3.12 numpy scipy matplotlib pandas astropy requests "streamlit>=1.40" "starlette>=0.40,<1"
```

If you have the course repository, this gives the same environment (run it from
the repository's top folder, where `environment.yml` is):

```
conda env create -f environment.yml
```

Keep starlette below version 1. Starlette is the web server Streamlit runs on,
and starlette 1.x makes the browser version show a blank page.

## Data

**Galaxy catalog (needed once).** The program picks galaxies from the MaNGA
catalog file `drpall-v3_1_1.fits` (about 72 MB). It is not included here because
it is a large file. Download it from the SDSS archive:

https://data.sdss.org/sas/dr17/manga/spectro/redux/v3_1_1/drpall-v3_1_1.fits

and put it in a `catalog/` folder inside this folder:

```
program/catalog/drpall-v3_1_1.fits
```

**Data cubes (downloaded automatically).** Each galaxy's MaNGA data cube is
downloaded from SDSS into `cubes/` the first time that galaxy is analyzed, and
reused after that.

## Usage

Every time, first activate the environment and go into this folder:

```
conda activate astr119
cd path/to/program
```

### Terminal version

```
python manga_analysis.py             # choose a galaxy from a menu
python manga_analysis.py 8138-9101   # run one galaxy directly
```

- In the menu, choose a galaxy by number, type `n` to find and download a new
  one, or `d` to delete downloaded galaxies.
- The program asks whether the rotation-curve fit and the halo fit follow the
  data (`y`/`n`).
- After each galaxy you can keep or discard the results, then analyze another.

### Browser version

```
streamlit run manga_app.py
```

- It opens in your browser. If it does not, go to http://localhost:8501
- Choose a galaxy in the sidebar, answer the two fit questions, then keep or
  discard the result.
- To stop it, press `Ctrl+C` in the terminal.

## Testing

```
python test_pipeline.py
```

This runs galaxy 8138-9101 and compares its fitted values (disk centre, angle,
tilt, number of points, and the halo fit) with known values, to confirm
everything is installed and working. Each value is marked PASS or FAIL, and it
should end with `Reference check passed.` It needs the 8138-9101 cube, which is
downloaded the first time if it is not in `cubes/`.

After the check, it continues with a normal interactive run: choose a galaxy,
analyze it, and keep or discard the results.

## Output

- `galaxies/<id>/`: for each galaxy you **keep**, its results (`result.csv`) and
  one image with all its figures (`summary_<id>.png`).
- `data/results.csv`: one row for every kept galaxy, so finished galaxies are
  not picked again.
- `cubes/`: the downloaded data cubes.

Discarding a galaxy deletes its figures and saves nothing. To free disk space,
the delete option (terminal menu: `d`; browser: the sidebar) removes every
downloaded cube and unkept figure except those of 8138-9101. Kept results are
never deleted.

## Project structure

```
program/
├── README.md
├── manga_analysis.py   the program, terminal version (runs every step in order)
├── manga_app.py        the browser version (uses manga_analysis.run)
├── velocity_map.py     download the data and measure the gas speeds
├── base_curve.py       fit a spinning disk and get the rotation curve
├── disk_vs_halo.py     fit stars alone vs. stars plus a dark-matter halo
├── mangaRotCurves.py   the course's rotating-disk model
├── test_pipeline.py    the reference check
├── catalog/            the MaNGA catalog (you add it, see Data)
├── cubes/              data cubes (made when the first cube is downloaded)
├── galaxies/<id>/      each kept galaxy's result.csv and summary_<id>.png
└── data/results.csv    every kept result
```

## Method

1. **Gas speeds** (`velocity_map.py`): measure the shift of the H-alpha line in
   each spaxel of the data cube, giving a map of how fast the gas moves toward
   or away from us.
2. **Rotation curve** (`base_curve.py`, `mangaRotCurves.py`): fit a rotating
   disk to the map to find its centre, angle and tilt, then get the orbital
   speed at each distance from the centre.
3. **Stars vs. dark matter** (`disk_vs_halo.py`): fit the rotation curve with
   the gravity of the stars alone, and with stars plus a pseudo-isothermal
   dark-matter halo, and compare the two fits.
4. **Checks and result** (`manga_analysis.py`): flag fits that are unreliable,
   ask whether each fit follows the data, and report whether the galaxy needs
   dark matter.

## Data source and credits

Data from the SDSS-IV MaNGA survey, Data Release 17 (https://www.sdss.org/dr17/).
`mangaRotCurves.py` is the course's rotating-disk model, provided by the instructor.
