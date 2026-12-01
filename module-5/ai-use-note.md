# AI-use note

**Assignment:**
HW5: Exploring MaNGA Galaxy Data

**Prediction, written before I asked for anything** 
Step 1: The CSV will load into a DataFrame with rows and columns.

Step 2: The mean redshift should be between 0 and 0.2.

Step 3: Removing negative redshifts should bring the mean closer to 0.

Step 4: Higher mass galaxies will be found at higher redshifts.

Step 5: There will be a range of color values, but also invalid data.

Step 6: Removing invalid measurements should make the distribution clearer.

Step 7: The color-mass diagram should look similar to the color-magnitude diagram.

Step 9: The fitted line should have a positive slope.
After running: 
The slope of about 0.20 means that for every factor of 10 the mass increases the magnitudes are about 0.20 redder on average. 
The scatter of the residuals is 0.6 which seems a little high, but galaxies of similar mass can have vastly different stellar ages, which would account for the width of the red sequence.

Step 10: Blue galaxies should have lower masses and color values than red galaxies.

**What I asked the agent for** (one line per request):
What is my syntax for Step 2?
How do I filter out negative redshifts?
What should my plot ranges be for Step 4?
What did I mess up in Steps 5 and 6?
Are my plots actually showing two groups?
Why is my residual scatter so high in Step 9?
Complete the function in select_galaxies.py using my signature and docstring.
Add the main block to select_galaxies.py.
Check the entire notebook for errors.

**What I changed by hand:**
I fixed my axis limits, switched the order of the scatter plot arguments, and corrected my filters. I also added an upper color cutoff of 8 to reduce the residual scatter from 0.92 to 0.61.

**One "why" I asked, and the answer in my own words:**
I asked why the two groups of galaxies seemed so mixed together. There are two peaks in the color distribution, but there are still a lot of galaxies that fall somewhere in between. With so many overlapping points, it is hard to see where the galaxies are more concentrated.

**What the agent got wrong, and how I found out** 
Some of the initial plotting commands and filters needed corrections becasue they were in the wrong order and plotted empty plots. I went back with claude's help and found the order of the x and y axies were switched.

**What I still do not understand:**
I am still unsure how the covariance matrix is calculated.