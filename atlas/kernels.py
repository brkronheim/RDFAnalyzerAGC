"""ATLAS HZZ physics in Python/NumPy, compiled by the core Numba frontend."""
import math
import numpy as np


def select(charge, kind, expected_n, expected_charge, four_e, mixed, four_mu):
    if len(charge) != expected_n or len(kind) != expected_n:
        return False
    charge_sum, type_sum = 0, 0
    for i in range(expected_n):
        charge_sum += charge[i]
        type_sum += kind[i]
    return charge_sum == expected_charge and (type_sum == four_e or type_sum == mixed or type_sum == four_mu)


def mass(pt, eta, phi, energy, unit, expected_n):
    if not (len(pt) == len(eta) == len(phi) == len(energy) == expected_n):
        raise ValueError("ATLAS lepton arrays do not align")
    # Use a common float64 kinematic contract in every timed backend.
    px = np.float64(pt[0]) * np.cos(np.float64(phi[0]))
    py = np.float64(pt[0]) * np.sin(np.float64(phi[0]))
    pz = np.float64(pt[0]) * np.sinh(np.float64(eta[0]))
    total_e = np.float64(energy[0])
    for i in range(1, expected_n):
        px += np.float64(pt[i]) * np.cos(np.float64(phi[i]))
        py += np.float64(pt[i]) * np.sin(np.float64(phi[i]))
        pz += np.float64(pt[i]) * np.sinh(np.float64(eta[i]))
        total_e += np.float64(energy[i])
    momentum2 = (px * px + py * py) + pz * pz
    mass2 = total_e * total_e - momentum2
    magnitude = np.sqrt(abs(mass2))
    return (magnitude if mass2 >= 0 else -magnitude) / unit


def weights(mc_weight, electron, muon, trigger, pileup, normalization, up, down, denominator):
    sf = np.float32(np.float32(np.float32(electron * muon) * trigger) * pileup)
    base = np.float32(np.float32(normalization) * mc_weight)
    result = np.empty(3, dtype=np.float32)
    result[0] = np.float32(base * sf)
    result[1] = np.float32(base * np.float32(sf * np.float32(np.float32(up) / np.float32(denominator))))
    result[2] = np.float32(base * np.float32(sf * np.float32(np.float32(down) / np.float32(denominator))))
    return result


def scale(value, numerator, denominator):
    return value * (np.float64(numerator) / np.float64(denominator))
