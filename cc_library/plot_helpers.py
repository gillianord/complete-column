"""Cell-geometry inference from column labels and heatmap color limits."""

import numpy as np

from cc_library.constants import BEAM_VIEWS, CORRELATION_VIEWS, INTENSITY_VMAX, INTENSITY_VMIN


def cell_centers(columns):
    return np.asarray(columns, dtype=float)


def infer_cell_size_from_columns(columns):
    """Infer uniform cell spacing from column center values."""
    try:
        centers = cell_centers(columns)
    except (TypeError, ValueError):
        return None
    if len(centers) < 2:
        return None
    diffs = np.diff(centers)
    if not np.allclose(diffs, diffs[0], rtol=0.05, atol=0.05):
        return None
    return float(abs(np.median(diffs)))


def infer_blanking_from_columns(columns, cell_size):
    """Infer blanking distance from the first cell center and cell size."""
    if cell_size is None:
        return None
    try:
        centers = cell_centers(columns)
    except (TypeError, ValueError):
        return None
    if len(centers) < 1:
        return None
    # Near-sensor cell is the smallest distance label (columns may be reversed
    # after an up-looking load).
    return float(np.min(centers) - cell_size)


def infer_adcp_cell_config_from_columns(columns):
    """Infer cell size and blanking from uniformly spaced distance column labels."""
    cell_size = infer_cell_size_from_columns(columns)
    blanking = infer_blanking_from_columns(columns, cell_size)
    return cell_size, blanking


def is_intensity_view(view):
    return view == "signal_strength" or view in BEAM_VIEWS or view in CORRELATION_VIEWS


def heatmap_color_limits(view):
    """Fixed vmin/vmax for signal-strength, beam, and correlation heatmaps."""
    if is_intensity_view(view):
        return {"vmin": INTENSITY_VMIN, "vmax": INTENSITY_VMAX}
    return {}
