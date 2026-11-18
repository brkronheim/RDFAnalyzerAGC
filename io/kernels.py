"""Payload reductions shared by the Numba RDF and Coffea I/O comparisons."""
import math
import numpy as np


def moments(values):
    result = np.zeros(4, dtype=np.float64)
    result[0] = len(values)
    for value in values:
        x = np.float64(value)
        if not math.isfinite(x):
            raise ValueError("nonfinite I/O payload")
        result[1] += x
        result[2] += x*x
        result[3] += abs(x)
    return result


def jagged_moments(values):
    # Match ROOT Sum<double>'s compensated accumulation between events.
    result = np.zeros(4, dtype=np.float64)
    compensation = np.zeros(4, dtype=np.float64)
    for event in values:
        total, squares, absolute = 0., 0., 0.
        for value in event:
            x = np.float64(value)
            if not math.isfinite(x):
                raise ValueError("nonfinite I/O payload")
            total += x
            squares += x*x
            absolute += abs(x)
        event_moments = (np.float64(len(event)), total, squares, absolute)
        for k in range(4):
            delta = event_moments[k] - compensation[k]
            updated = result[k] + delta
            compensation[k] = (updated - result[k]) - delta
            result[k] = updated
    return result
