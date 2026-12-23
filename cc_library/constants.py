"""Shared constants: dataset labels, sheet aliases, and export sheet names (cdp-compatible)."""

SHEET_ALIASES = {
    "velocity": ["velocity", "velocidad"],
    "direction": ["direction", "dirección", "direccion"],
    "E": ["e", "east"],
    "N": ["n", "north"],
    "U1": ["u1", "up1"],
    "U2": ["u2", "up2"],
    "VB1": ["velocity_beam1", "vb1", "velbeam1", "average_velbeam1", "burst_velbeam1"],
    "VB2": ["velocity_beam2", "vb2", "velbeam2", "average_velbeam2", "burst_velbeam2"],
    "VB3": ["velocity_beam3", "vb3", "velbeam3", "average_velbeam3", "burst_velbeam3"],
    "VB4": ["velocity_beam4", "vb4", "velbeam4", "average_velbeam4", "burst_velbeam4"],
    "signal_strength": ["average_signal_strength", "signal_strength", "intensidad_promedio"],
    "beam1": ["beam1", "beam 1", "haz1"],
    "beam2": ["beam2", "beam 2", "haz2"],
    "beam3": ["beam3", "beam 3", "haz3"],
    "beam4": ["beam4", "beam 4", "haz4"],
    "cor1": ["cor1", "corrbeam1", "correlation_beam1", "average_corbeam1"],
    "cor2": ["cor2", "corrbeam2", "correlation_beam2", "average_corbeam2"],
    "cor3": ["cor3", "corrbeam3", "correlation_beam3", "average_corbeam3"],
    "cor4": ["cor4", "corrbeam4", "correlation_beam4", "average_corbeam4"],
}

VIEW_LABELS = {
    "velocity": "Velocity (m/s)",
    "direction": "Direction (°)",
    "E": "East (m/s)",
    "N": "North (m/s)",
    "U1": "Up1 (m/s)",
    "U2": "Up2 (m/s)",
    "VB1": "Beam 1 velocity (m/s)",
    "VB2": "Beam 2 velocity (m/s)",
    "VB3": "Beam 3 velocity (m/s)",
    "VB4": "Beam 4 velocity (m/s)",
    "signal_strength": "Average signal strength",
    "beam1": "Beam 1",
    "beam2": "Beam 2",
    "beam3": "Beam 3",
    "beam4": "Beam 4",
    "cor1": "Beam correlation 1",
    "cor2": "Beam correlation 2",
    "cor3": "Beam correlation 3",
    "cor4": "Beam correlation 4",
}

HEATMAP_TITLES = {
    "velocity": "Velocity (m/s)",
    "direction": "Direction (°)",
    "E": "East (m/s)",
    "N": "North (m/s)",
    "U1": "Up1 (m/s)",
    "U2": "Up2 (m/s)",
    "VB1": "Beam 1 velocity (m/s)",
    "VB2": "Beam 2 velocity (m/s)",
    "VB3": "Beam 3 velocity (m/s)",
    "VB4": "Beam 4 velocity (m/s)",
    "signal_strength": "Average signal strength",
    "beam1": "Beam 1",
    "beam2": "Beam 2",
    "beam3": "Beam 3",
    "beam4": "Beam 4",
    "cor1": "Beam correlation 1",
    "cor2": "Beam correlation 2",
    "cor3": "Beam correlation 3",
    "cor4": "Beam correlation 4",
}

# Fixed heatmap color scale for signal strength / beam amplitude / correlation.
INTENSITY_VMIN = 20.0
INTENSITY_VMAX = 100.0

BEAM_VIEWS = ["beam1", "beam2", "beam3", "beam4"]
BEAM_VELOCITY_VIEWS = ["VB1", "VB2", "VB3", "VB4"]
CORRELATION_VIEWS = ["cor1", "cor2", "cor3", "cor4"]

# Magnitude, ENU, and beam velocity grids shown/exported at fixed decimal places.
VELOCITY_PRECISION_KEYS = frozenset(
    {"velocity", "E", "N", "U1", "U2", "VB1", "VB2", "VB3", "VB4"}
)
VELOCITY_VALUE_DECIMALS = 4

AUXILIARY_SHEET_ALIASES = ["auxiliary_data", "datos_auxiliares"]
AUXILIARY_FIELDS = ["Heading", "Pitch", "Roll", "Temperature", "Pressure"]

PREPROCESS_DISTANCE_LABEL = "Distance (m)"
FILTER_OUTPUT_KEYS = [
    "velocity", "direction", "E", "N", "U1", "U2",
    "VB1", "VB2", "VB3", "VB4",
    "beam1", "beam2", "beam3", "beam4",
    "signal_strength", "cor1", "cor2", "cor3", "cor4",
]
FILTER_DATASET_COLUMNS = [
    [("velocity", "Velocity"), ("direction", "Direction")],
    [
        ("E", "East"),
        ("N", "North"),
        ("U1", "Up1"),
        ("U2", "Up2"),
    ],
    [
        ("VB1", "Beam 1"),
        ("VB2", "Beam 2"),
        ("VB3", "Beam 3"),
        ("VB4", "Beam 4"),
    ],
    [
        ("signal_strength", "Average"),
        ("beam1", "Beam 1"),
        ("beam2", "Beam 2"),
        ("beam3", "Beam 3"),
        ("beam4", "Beam 4"),
    ],
    [
        ("cor1", "Beam 1"),
        ("cor2", "Beam 2"),
        ("cor3", "Beam 3"),
        ("cor4", "Beam 4"),
    ],
]
FILTER_DATASET_COLUMN_HEADERS = [None, None, "Velocity", "Signal strength", "Correlation"]
EXPORT_SHEET_NAMES = {
    "velocity": "velocity",
    "direction": "direction",
    "E": "East",
    "N": "North",
    "U1": "Up1",
    "U2": "Up2",
    "VB1": "velocity_beam1",
    "VB2": "velocity_beam2",
    "VB3": "velocity_beam3",
    "VB4": "velocity_beam4",
    "signal_strength": "average_signal_strength",
    "beam1": "beam1",
    "beam2": "beam2",
    "beam3": "beam3",
    "beam4": "beam4",
    "cor1": "cor1",
    "cor2": "cor2",
    "cor3": "cor3",
    "cor4": "cor4",
}
