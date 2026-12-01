def select_galaxies(df, color_min, color_max, mass_min, mass_max):
    """
    Select galaxies based on their color and mass.

    df is the DataFrame containing the galaxy data.
    color_min and color_max set the range of color values.
    mass_min and mass_max set the range of log mass values.

    Return a DataFrame with the selected galaxies, including
    their mangaid, plateifu, mass, and N, r, and i magnitudes.
    """
    import numpy as np

    # good sample: main-survey targets with valid N, r, i magnitudes (same cuts as Step 6)
    good = (df['mngtarg1'] > 0) & \
        (df['nsa_elpetro_absmag_N'] > -99) & \
        (df['nsa_elpetro_absmag_r'] > -99) & \
        (df['nsa_elpetro_absmag_i'] > -99) & \
        (df['nsa_elpetro_mass'] > 0)
    sample = df[good].copy()

    # N - i color and log10 of the mass (in solar masses)
    color = sample['nsa_elpetro_absmag_N'] - sample['nsa_elpetro_absmag_i']
    log_mass = np.log10(sample['nsa_elpetro_mass'])

    # keep galaxies inside the color-mass box
    in_box = (color >= color_min) & (color <= color_max) & \
        (log_mass >= mass_min) & (log_mass <= mass_max)
    selected = sample[in_box]

    # columns to return, with the b'...' wrapping stripped from the IDs
    cols = ['mangaid', 'plateifu', 'nsa_elpetro_mass',
            'nsa_elpetro_absmag_N', 'nsa_elpetro_absmag_r', 'nsa_elpetro_absmag_i']
    result = selected[cols].copy()
    result['mangaid'] = result['mangaid'].str.strip("b'")
    result['plateifu'] = result['plateifu'].str.strip("b'")
    return result