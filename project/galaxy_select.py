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
            'nsa_elpetro_absmag_N', 'nsa_elpetro_absmag_r', 'nsa_elpetro_absmag_i',
            'nsa_elpetro_ba', 'drp3qual', 'ifudesignsize', 'nsa_z']
    result = selected[cols].copy()
    result['mangaid'] = result['mangaid'].str.strip("b'")
    result['plateifu'] = result['plateifu'].str.strip("b'")
    return result


def rotation_candidates(df, color_min=2, color_max=3.5, mass_min=9.5, mass_max=11):
    """
    Blue galaxies from select_galaxies that are suitable for a rotation curve,
    best candidates first. Returns a DataFrame.
    """
    blue = select_galaxies(df, color_min, color_max, mass_min, mass_max)

    # TODO(human):
    #   1. keep tilted disks: 0.35 < nsa_elpetro_ba < 0.85
    #   2. keep good data: drp3qual == 0, and nsa_z > 0
    #   3. sort: ifudesignsize largest first, then |ba - 0.5| smallest first
    #   4. return the sorted DataFrame
    raise NotImplementedError("fill in the rotation-curve cuts")


if __name__ == "__main__":
    import pandas as pd
    from pathlib import Path

    # load the DRPall catalog (CSV lives in module-5)
    csv = Path(__file__).resolve().parent.parent / 'module-5' / 'drpall-v3_1_1.csv'
    drpall = pd.read_csv(csv)

    # blue cloud box: color 2-3.5, log mass 9.5-10
    blue = select_galaxies(drpall, 2, 3.5, 9.5, 10)
    # red sequence box: color 5-6.5, log mass 10.5-11
    red = select_galaxies(drpall, 5, 6.5, 10.5, 11)

    # print how many galaxies are in each box and their IDs
    print('Blue galaxies:', len(blue))
    print(blue[['mangaid', 'plateifu']].to_string(index=False))
    print('\nRed galaxies:', len(red))
    print(red[['mangaid', 'plateifu']].to_string(index=False))