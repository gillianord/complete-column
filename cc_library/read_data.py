#!/usr/bin/env python
# coding: utf-8


# In[ ]:


def compute_average_signal_strength(datasets):
    """Mean of available beam amplitude datasets (beams 1–3, and 4 when present)."""
    import numpy as np
    import pandas as pd

    beam_keys = [key for key in ("beam1", "beam2", "beam3", "beam4") if key in datasets]
    if not beam_keys:
        return None
    beams = [datasets[key] for key in beam_keys]
    stacked = np.stack([beam.values for beam in beams], axis=0)
    with np.errstate(invalid="ignore"):
        mean_vals = np.nanmean(stacked, axis=0)
    return pd.DataFrame(mean_vals, index=beams[0].index, columns=beams[0].columns)


def apply_nortek_gen2_bug_masks(datasets):
    """Replace known Nortek Gen2 sentinel velocity/direction values with NaN."""
    direction = datasets.get("direction")
    velocity = datasets.get("velocity")
    E = datasets.get("E")
    N = datasets.get("N")
    U = datasets.get("U1")
    if direction is None or velocity is None:
        return

    # Aquadopp profiler zcell gen 2 bug: direction 0° and velocity 0 m/s
    aqd_mask = (direction == 0) & (velocity == 0)
    if E is not None and N is not None and U is not None:
        aqd_mask = aqd_mask | ((E == 0) & (N == 0) & (U == 0))
    # AWAC gen 2 bug: direction 45° with near-zero velocity
    awac_mask = (direction == 45) & (velocity < 0.002)
    mask = aqd_mask | awac_mask

    datasets["direction"] = direction.mask(mask)
    datasets["velocity"] = velocity.mask(mask)
    if E is not None:
        datasets["E"] = E.mask(mask)
    if N is not None:
        datasets["N"] = N.mask(mask)
    if U is not None:
        datasets["U1"] = U.mask(mask)


def _as_float(value):
    from cc_library.numpy_utils import as_float

    return as_float(value)


def _as_int(value):
    from cc_library.numpy_utils import as_int

    return as_int(value)


def _as_numeric_grid(value):
    from cc_library.numpy_utils import as_numeric_array

    return as_numeric_array(value)


def _matlab_datenum_to_datetime(d):
    import datetime as dt

    d = _as_float(d)
    return (
        dt.datetime.fromordinal(int(d))
        + dt.timedelta(days=d % 1)
        - dt.timedelta(days=366)
    )


def _round_datetime_to_minute(t):
    import datetime as dt

    return t.replace(second=0, microsecond=0) + dt.timedelta(minutes=t.second >= 30)


def _timestamps_with_unique_fractions(times):
    """Keep sub-second precision only when whole seconds would not be unique."""
    whole_seconds = [t.replace(microsecond=0) for t in times]
    if len(set(whole_seconds)) == len(times):
        return _ensure_unique_datetimes(whole_seconds)
    return _ensure_unique_datetimes(times)


def _ensure_unique_datetimes(times):
    """Make datetime labels unique by adding microsecond offsets to duplicates."""
    import datetime as dt

    times = list(times)
    if len(times) <= 1:
        return times

    seen = {}
    unique = []
    for t in times:
        n = seen.get(t, 0)
        unique.append(t + dt.timedelta(microseconds=n))
        seen[t] = n + 1
    return unique


def _beam2xyz_from_config(config, prefix: str):
    """Return Average/Burst Beam2xyz matrix from a Nortek Config struct, or None."""
    from cc_library.numpy_utils import as_numeric_array

    key = f"{prefix}_Beam2xyz"
    try:
        value = config[key]
    except (KeyError, ValueError, TypeError):
        return None
    try:
        matrix = as_numeric_array(value[0][0])
    except (IndexError, TypeError, ValueError):
        try:
            matrix = as_numeric_array(value)
        except (TypeError, ValueError):
            return None
    if matrix.ndim != 2 or matrix.shape[0] < 3:
        return None
    return matrix


def _vtime_columns_to_datetimes(vtime):
    """Build datetimes from bin2mat Vtime (6 rows: year, month, day, hour, minute, second)."""
    import datetime as dt
    import numpy as np

    vtime = np.asarray(vtime, dtype=float)
    if vtime.ndim != 2 or vtime.shape[0] < 6:
        raise ValueError("Vtime must be a 6 x N matrix (year, month, day, hour, minute, second).")

    times = []
    for i in range(vtime.shape[1]):
        year, month, day, hour, minute, second = vtime[:6, i]
        sec_whole = int(np.floor(second))
        micro = int(round((second - sec_whole) * 1_000_000))
        if micro >= 1_000_000:
            sec_whole += 1
            micro -= 1_000_000
        times.append(
            dt.datetime(
                int(year), int(month), int(day), int(hour), int(minute), sec_whole, micro
            )
        )
    return times


def is_bin2mat_matlab(filepath):
    """True when the .mat file looks like a Nortek bin2mat legacy export."""
    from scipy.io import whosmat

    names = {name for name, _shape, _dtype in whosmat(filepath)}
    return "Vvel1" in names and "cellsize" in names and "blanking" in names


def read_bin2mat_matlab(filepath):
    """Load raw ADCP grids from a legacy Nortek bin2mat MATLAB export.

    Expected variables (depths x ensembles for grids; 1 x ensembles for aux):
    Vvel1/2/3 (ENU), Vamp1/2/3, Vheading/Vpitch/Vroll/Vtemperature/Vpressure,
    Vtime (6 x ensembles), cellsize, blanking.
    """
    import numpy as np
    import pandas as pd
    from scipy.io import loadmat, whosmat
    from cc_library.DMUV import WATERuv2dm

    available = {name for name, _shape, _dtype in whosmat(filepath)}
    required = ("Vvel1", "Vvel2", "Vvel3", "Vtime", "cellsize", "blanking")
    missing = [name for name in required if name not in available]
    if missing:
        raise ValueError(
            "Unsupported bin2mat MATLAB file: missing " + ", ".join(missing) + "."
        )

    optional = (
        "Vamp1",
        "Vamp2",
        "Vamp3",
        "Vamp4",
        "Vvel4",
        "Vheading",
        "Vpitch",
        "Vroll",
        "Vtemperature",
        "Vpressure",
        "coordsystem",
    )
    variable_names = [name for name in required + optional if name in available]
    # Load named variables only: some bin2mat files have a corrupt README char array.
    matlab_file = loadmat(filepath, variable_names=variable_names)

    if "coordsystem" in matlab_file:
        coords = str(np.asarray(matlab_file["coordsystem"]).reshape(-1)[0]).strip().upper()
        if coords and coords != "ENU":
            raise ValueError(
                f"bin2mat coordsystem is {coords!r}; only ENU (Vvel1/2/3 = East/North/Up) is supported."
            )

    cell_size = _as_float(matlab_file["cellsize"])
    blanking = _as_float(matlab_file["blanking"])
    date_obj = _timestamps_with_unique_fractions(
        _vtime_columns_to_datetimes(matlab_file["Vtime"])
    )

    vel_east = _as_numeric_grid(matlab_file["Vvel1"])
    n_cells = vel_east.shape[0]
    column_labels = [cell_size * (i + 1) + blanking for i in range(n_cells)]

    def _grid_from_depth_by_ensemble(values):
        # bin2mat stores rows=depths, columns=ensembles; CDP uses time x depth.
        return pd.DataFrame(values.T, index=date_obj, columns=column_labels)

    datasets = {
        "E": _grid_from_depth_by_ensemble(vel_east),
        "N": _grid_from_depth_by_ensemble(_as_numeric_grid(matlab_file["Vvel2"])),
        "U1": _grid_from_depth_by_ensemble(_as_numeric_grid(matlab_file["Vvel3"])),
    }
    if "Vvel4" in matlab_file:
        datasets["U2"] = _grid_from_depth_by_ensemble(_as_numeric_grid(matlab_file["Vvel4"]))

    amp_aliases = (("beam1", "Vamp1"), ("beam2", "Vamp2"), ("beam3", "Vamp3"), ("beam4", "Vamp4"))
    for key, matlab_name in amp_aliases:
        if matlab_name in matlab_file:
            datasets[key] = _grid_from_depth_by_ensemble(
                _as_numeric_grid(matlab_file[matlab_name])
            )

    signal_strength = compute_average_signal_strength(datasets)
    if signal_strength is not None:
        datasets["signal_strength"] = signal_strength

    d = np.zeros(datasets["E"].shape)
    m = np.zeros(datasets["E"].shape)
    for i in range(n_cells):
        dir_col, mag_col = WATERuv2dm(
            datasets["E"].iloc[:, i].to_numpy().ravel(),
            datasets["N"].iloc[:, i].to_numpy().ravel(),
        )
        d[:, i] = dir_col
        m[:, i] = mag_col
    datasets["direction"] = pd.DataFrame(d, index=date_obj, columns=column_labels)
    datasets["velocity"] = pd.DataFrame(m, index=date_obj, columns=column_labels)

    aux_aliases = {
        "Heading": "Vheading",
        "Pitch": "Vpitch",
        "Roll": "Vroll",
        "Temperature": "Vtemperature",
        "Pressure": "Vpressure",
    }
    aux = {}
    for key, matlab_name in aux_aliases.items():
        if matlab_name not in matlab_file:
            continue
        values = _as_numeric_grid(matlab_file[matlab_name]).reshape(-1)
        if values.size != len(date_obj):
            continue
        aux[key] = pd.Series(values, index=date_obj, name=key)
    auxiliary_data = pd.DataFrame({key: aux[key] for key in aux_aliases if key in aux})

    apply_nortek_gen2_bug_masks(datasets)
    return datasets, auxiliary_data, cell_size, blanking, None


def read_raw_matlab(filepath, orientation_up: bool = True):
    """Load grid datasets and optional auxiliary time-series from a raw matlab file."""
    import numpy as np
    import pandas as pd
    from scipy.io import loadmat
    from cc_library.DMUV import WATERuv2dm

    if is_bin2mat_matlab(filepath):
        return read_bin2mat_matlab(filepath)

    matlab_file = loadmat(filepath)
    
    if 'config' in matlab_file.keys():
        if 'dataAverageVelocityDF7' in matlab_file.keys():
            DATA = "dataAverageVelocityDF7"
        elif 'dataAverageVelocityDF3' in matlab_file.keys():
            DATA = "dataAverageVelocityDF3"
        matlab_timestamp = matlab_file[DATA]['dateTime'][0, 0]
        CONFIG_FIELDS = ["config", "getavgCs", "getavgBd", "getavgNc", "getavgNb"]
    elif 'Config' in matlab_file.keys():
        DATA = "Data"
        if 'Average_Time' in matlab_file["Data"][0,0].dtype.names:
            matlab_timestamp = matlab_file[DATA]['Average_Time'][0, 0]
            CONFIG_FIELDS = ["Config","Average_CellSize", "Average_BlankingDistance", "Average_NCells", "Average_NBeams"]
        elif 'Burst_Time' in matlab_file["Data"][0,0].dtype.names:
            matlab_timestamp = matlab_file[DATA]['Burst_Time'][0, 0]
            CONFIG_FIELDS = ["Config","Burst_CellSize", "Burst_BlankingDistance", "Burst_NCells", "Burst_NBeams"]
    else:
        raise ValueError(
            "Unsupported MATLAB file: expected 'config', 'Config', or bin2mat variables "
            "(Vvel1, cellsize, blanking)."
        )

    cell_size = _as_float(matlab_file[CONFIG_FIELDS[0]][CONFIG_FIELDS[1]])
    blanking = _as_float(matlab_file[CONFIG_FIELDS[0]][CONFIG_FIELDS[2]])
    nCells = _as_int(matlab_file[CONFIG_FIELDS[0]][CONFIG_FIELDS[3]])

    timestamp_values = np.asarray(matlab_timestamp).ravel()
    times = [_matlab_datenum_to_datetime(d) for d in timestamp_values]
    if "config" in matlab_file.keys():
        date_obj = _ensure_unique_datetimes(
            [_round_datetime_to_minute(t) for t in times]
        )
    else:
        # Burst sampling can be faster than 1 Hz; keep fractions of a second
        # when truncating to whole seconds would produce duplicate timestamps.
        date_obj = _timestamps_with_unique_fractions(times)
    
    column_labels = [cell_size * (i + 1) + blanking for i in range(nCells)]
    
    AUX_DATA_ALIASES = {
        "Heading": ["heading","Average_Heading","Burst_Heading"],
        "Pitch": ["pitch","Average_Pitch","Burst_Pitch"],
        "Roll": ["roll","Average_Roll","Burst_Roll"],
        "Temperature": ["temperature","Average_Temperature","Burst_Temperature"],
        "Pressure": ["pressure","Average_Pressure","Burst_Pressure"],
    }
    
    aux = {}
    field_names = matlab_file[DATA].dtype.names
    lookup = {name: name for name in field_names}
    for key, aliases in AUX_DATA_ALIASES.items():
        for alias in aliases:
            matlab_name = lookup.get(alias)
            if matlab_name is not None:
                values = _as_numeric_grid(matlab_file[DATA][matlab_name][0, 0]).reshape(-1)
                aux[key] = pd.Series(values, index=date_obj, name=key)
                break

    auxiliary_data = pd.DataFrame({key: aux[key] for key in AUX_DATA_ALIASES if key in aux})
    
    DATASET_ALIASES = {
        "velocity": ["velSpeed","Average_VelSpeed","Burst_VelSpeed"],
        "direction": ["velDirection","Average_VelDirection","Burst_VelDirection"],
        "E": ["velEast","Average_VelEast", "Burst_VelEast"],
        "N": ["velNorth","Average_VelNorth", "Burst_VelNorth"],
        "U1": ["velUp","velUp1","Average_VelUp","Average_VelUp1", "Burst_VelUp", "Burst_VelUp1"],
        "U2": ["velUp2","Average_VelUp2", "Burst_VelUp2"],
        "VB1": ["velBeam1","Average_VelBeam1", "Burst_VelBeam1"],
        "VB2": ["velBeam2","Average_VelBeam2", "Burst_VelBeam2" ],
        "VB3": ["velBeam3","Average_VelBeam3", "Burst_VelBeam3"],
        "VB4": ["velBeam4","Average_VelBeam4", "Burst_VelBeam4"],
        "beam1": ["ampBeam1","Average_AmpBeam1", "Burst_AmpBeam1"],
        "beam2": ["ampBeam2","Average_AmpBeam2", "Burst_AmpBeam2"],
        "beam3": ["ampBeam3","Average_AmpBeam3", "Burst_AmpBeam3"],
        "beam4": ["ampBeam4","Average_AmpBeam4", "Burst_AmpBeam4"],
        "cor1": ["corrBeam1","Average_CorBeam1", "Burst_CorBeam1"],
        "cor2": ["corrBeam2","Average_CorBeam2", "Burst_CorBeam2"],
        "cor3": ["corrBeam3","Average_CorBeam3", "Burst_CorBeam3"],
        "cor4": ["corrBeam4","Average_CorBeam4", "Burst_CorBeam4"],
    }
    datasets = {}
    
    for key, aliases in DATASET_ALIASES.items():
        for alias in aliases:
            matlab_name = lookup.get(alias)
            if matlab_name is not None:
                if 'config' in matlab_file.keys():
                    values = _as_numeric_grid(matlab_file[DATA][matlab_name][0, 0]).T
                    datasets[key] = pd.DataFrame(values, columns=column_labels, index=date_obj)
                    break
                else:
                    values = _as_numeric_grid(matlab_file[DATA][matlab_name][0, 0])
                    datasets[key] = pd.DataFrame(values, columns=column_labels, index=date_obj)
                    break

    signal_strength = compute_average_signal_strength(datasets)
    if signal_strength is not None:
        datasets["signal_strength"] = signal_strength

    if 'E' in datasets.keys() and 'velocity' not in datasets.keys():
        d = np.zeros(datasets['E'].shape)
        m = np.zeros(datasets['E'].shape)
        for i in range(nCells):
            dir_col, mag_col = WATERuv2dm(
                datasets["E"].iloc[:, i].to_numpy().ravel(),
                datasets["N"].iloc[:, i].to_numpy().ravel(),
            )
            d[:, i] = dir_col
            m[:, i] = mag_col
        datasets["direction"] = pd.DataFrame(d,index = date_obj, columns = column_labels)
        datasets["velocity"] = pd.DataFrame(m,index = date_obj, columns = column_labels)  

    T = None
    T_FIELDS = [
                ["getxfavgM11", "getxfavgM12", "getxfavgM13"],
                ["getxfavgM21", "getxfavgM22", "getxfavgM23"],
                ["getxfavgM31", "getxfavgM32", "getxfavgM33"],
                ["getxfavgM41", "getxfavgM42", "getxfavgM43"]
               ]


    if 'VB1' in datasets.keys()  and 'VB4' not in datasets.keys() and 'velocity' not in datasets.keys() and 'config' in matlab_file.keys():
        T = np.zeros((3, 3))
        for i in range(3):
            for j in range(3):
                T[i, j] = _as_float(matlab_file["config"][T_FIELDS[i][j]])
        beam2dm(datasets, auxiliary_data, T, reject_beam=0, orientation_up=orientation_up)

    if 'VB4' in datasets.keys() and 'velocity' not in datasets.keys() and 'config' in matlab_file.keys():
        T = np.zeros((4, 4))
        for i in range(4):
            for j in range(3):
                T[i, j] = _as_float(matlab_file["config"][T_FIELDS[i][j]])
        beam2dm(datasets, auxiliary_data, T, reject_beam=0, orientation_up=orientation_up)
    
    if 'Config' in matlab_file.keys() and 'VB1' in datasets.keys():
        # Beam2xyz lives on Config; pick Average/Burst from the loaded data mode.
        # Always retain T when VB1–VB3 are present so beam rejection stays available
        # even if ENU/velocity fields were already in the file.
        data_names = matlab_file["Data"][0, 0].dtype.names
        if "Average_Time" in data_names:
            prefix = "Average"
        elif "Burst_Time" in data_names:
            prefix = "Burst"
        else:
            prefix = None
        if prefix is not None:
            T = _beam2xyz_from_config(matlab_file["Config"], prefix)
        if T is None:
            # Legacy fallback: some exports listed Beam2xyz under Data dtype names.
            if "Average_Beam2xyz" in data_names:
                T = _beam2xyz_from_config(matlab_file["Config"], "Average")
            elif "Burst_Beam2xyz" in data_names:
                T = _beam2xyz_from_config(matlab_file["Config"], "Burst")
        if T is not None and "velocity" not in datasets.keys():
            beam2dm(datasets, auxiliary_data, T, reject_beam=0, orientation_up=orientation_up)
    
    apply_nortek_gen2_bug_masks(datasets)
          
    return datasets, auxiliary_data, cell_size, blanking, T

def _vertical_constraint_row(F, beam_index):
    """Pick U1=0 (row 2) or U2=0 (row 3) for 4-beam rejection.

    On 4-beam instruments Z1/U1 is derived from beams 1 and 3, while Z2/U2
    uses beams 2 and 4. The rejected beam must be solved from the vertical
    row where it actually contributes (|F[row, beam]| is largest).
    """
    if abs(F[3, beam_index]) > abs(F[2, beam_index]):
        return 3
    return 2


def _solve_rejected_beam_4(F, reject_beam, beam_velocities):
    """Return E, N, U1 after rejecting one beam on a 4-beam instrument."""
    import numpy as np

    k = reject_beam - 1
    v = np.asarray(beam_velocities, dtype=float)
    r = _vertical_constraint_row(F, k)
    others = [idx for idx in range(4) if idx != k]
    rejected = -sum(F[r, idx] * v[idx] for idx in others) / F[r, k]
    full = v.copy()
    full[k] = rejected
    return F[0] @ full, F[1] @ full, F[2] @ full, rejected

def beam2dm(datasets, auxiliary_data, T, reject_beam = 0, orientation_up = True):
    """
    Takes beam velocities and a transformation matrix and calculates datasets for and East, 
    North and Up velocities when reject_beam = 0 (default is no beam rejection).
    When a selected beam is rejected, velocities are calculated with a with the remaining beams. 
    When there are 2 remaining beams the horizontal velocity and direction are derived from East and North velocity. 
    When there are 3 remaining beams velocities, Up1 is also derived and Up2 when no beams are rejected and there are 4 beams.  
    """
    import numpy as np
    import pandas as pd
    from cc_library.DMUV import WATERuv2dm

    Vb1_df = datasets['VB1']
    Vb1 = Vb1_df.values
    Vb2 = datasets['VB2'].values
    Vb3 = datasets['VB3'].values
    index = Vb1_df.index
    columns = Vb1_df.columns
    
    E = np.zeros(Vb1.shape)
    N = np.zeros(Vb1.shape)
    U1 = np.zeros(Vb1.shape)
    b1 = np.zeros(Vb1.shape)
    b2 = np.zeros(Vb1.shape)
    b3 = np.zeros(Vb1.shape)

    if 'VB4' in datasets.keys():# and reject_beam == 0:
        Vb4 = datasets['VB4'].values
        U2 = np.zeros(Vb1.shape)
        b4 = np.zeros(Vb1.shape)

    for i in range(Vb1.shape[0]):
        heading = _as_float(auxiliary_data["Heading"].iloc[i])
        pitch = _as_float(auxiliary_data["Pitch"].iloc[i])
        roll = _as_float(auxiliary_data["Roll"].iloc[i])

        F = transmatrix(heading,pitch,roll,T, orientation_up)
            
        for j in range(Vb1.shape[1]):
            if 'VB4' in datasets.keys():
                beam_velocities = np.array([Vb1[i,j], Vb2[i,j], Vb3[i,j], Vb4[i,j]])
            else:
                beam_velocities = np.array([Vb1[i,j], Vb2[i,j], Vb3[i,j]])

            if  reject_beam == 0:
                enu = F @ beam_velocities
                E[i, j] = _as_float(enu[0])
                N[i, j] = _as_float(enu[1])
                U1[i, j] = _as_float(enu[2])
                if 'VB4' in datasets.keys():
                    U2[i, j] = _as_float(enu[3])

            #3 beam options
            elif reject_beam == 1 and 'VB4' not in datasets.keys():    # use beams 2 and 3
                b1[i, j] = -(F[2, 1] * Vb2[i, j] + F[2, 2] * Vb3[i, j]) / F[2, 0]
                E[i, j] = F[0, 1] * Vb2[i, j] + F[0, 2] * Vb3[i, j] + F[0, 0] * b1[i, j]
                N[i, j] = F[1, 1] * Vb2[i, j] + F[1, 2] * Vb3[i, j] + F[1, 0] * b1[i, j]

            elif reject_beam == 2 and 'VB4' not in datasets.keys():    # use beams 1 and 3
                b2[i, j] = -(F[2, 0] * Vb1[i, j] + F[2, 2] * Vb3[i, j]) / F[2, 1]
                E[i, j] = F[0, 0] * Vb1[i, j] + F[0, 2] * Vb3[i, j] + F[0, 1] * b2[i, j]
                N[i, j] = F[1, 0] * Vb1[i, j] + F[1, 2] * Vb3[i, j] + F[1, 1] * b2[i, j]

            elif reject_beam == 3 and 'VB4' not in datasets.keys():      # use beams 1 and 2
                b3[i, j] = -(F[2, 0] * Vb1[i, j] + F[2, 1] * Vb2[i, j]) / F[2, 2]
                E[i, j] = F[0, 0] * Vb1[i, j] + F[0, 1] * Vb2[i, j] + F[0, 2] * b3[i, j]
                N[i, j] = F[1, 0] * Vb1[i, j] + F[1, 1] * Vb2[i, j] + F[1, 2] * b3[i, j]

            #4 beam options — use U1 or U2 zero constraint depending on beam geometry
            elif reject_beam in (1, 2, 3, 4) and 'VB4' in datasets.keys():
                e_val, n_val, u1_val, rejected = _solve_rejected_beam_4(
                    F, reject_beam, beam_velocities,
                )
                E[i, j] = e_val
                N[i, j] = n_val
                U1[i, j] = u1_val
                if reject_beam == 1:
                    b1[i, j] = rejected
                elif reject_beam == 2:
                    b2[i, j] = rejected
                elif reject_beam == 3:
                    b3[i, j] = rejected
                else:
                    b4[i, j] = rejected
            
    D = np.zeros(Vb1.shape)
    M = np.zeros(Vb1.shape)                 
    for i in range(E.shape[1]):
        dir_col, mag_col = WATERuv2dm(E[:, i].ravel(), N[:, i].ravel())
        D[:, i] = dir_col
        M[:, i] = mag_col

    datasets["E"] = pd.DataFrame(E, index=index, columns=columns)
    datasets["N"] = pd.DataFrame(N, index=index, columns=columns)
    datasets["velocity"] = pd.DataFrame(M, index=index, columns=columns)
    datasets["direction"] = pd.DataFrame(D, index=index, columns=columns)

    if 'VB4' in datasets.keys() or reject_beam == 0:
        datasets["U1"] = pd.DataFrame(U1, index=index, columns=columns)
    else:
        datasets.pop("U1", None)

    if 'VB4' in datasets.keys() and reject_beam == 0:
        datasets["U2"] = pd.DataFrame(U2, index=index, columns=columns)
    else:
        datasets.pop("U2", None)

def transmatrix(heading,pitch,roll,T, orientation_up = True):
    import numpy as np
    
    # Work on a copy so the caller's beam transform is never mutated
    # (orientation flips must not accumulate across ensembles or Apply clicks).
    T_work = np.array(T, dtype=float, copy=True)

    K = T_work.shape[0] # Number of rows in T
    
    # If instrument is pointing down (orientation_up = False)
    # rows 2 and 3 must change sign
    if orientation_up == False:
        T_work[1, :] = -T_work[1, :]
        T_work[2, :] = -T_work[2, :]
        if K == 4:
            T_work[3, :] = -T_work[3, :]
    
    # Convert to radians
    hdg = np.radians(heading - 90)  
    # Adjust heading by -90 degrees due to orientation of x
    pch = np.radians(pitch)
    rll = np.radians(roll)
    
    # Heading matrix
    H = np.array([
        [ np.cos(hdg),  np.sin(hdg), 0],
        [-np.sin(hdg),  np.cos(hdg), 0],
        [          0,           0,   1]
    ])
    
    # Tilt matrix (Pitch and Roll combined)
    P = np.array([
        [ np.cos(pch), -np.sin(pch)*np.sin(rll), -np.cos(rll)*np.sin(pch)],
        [         0,             np.cos(rll),             -np.sin(rll)],
        [ np.sin(pch),  np.sin(rll)*np.cos(pch),  np.cos(pch)*np.cos(rll)]
    ])

    # Final transformation matrix from XYZ to ENU for 3 beams
    xyz2enu = H @ P
    
    # Extend matrix
    if K == 4:
        xyz2enu_full = np.zeros((4, 4))
        xyz2enu_full[:3, :3] = xyz2enu

        # Apply the same operations
        xyz2enu_full[0, 2] /= 2
        xyz2enu_full[0, 3] = xyz2enu_full[0, 2]
        xyz2enu_full[1, 2] /= 2
        xyz2enu_full[1, 3] = xyz2enu_full[1, 2]

        # Duplicate row 3 into row 4
        xyz2enu_full[3, :] = xyz2enu_full[2, :]

        # Modify 3rd and 4th rows as described
        xyz2enu_full[2, 3] = 0
        xyz2enu_full[3, 3] = xyz2enu_full[2, 2]
        xyz2enu_full[3, 2] = 0

        xyz2enu=xyz2enu_full
        
    # combine with T
    F = xyz2enu @ T_work
    return F

def read_sections_from_hdr(filepath, separator_line="---------------------------------------------------------------------"):
    """
    Reads a text file and splits its content into sections based on a separator line.
    Input:filepath (str): The path to the text file.
        separator_line (str): The string representing the separator line. Default set to dashes in .hdr files.
    Output: list: A list of strings, where each string represents a section of the file.
              Empty lines and leading/trailing whitespace are removed from sections.
    """
    sections = []
    current_section_lines = []

    with open(filepath, 'r') as file:
        for line in file:
            stripped_line = line.strip()  # Remove leading/trailing whitespace and newline characters 

            if stripped_line == separator_line:
                # A separator line is found, so a section ends
                if current_section_lines:  # Add the accumulated lines as a section if not empty
                    sections.append("\n".join(current_section_lines))
                current_section_lines = []  # Reset for the next section
            else:
                # Accumulate lines within the current section
                current_section_lines.append(stripped_line)

    # Add the last section if there are remaining lines after the last separator
    if current_section_lines:
        sections.append("\n".join(current_section_lines))

    return sections

def read_nortek_prf_wpr_data(file_path):
    """Load grid datasets from Nortek .prf/.wpr text exports (.hdr, .sen, .a*, .v*)."""
    import os
    import numpy as np
    import pandas as pd
    from datetime import datetime, timedelta
    from cc_library.DMUV import WATERuv2dm

    file_name = os.path.basename(file_path)
    basename = os.path.splitext(file_name)[0]
    directory = os.path.dirname(file_path) or "."

    def companion(ext):
        return os.path.join(directory, f"{basename}.{ext}")

    required = ["hdr", "sen", "a1", "a2", "a3", "v1", "v2", "v3"]
    missing = [ext for ext in required if not os.path.isfile(companion(ext))]
    if missing:
        raise FileNotFoundError(
            "Missing companion files for "
            f"{basename}: {', '.join('.' + ext for ext in missing)}"
        )

    file_sections = read_sections_from_hdr(companion("hdr"))
    nCells = int(file_sections[2].strip().split("\n")[1][-2:])
    cell_size = float(file_sections[2].strip().split("\n")[2][-6:-3]) / 100  # cm to m
    blanking = float(file_sections[2].strip().split("\n")[6][-6:-2])
    distance = np.arange(blanking + cell_size, blanking + cell_size * nCells + 1, cell_size)

    columns = [
        "m", "d", "Y", "H", "M", "S", "ec", "sc", "bv", "ss",
        "Heading", "Pitch", "Roll", "Pressure", "Temperature", "i1", "i2",
    ]
    aux_raw = pd.read_csv(companion("sen"), sep=r"\s+", header=None, names=columns)

    date_obj = [
        datetime(
            _as_int(aux_raw.Y[i]),
            _as_int(aux_raw.m[i]),
            _as_int(aux_raw.d[i]),
            _as_int(aux_raw.H[i]),
            _as_int(aux_raw.M[i]),
        )
        + timedelta(seconds=_as_float(aux_raw.S[i]))
        for i in range(len(aux_raw))
    ]
    # Keep fractions of a second when sampling is faster than 1 Hz so timestamps stay unique.
    date_obj = _timestamps_with_unique_fractions(date_obj)

    auxiliary_data = pd.DataFrame(
        {
            "Heading": aux_raw.Heading.values,
            "Pitch": aux_raw.Pitch.values,
            "Roll": aux_raw.Roll.values,
            "Temperature": aux_raw.Temperature.values,
            "Pressure": aux_raw.Pressure.values,
        },
        index=date_obj,
    )

    a1 = pd.read_csv(companion("a1"), sep=r"\s+", header=None, names=distance)
    a2 = pd.read_csv(companion("a2"), sep=r"\s+", header=None, names=distance)
    a3 = pd.read_csv(companion("a3"), sep=r"\s+", header=None, names=distance)
    v1 = pd.read_csv(companion("v1"), sep=r"\s+", header=None, names=distance)
    v2 = pd.read_csv(companion("v2"), sep=r"\s+", header=None, names=distance)
    v3 = pd.read_csv(companion("v3"), sep=r"\s+", header=None, names=distance)

    for col in a1.select_dtypes(include=["object"]).columns:
        a1[col] = a1[col].str.strip()
        a2[col] = a2[col].str.strip()
        a3[col] = a3[col].str.strip()
        v1[col] = v1[col].str.strip()
        v2[col] = v2[col].str.strip()
        v3[col] = v3[col].str.strip()

    a1.index = date_obj
    a2.index = date_obj
    a3.index = date_obj
    v1.index = date_obj
    v2.index = date_obj
    v3.index = date_obj

    ss = (a1 + a2 + a3) / 3

    d = np.zeros(v1.shape)
    m = np.zeros(v1.shape)
    for i in range(nCells):
        dir_col, mag_col = WATERuv2dm(
            v1.iloc[:, i].to_numpy().ravel(),
            v2.iloc[:, i].to_numpy().ravel(),
        )
        d[:, i] = dir_col
        m[:, i] = mag_col
    direction = pd.DataFrame(d, index=date_obj, columns=v1.columns)
    velocity = pd.DataFrame(m, index=date_obj, columns=v1.columns)

    datasets = {
        "beam1": a1,
        "beam2": a2,
        "beam3": a3,
        "signal_strength": ss,
        "E": v1,
        "N": v2,
        "U1": v3,
        "direction": direction,
        "velocity": velocity,
    }
    apply_nortek_gen2_bug_masks(datasets)

    return datasets, auxiliary_data, cell_size, blanking


_PROCESSED_MATLAB_GRID_ALIASES = {
    "velocity": ("velocity", "velocidad"),
    "direction": ("direction", "direccion"),
    "E": ("e", "east"),
    "N": ("n", "north"),
    "U1": ("u1", "up1"),
    "U2": ("u2", "up2"),
    "VB1": ("velocity_beam1", "vb1", "velbeam1"),
    "VB2": ("velocity_beam2", "vb2", "velbeam2"),
    "VB3": ("velocity_beam3", "vb3", "velbeam3"),
    "VB4": ("velocity_beam4", "vb4", "velbeam4"),
    "signal_strength": ("signal_strength", "average_signal_strength"),
    "beam1": ("beam1",),
    "beam2": ("beam2",),
    "beam3": ("beam3",),
    "beam4": ("beam4",),
    "cor1": ("cor1",),
    "cor2": ("cor2",),
    "cor3": ("cor3",),
    "cor4": ("cor4",),
}
_PROCESSED_MATLAB_AUX_FIELDS = ("Heading", "Pitch", "Roll", "Temperature", "Pressure")


def _matlab_lookup(matlab_file):
    return {name.lower(): name for name in matlab_file.keys() if not str(name).startswith("__")}


def _matlab_numeric_array(value):
    from cc_library.numpy_utils import as_numeric_array

    return as_numeric_array(value)


def _orient_grid(values, n_times, n_depths, name):
    if values.ndim == 1:
        if n_depths == 1 and values.size == n_times:
            return values.reshape(n_times, 1)
        if n_times == 1 and values.size == n_depths:
            return values.reshape(1, n_depths)
        raise ValueError(f"{name} has shape {values.shape}, expected ({n_times}, {n_depths}).")
    if values.shape == (n_times, n_depths):
        return values
    if values.shape == (n_depths, n_times):
        return values.T
    raise ValueError(f"{name} has shape {values.shape}, expected ({n_times}, {n_depths}).")


def load_processed_matlab(filepath):
    """Load processed grid datasets exported by cdp (MATLAB). Returns datasets, auxiliary_df."""
    import numpy as np
    import pandas as pd
    from scipy.io import loadmat

    matlab_file = loadmat(filepath, squeeze_me=False, struct_as_record=True)
    lookup = _matlab_lookup(matlab_file)

    if "config" in matlab_file or "Config" in matlab_file:
        raise ValueError(
            "This looks like a raw ADCP MATLAB file. Use Load Raw Data instead."
        )
    if "Vvel1" in matlab_file and "cellsize" in matlab_file:
        raise ValueError(
            "This looks like a legacy bin2mat MATLAB file. Use Load Raw Data instead."
        )

    ts_key = lookup.get("timestamp") or lookup.get("time")
    vel_key = lookup.get("velocity") or lookup.get("velocidad")
    if ts_key is None or vel_key is None:
        raise ValueError(
            "Processed MATLAB file must contain 'timestamp' and 'velocity' matrices."
        )

    timestamps = _matlab_numeric_array(matlab_file[ts_key]).reshape(-1)
    date_obj = _timestamps_with_unique_fractions(
        [_matlab_datenum_to_datetime(d) for d in timestamps]
    )
    n_times = len(date_obj)

    velocity_values = _matlab_numeric_array(matlab_file[vel_key])
    depth_key = lookup.get("depths") or lookup.get("depth")
    if depth_key is not None:
        depths = _matlab_numeric_array(matlab_file[depth_key]).reshape(-1)
    elif velocity_values.ndim == 2:
        n_depths = (
            velocity_values.shape[1]
            if velocity_values.shape[0] == n_times
            else velocity_values.shape[0]
        )
        depths = np.arange(n_depths, dtype=float)
    else:
        depths = np.array([0.0], dtype=float)
    n_depths = len(depths)

    datasets = {}
    for key, aliases in _PROCESSED_MATLAB_GRID_ALIASES.items():
        mat_key = None
        for alias in (key,) + tuple(aliases):
            mat_key = lookup.get(alias.lower())
            if mat_key is not None:
                break
        if mat_key is None:
            continue
        values = _orient_grid(
            _matlab_numeric_array(matlab_file[mat_key]),
            n_times,
            n_depths,
            mat_key,
        )
        datasets[key] = pd.DataFrame(values, index=date_obj, columns=depths)

    if "velocity" not in datasets:
        raise ValueError("Processed MATLAB file is missing a velocity matrix.")

    apply_nortek_gen2_bug_masks(datasets)

    aux = {}
    for field in _PROCESSED_MATLAB_AUX_FIELDS:
        mat_key = lookup.get(field.lower())
        if mat_key is None:
            continue
        values = _matlab_numeric_array(matlab_file[mat_key]).reshape(-1)
        if values.size != n_times:
            continue
        aux[field] = values
    auxiliary_df = pd.DataFrame(aux, index=date_obj) if aux else None

    return datasets, auxiliary_df


def resolve_sheet_name(sheet_names, aliases):
    lookup = {name.lower(): name for name in sheet_names}
    for alias in aliases:
        match = lookup.get(alias.lower())
        if match is not None:
            return match
    return None


def _load_sheet(filepath, sheet_name):
    import pandas as pd

    df = pd.read_excel(filepath, sheet_name, index_col=0)
    return df.apply(pd.to_numeric, errors="coerce")


def _load_auxiliary_sheet(filepath, sheet_name):
    import pandas as pd
    from cc_library.constants import AUXILIARY_FIELDS

    df = pd.read_excel(filepath, sheet_name, index_col=0)
    lookup = {str(col).lower().strip(): col for col in df.columns}
    data = {}
    for field in AUXILIARY_FIELDS:
        source_col = lookup.get(field.lower())
        if source_col is not None:
            data[field] = pd.to_numeric(df[source_col], errors="coerce")
    if not data:
        return None
    return pd.DataFrame(data, index=df.index)


def load_excel_datasets(filepath: str):
    """Load grid datasets and optional auxiliary time-series from a multi-sheet Excel file."""
    import pandas as pd
    from cc_library.constants import AUXILIARY_SHEET_ALIASES, SHEET_ALIASES

    excel_file = pd.ExcelFile(filepath)
    datasets = {}

    for key, aliases in SHEET_ALIASES.items():
        sheet_name = resolve_sheet_name(excel_file.sheet_names, aliases)
        if sheet_name is not None:
            datasets[key] = _load_sheet(filepath, sheet_name)

    if "velocity" not in datasets:
        raise ValueError("Sheet 'velocity' / 'Velocidad' not found in the selected file.")

    auxiliary_df = None
    aux_sheet = resolve_sheet_name(excel_file.sheet_names, AUXILIARY_SHEET_ALIASES)
    if aux_sheet is not None:
        auxiliary_df = _load_auxiliary_sheet(filepath, aux_sheet)

    apply_nortek_gen2_bug_masks(datasets)

    return datasets, auxiliary_df


def load_raw_data(filepath: str, orientation_up: bool = True):
    """Load raw ADCP data from MATLAB, Excel, or Nortek .prf/.wpr text exports.

    MATLAB files may be raw ADCP exports (with config/Config), legacy Nortek
    bin2mat exports (Vvel*/Vamp*/Vtime), or the processed grid format written
    by Export processed data to matlab.

    Returns datasets, auxiliary_df, cell_size, blanking, and optional beam-to-xyz
    transform matrix T (present when beam velocities allow beam2dm recalculation).
    """
    import os
    from cc_library.plot_helpers import infer_adcp_cell_config_from_columns

    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".mat":
        from scipy.io import whosmat

        matlab_keys = {name for name, _shape, _dtype in whosmat(filepath)}
        if (
            "config" in matlab_keys
            or "Config" in matlab_keys
            or ("Vvel1" in matlab_keys and "cellsize" in matlab_keys and "blanking" in matlab_keys)
        ):
            return read_raw_matlab(filepath, orientation_up=orientation_up)
        datasets, auxiliary_df = load_processed_matlab(filepath)
        cell_size, blanking = infer_adcp_cell_config_from_columns(
            datasets["velocity"].columns
        )
        return datasets, auxiliary_df, cell_size, blanking, None
    if ext in (".xlsx", ".xls"):
        datasets, auxiliary_df = load_excel_datasets(filepath)
        cell_size, blanking = infer_adcp_cell_config_from_columns(datasets["velocity"].columns)
        return datasets, auxiliary_df, cell_size, blanking, None
    if ext in (".prf", ".wpr", ".hdr"):
        datasets, auxiliary_df, cell_size, blanking = read_nortek_prf_wpr_data(filepath)
        return datasets, auxiliary_df, cell_size, blanking, None
    raise ValueError(
        f"Unsupported raw data file type: {ext!r}. "
        "Use .mat, .xlsx, .prf, .wpr, or .hdr."
    )


_CONCATENABLE_EXTENSIONS = (".mat", ".xlsx", ".xls")


def _numbered_file_stem(filepath: str):
    """Return (name_prefix, trailing_int) when the basename ends in digits, else None."""
    import os
    import re

    stem = os.path.splitext(os.path.basename(filepath))[0]
    match = re.fullmatch(r"(.*?)(\d+)", stem)
    if match is None or not match.group(1):
        return None
    return match.group(1), int(match.group(2))


def _sort_consecutive_numbered_paths(filepaths, *, kind="data"):
    """Validate and sort multi-file paths that share a stem ending in 1, 2, 3, ..."""
    import os

    paths = [os.path.normpath(p) for p in filepaths if p]
    if len(paths) < 2:
        raise ValueError(
            f"At least two files are required for consecutive {kind} concatenation."
        )

    extensions = {os.path.splitext(p)[1].lower() for p in paths}
    if len(extensions) != 1:
        raise ValueError("All selected files must have the same extension.")
    ext = next(iter(extensions))
    if ext not in _CONCATENABLE_EXTENSIONS:
        raise ValueError(
            "Concatenating consecutive parts is only supported for MATLAB (.mat) "
            "or Excel (.xlsx) files."
        )

    parsed = []
    for path in paths:
        parts = _numbered_file_stem(path)
        if parts is None:
            raise ValueError(
                f"Filename must end with a number to concatenate consecutive parts:\n"
                f"{os.path.basename(path)}"
            )
        parsed.append((parts[0], parts[1], path))

    prefixes = {prefix for prefix, _number, _path in parsed}
    if len(prefixes) != 1:
        raise ValueError(
            "Selected files must share the same name except for the trailing number "
            "(e.g. site1.mat, site2.mat)."
        )

    numbers = [number for _prefix, number, _path in parsed]
    if len(set(numbers)) != len(numbers):
        raise ValueError("Selected files have duplicate trailing numbers.")

    parsed.sort(key=lambda item: item[1])
    return [path for _prefix, _number, path in parsed], parsed[0][0]


def _velocity_time_bounds(datasets):
    import pandas as pd

    velocity = datasets.get("velocity")
    if velocity is None or velocity.empty:
        raise ValueError("No velocity data found in one of the selected files.")
    index = pd.DatetimeIndex(pd.to_datetime(velocity.index))
    if len(index) == 0:
        raise ValueError("No velocity data found in one of the selected files.")
    return index[0], index[-1], index


def _assert_consecutive_time_order(datasets_list, filepaths):
    """Ensure numbered parts are in increasing time order before concatenation.

    Gaps between parts are allowed (e.g. burst schedules); ``fill_time_gaps``
    handles them after loading. Overlap or reverse order raises ValueError.
    """
    import os

    bounds = []
    for datasets in datasets_list:
        start, end, _index = _velocity_time_bounds(datasets)
        bounds.append((start, end))

    for i in range(len(bounds) - 1):
        _start_i, end_i = bounds[i]
        start_j, _end_j = bounds[i + 1]
        name_i = os.path.basename(filepaths[i])
        name_j = os.path.basename(filepaths[i + 1])
        if start_j <= end_i:
            raise ValueError(
                "Selected files are not in time order for concatenation:\n"
                f"{name_i} ends at {end_i},\n"
                f"{name_j} starts at {start_j}."
            )


def _concatenate_dataset_dicts(datasets_list, auxiliary_list):
    """Concatenate grid datasets and auxiliary frames along the time axis."""
    import pandas as pd

    key_sets = [set(datasets.keys()) for datasets in datasets_list]
    common_keys = set.intersection(*key_sets)
    if "velocity" not in common_keys:
        raise ValueError("All selected files must contain a velocity dataset.")

    ref_columns = list(datasets_list[0]["velocity"].columns)
    for datasets in datasets_list:
        if list(datasets["velocity"].columns) != ref_columns:
            raise ValueError(
                "Consecutive files have different depth/cell columns and cannot be concatenated."
            )

    concatenated = {}
    for key in sorted(common_keys):
        frames = [datasets[key] for datasets in datasets_list]
        ref_key_columns = list(frames[0].columns)
        for frame in frames:
            if list(frame.columns) != ref_key_columns:
                raise ValueError(
                    f"Dataset {key!r} has incompatible columns across consecutive files."
                )
        concatenated[key] = pd.concat(frames, axis=0)

    aux_frames = [
        auxiliary_df
        for auxiliary_df in auxiliary_list
        if auxiliary_df is not None and not auxiliary_df.empty
    ]
    auxiliary_df = pd.concat(aux_frames, axis=0) if aux_frames else None
    return concatenated, auxiliary_df


def _concatenate_raw_loads(loads):
    """Concatenate already-validated consecutive raw loads along the time axis."""
    import numpy as np

    if len(loads) == 1:
        return loads[0]

    cell_size = loads[0][2]
    blanking = loads[0][3]
    beam_transform = loads[0][4]
    for _datasets, _aux, cell_i, blank_i, transform_i in loads[1:]:
        if cell_i != cell_size or blank_i != blanking:
            raise ValueError(
                "Consecutive files have different cell size / blanking and cannot be concatenated."
            )
        if beam_transform is None and transform_i is not None:
            beam_transform = transform_i
        elif (
            beam_transform is not None
            and transform_i is not None
            and not np.array_equal(np.asarray(beam_transform), np.asarray(transform_i))
        ):
            raise ValueError(
                "Consecutive files have different beam transforms and cannot be concatenated."
            )

    concatenated, auxiliary_df = _concatenate_dataset_dicts(
        [datasets for datasets, _aux, _c, _b, _t in loads],
        [auxiliary_df for _datasets, auxiliary_df, _c, _b, _t in loads],
    )
    return concatenated, auxiliary_df, cell_size, blanking, beam_transform


def load_raw_data_files(filepaths, orientation_up: bool = True):
    """Load one raw file, or concatenate consecutive numbered MATLAB/Excel parts.

    When multiple paths are given they must share the same basename except for a
    trailing 1, 2, 3, ... and must be in matching time order. Gaps between or
    within parts are left for ``fill_time_gaps`` after loading.
    """
    paths = [p for p in filepaths if p]
    if not paths:
        raise ValueError("No file selected.")
    if len(paths) == 1:
        return load_raw_data(paths[0], orientation_up=orientation_up)

    sorted_paths, _prefix = _sort_consecutive_numbered_paths(paths, kind="raw")
    loads = [load_raw_data(path, orientation_up=orientation_up) for path in sorted_paths]
    _assert_consecutive_time_order([datasets for datasets, *_rest in loads], sorted_paths)
    return _concatenate_raw_loads(loads)


def fill_time_gaps(datasets, auxiliary_df=None, *, gap_factor=1.5):
    """Insert all-NaN ensembles where the time index skips expected steps.

    Infers the sampling interval as the median positive difference between
    consecutive timestamps on the velocity index. Gaps larger than
    ``gap_factor`` times that interval are filled so the series is continuous.

    Returns
    -------
    datasets, auxiliary_df, gap_info
        ``gap_info`` is None when nothing was inserted; otherwise a dict with
        ``step``, ``n_gaps``, ``n_inserted``, and ``gaps`` (list of dicts with
        ``after``, ``before``, ``missing``, ``duration``).
    """
    import numpy as np
    import pandas as pd

    if not datasets or "velocity" not in datasets:
        return datasets, auxiliary_df, None

    velocity = datasets["velocity"]
    if velocity is None or velocity.empty or len(velocity.index) < 2:
        return datasets, auxiliary_df, None

    try:
        ref_index = pd.DatetimeIndex(pd.to_datetime(velocity.index))
    except (TypeError, ValueError):
        return datasets, auxiliary_df, None

    # Align working copies to a sorted datetime index without mutating inputs.
    datasets = {
        key: df.copy() if df.index.equals(velocity.index) else df.reindex(velocity.index)
        for key, df in datasets.items()
    }
    for df in datasets.values():
        df.index = ref_index
    if auxiliary_df is not None:
        auxiliary_df = auxiliary_df.reindex(velocity.index).copy()
        auxiliary_df.index = ref_index

    if not ref_index.is_monotonic_increasing:
        order = np.argsort(ref_index.values)
        datasets = {key: df.iloc[order] for key, df in datasets.items()}
        if auxiliary_df is not None:
            auxiliary_df = auxiliary_df.iloc[order]
        ref_index = datasets["velocity"].index

    diffs = pd.Series(ref_index).diff().iloc[1:]
    positive = diffs[diffs > pd.Timedelta(0)]
    if positive.empty:
        return datasets, auxiliary_df, None

    step = positive.median()
    if not isinstance(step, pd.Timedelta) or step <= pd.Timedelta(0):
        return datasets, auxiliary_df, None

    threshold = step * float(gap_factor)
    new_timestamps = [ref_index[0]]
    gaps = []
    n_inserted = 0

    for i in range(1, len(ref_index)):
        t_prev = ref_index[i - 1]
        t_cur = ref_index[i]
        delta = t_cur - t_prev
        if delta > threshold:
            n_steps = int(round(delta / step))
            n_missing = max(n_steps - 1, 0)
            inserted = []
            for k in range(1, n_missing + 1):
                ts = t_prev + step * k
                if ts >= t_cur:
                    break
                inserted.append(ts)
            if inserted:
                gaps.append(
                    {
                        "after": t_prev,
                        "before": t_cur,
                        "missing": len(inserted),
                        "duration": delta,
                    }
                )
                n_inserted += len(inserted)
                new_timestamps.extend(inserted)
        new_timestamps.append(t_cur)

    if not gaps:
        return datasets, auxiliary_df, None

    full_index = pd.DatetimeIndex(new_timestamps)
    datasets = {key: df.reindex(full_index) for key, df in datasets.items()}
    if auxiliary_df is not None:
        auxiliary_df = auxiliary_df.reindex(full_index)

    gap_info = {
        "step": step,
        "n_gaps": len(gaps),
        "n_inserted": n_inserted,
        "gaps": gaps,
    }
    return datasets, auxiliary_df, gap_info
