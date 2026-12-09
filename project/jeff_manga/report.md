# Project report (two pages, due Wed Dec 9)

Jeff Peterson

## 1. What the project does

This project investigates whether stellar mass alone can explain how fast gas rotates in a galaxy. Using spectral data from MaNGA, the program constructs a rotation curve and compares a stellar disk model with one that also includes a dark matter halo. It repeats the analysis for different galaxies, producing figures, measurements, and a conclusion.

## 2. How it works

The program (manga_analysis.py) selects galaxies from the MaNGA catalog based on color, inclination, and data quality. The user can analyze a downloaded galaxy or find and download a new one.

The velocity_map.py module measures the shift in the H-alpha emission line to determine how fast gas is moving toward or away from us. The base_curve.py module fits the existing MaNGA rotating disk model (mangaRotCurves.py) to the velocity map. The fitted orientation allows the measured velocities to be converted into orbital speeds at different radii.

The disk_vs_halo.py module fits a thin exponential stellar disk and a disk with a pseudo-isothermal dark matter halo to the rotation curve. The two rotation speed contributions are added in quadrature. The program uses the catalog stellar mass and compares the fits using the Bayesian information criterion (BIC), which accounts for the additional parameters in the halo model.

The program explains each stage and presents its findings and figures. The analysis is not fully automated. The user visually checks the rotation curve and the halo fit before accepting a conclusion. These checks help catch problems that the automatic checks may miss. Rejected galaxies can still be saved for further investigation.

## 3. Results

The program successfully analyzed and saved results for 12 galaxies. Ten strongly supported a dark matter halo, while two were rejected because their rotation curves did not fit well enough to draw a conclusion. All measured and fitted values are saved in program/data/results.csv, and the figures are included separately.

The results support the halo model for the ten accepted galaxies. However, the models simplify the mass distribution of a galaxy, and neighboring spaxels are not independent measurements, so the strength of the statistical evidence may be overstated.

## 4. The extension

The original extension compares the mass models and estimates the halo contribution and uncertainty. The three notebooks were combined into a program that automates selection, downloads, fitting, and numerical checks using starting guesses drawn from each galaxy's data.

The program has two versions: manga_analysis.py runs in the terminal, and manga_app.py provides a Streamlit web interface. Both use the same analysis code. It uses Python 3.12 with NumPy, SciPy, Astropy, Pandas, Matplotlib, and Requests, plus Streamlit and Starlette for the web interface. Setup and running instructions are in program/README.md.

Each kept galaxy has a summary image and results file. A larger sample, including rejected galaxies, could help improve the selection process and the models.

## 5. AI-use log (graded)

While working through the three notebooks and developing the individual parts of the project, I primarily used Claude Code (Opus 5.5) to review my code, find mistakes, explain unfamiliar concepts, and help when I got stuck. I worked through the calculations, checked the figures, and adapted my galaxy selection code from earlier coursework. I corrected errors in the selector and decided which criteria should be used to select galaxies.

Once the individual pieces were working, I used Claude much more extensively to combine them into one program, automate starting guesses, troubleshoot errors, and develop a web app from the terminal version. I directed the design of the interface, the explanations presented to the user, and the checks used to evaluate the fits.

Several problems came up during development. Claude carried over the CSV catalog from my earlier assignment instead of using the FITS catalog. I noticed this and had it change the program to read the original catalog. The web app also crashed when selecting or downloading galaxies. Claude traced the issue to the PyArrow memory allocator and corrected it.

For 8079-12704, the program reported support for a halo even though the rotation curve did not fit. I noticed this in the plots and decided that the user should verify both fits before a conclusion is drawn. For 10520-12704, the check_fit function rejected a good fit because its reduced chi-squared was 0.195, below the lower limit of 0.2. We removed that limit after determining why the measurement errors were larger than the scatter. Claude also corrected issues with duplicate saved rows and missing summary images.

I ran the final program on 12 galaxies and evaluated the fits myself. I now understand why a better fit alone is insufficient evidence for a halo and why the reliability of the underlying measurements and models must be considered.

The exported Claude Code transcripts are included in logs/Master_Claude_Transcript.txt.