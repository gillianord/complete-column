#!/usr/bin/env python
# coding: utf-8

"""Water current U-V components to direction-magnitude.

Direction is where the current flows to: N = 0° (U = 0, V = 1), E = 90° (U = 1, V = 0).
"""


def WATERuv2dm(U, V):
    import math

    import numpy as np

    from cc_library.numpy_utils import as_float

    u = np.asarray(U, dtype=float).reshape(-1)
    v = np.asarray(V, dtype=float).reshape(-1)
    n = u.size
    direction = np.empty(n, dtype=float)
    magnitude = np.empty(n, dtype=float)
    for index in range(n):
        ui = as_float(u[index])
        vi = as_float(v[index])
        magnitude[index] = math.hypot(ui, vi)
        if magnitude[index] == 0:
            direction[index] = 0.0
        else:
            # atan2 avoids division by zero when vi == 0 and matches the
            # original atan(ui/vi) quadrant rules for non-zero components.
            direction[index] = math.degrees(math.atan2(ui, vi)) % 360
    return np.round(direction, 3), np.round(magnitude, 3)
