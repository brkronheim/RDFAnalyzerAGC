"""Custom HT physics in Python/NumPy, for Numba nopython compilation.

No C++ analysis helper is imported or called. Compilation/array/physics gates
are pending; ordinary Python syntax alone does not certify Numba behavior.
"""
import numpy as np


def one_lepton(ept, eeta, eid, esip, mpt, meta, mid, msip, miso):
    if not (len(ept) == len(eeta) == len(eid) == len(esip) and
            len(mpt) == len(meta) == len(mid) == len(msip) == len(miso)):
        raise ValueError('AGC HT: lepton arrays do not align')
    count = 0
    for i in range(len(ept)):
        count += (ept[i] > np.float32(30) and abs(eeta[i]) < np.float32(2.1) and
                  eid[i] == 4 and esip[i] < np.float32(4))
    for i in range(len(mpt)):
        count += (mpt[i] > np.float32(30) and abs(meta[i]) < np.float32(2.1) and mid[i] and
                  msip[i] < np.float32(4) and miso[i] < np.float32(.15))
    return count == 1


def scale_pt(pt):
    result = np.empty(len(pt), dtype=np.float32)
    for i in range(len(pt)):
        result[i] = np.float32(pt[i] * np.float32(1.03))
    return result


def summarize(pt, eta, tags, ids):
    if not (len(pt) == len(eta) == len(tags) == len(ids)):
        raise ValueError('AGC HT: jet inputs do not align')
    result = np.zeros(6, dtype=np.float64)
    selected, tagged = 0, 0
    for i in range(len(pt)):
        if not (pt[i] > np.float32(30) and abs(eta[i]) < np.float32(2.4) and ids[i] & 4):
            continue
        if selected < 4:
            result[selected+2] = np.float64(pt[i])
        selected += 1
        tagged += tags[i] > np.float32(.5)
        result[1] += np.float64(pt[i])
    result[0] = selected >= 4 and tagged == 1
    return result


def btag_weights(summary):
    weights = np.empty(8, dtype=np.float64)
    for index in range(4):
        delta = .075 * summary[index+2] / 50.
        weights[2*index] = 1. + delta
        weights[2*index+1] = 1. - delta
    return weights
