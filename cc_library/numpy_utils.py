"""NumPy 2-safe helpers for coercing MATLAB/scipy/pandas values."""

import numpy as np


def unwrap_matlab_value(value):
    """Peel scipy.io.loadmat object wrappers down to the contained value."""
    arr = np.asanyarray(value)
    while isinstance(arr, np.ndarray) and arr.dtype == object and arr.size == 1:
        arr = np.asanyarray(arr.reshape(-1)[0])
    return arr


def as_float(value):
    """Coerce a MATLAB/scipy/numpy value to a Python float."""
    arr = np.asarray(unwrap_matlab_value(value), dtype=float).reshape(-1)
    if arr.size == 0:
        raise ValueError("Cannot coerce an empty array to float.")
    return float(arr[0])


def as_int(value):
    """Coerce a MATLAB/scipy/numpy value to a Python int."""
    return int(as_float(value))


def as_numeric_array(value):
    """Unwrap MATLAB/scipy wrappers and return a float ndarray."""
    return np.asarray(unwrap_matlab_value(value), dtype=float)
