"""Pure Python/NumPy analysis kernels, compiled in nopython mode by Numba.

No ROOT/C++ physics helper is imported or called. Core provides variation
propagation, vector projections, selections and histogram actions.
"""
import math
import numpy as np


def one_lepton(electron_pt, electron_eta, electron_cutbased, electron_sip3d,
               muon_pt, muon_eta, muon_tightid, muon_sip3d, muon_reliso):
    count = 0
    for index in range(len(electron_pt)):
        count += (electron_pt[index] > 30.0 and abs(electron_eta[index]) < np.float32(2.1)
                  and electron_cutbased[index] == 4 and electron_sip3d[index] < 4.0)
    for index in range(len(muon_pt)):
        count += (muon_pt[index] > 30.0 and abs(muon_eta[index]) < np.float32(2.1)
                  and muon_tightid[index] and muon_sip3d[index] < 4.0
                  and muon_reliso[index] < np.float32(.15))
    return count == 1


def scale_jets(pt):
    return pt * np.float32(1.03)


def summarize(pt, eta, phi, mass, btag, jet_id):
    if not (len(pt) == len(eta) == len(phi) == len(mass) == len(btag) == len(jet_id)):
        raise ValueError("AGC: jet arrays do not align")
    result = np.zeros(6, dtype=np.float64)
    result[0] = -1
    selected = np.empty(len(pt), dtype=np.int64)
    count = 0
    tags = 0
    ht = 0.0
    for index in range(len(pt)):
        if (not pt[index] > 30.0 or not abs(eta[index]) < np.float32(2.4)
                or not jet_id[index] & 4):
            continue
        selected[count] = index
        count += 1
        tags += btag[index] > 0.5
        ht += np.float64(pt[index])
    if count < 4 or tags == 0:
        return result
    result[0] = 0 if tags == 1 else 1
    for index in range(4):
        result[index + 2] = pt[selected[index]]
    if tags == 1:
        result[1] = ht
        return result

    # One Cartesian four-vector per selected jet; candidates only sum them.
    vectors = np.empty((count, 4), dtype=np.float64)
    for index in range(count):
        original = selected[index]
        jet_pt = np.float64(pt[original])
        jet_eta = np.float64(eta[original])
        jet_phi = np.float64(phi[original])
        jet_mass = np.float64(mass[original])
        vectors[index, 0] = jet_pt * math.cos(jet_phi)
        vectors[index, 1] = jet_pt * math.sin(jet_phi)
        vectors[index, 2] = jet_pt * math.sinh(jet_eta)
        momentum = jet_pt * math.cosh(jet_eta)
        vectors[index, 3] = math.sqrt(momentum * momentum + jet_mass * jet_mass)
    best_pt2 = -1.0
    for a in range(count):
        for b in range(a + 1, count):
            for c in range(b + 1, count):
                if (np.isnan(btag[selected[a]]) or np.isnan(btag[selected[b]])
                        or np.isnan(btag[selected[c]]) or not (
                            btag[selected[a]] > 0.5 or btag[selected[b]] > 0.5
                            or btag[selected[c]] > 0.5)):
                    continue
                px = vectors[a, 0] + vectors[b, 0] + vectors[c, 0]
                py = vectors[a, 1] + vectors[b, 1] + vectors[c, 1]
                pt2 = px * px + py * py
                if not pt2 > best_pt2:
                    continue
                best_pt2 = pt2
                pz = vectors[a, 2] + vectors[b, 2] + vectors[c, 2]
                energy = vectors[a, 3] + vectors[b, 3] + vectors[c, 3]
                mass2 = energy * energy - (pt2 + pz * pz)
                result[1] = math.sqrt(mass2) if mass2 >= 0 else -math.sqrt(-mass2)
    return result


def btag_weights(result):
    weights = np.empty(8, dtype=np.float64)
    for index in range(4):
        delta = .075 * result[2 + index] / 50.0
        weights[2 * index] = 1.0 + delta
        weights[2 * index + 1] = 1.0 - delta
    return weights


def split_quality(eta, jet_id):
    indices = np.empty(len(eta), dtype=np.int32)
    count = 0
    for i in range(len(eta)):
        if abs(eta[i]) < np.float32(2.4) and jet_id[i] & 4:
            indices[count] = i
            count += 1
    return indices[:count]


def split_selected(pt, quality):
    indices = np.empty(len(quality), dtype=np.int32)
    count = 0
    for i in quality:
        if pt[i] > 30.0:
            indices[count] = i
            count += 1
    return indices[:count]


def split_region(indices, tags):
    if len(indices) < 4:
        return -1
    count = 0
    for i in indices:
        count += tags[i] > 0.5
    return -1 if count == 0 else 0 if count == 1 else 1


def split_ht(pt, indices, region):
    result = 0.0
    if region == 0:
        for i in indices:
            result += np.float64(pt[i])
    return result


def split_first_four(pt, indices, region):
    result = np.zeros(4, dtype=np.float32)
    if region >= 0:
        for i in range(4):
            result[i] = pt[indices[i]]
    return result


def split_geometry(eta, phi, mass, quality):
    result = np.zeros(5*len(eta), dtype=np.float64)
    for i in quality:
        result[5*i] = math.cos(np.float64(phi[i]))
        result[5*i+1] = math.sin(np.float64(phi[i]))
        result[5*i+2] = math.sinh(np.float64(eta[i]))
        result[5*i+3] = math.cosh(np.float64(eta[i]))
        result[5*i+4] = np.float64(mass[i])*np.float64(mass[i])
    return result


def empty_geometry():
    return np.empty(0, dtype=np.float64)


def split_trijet(pt, eta, phi, mass, tags, indices, region, geometry):
    if region != 1:
        return 0.0
    vectors = np.empty((len(indices), 4), dtype=np.float64)
    for a in range(len(indices)):
        i = indices[a]
        p = np.float64(pt[i])
        if len(geometry):
            momentum = p*geometry[5*i+3]
            vectors[a, 0] = p*geometry[5*i]
            vectors[a, 1] = p*geometry[5*i+1]
            vectors[a, 2] = p*geometry[5*i+2]
            vectors[a, 3] = math.sqrt(momentum*momentum+geometry[5*i+4])
        else:
            momentum = p*math.cosh(np.float64(eta[i]))
            vectors[a, 0] = p*math.cos(np.float64(phi[i]))
            vectors[a, 1] = p*math.sin(np.float64(phi[i]))
            vectors[a, 2] = p*math.sinh(np.float64(eta[i]))
            vectors[a, 3] = math.sqrt(momentum*momentum+np.float64(mass[i])*np.float64(mass[i]))
    best, result = -1.0, 0.0
    for a in range(len(indices)):
        for b in range(a+1, len(indices)):
            for c in range(b+1, len(indices)):
                if (np.isnan(tags[indices[a]]) or np.isnan(tags[indices[b]]) or np.isnan(tags[indices[c]]) or
                        not (tags[indices[a]] > .5 or tags[indices[b]] > .5 or tags[indices[c]] > .5)):
                    continue
                x = vectors[a, 0]+vectors[b, 0]+vectors[c, 0]
                y = vectors[a, 1]+vectors[b, 1]+vectors[c, 1]
                pt2 = x*x+y*y
                if pt2 > best:
                    best = pt2
                    z = vectors[a, 2]+vectors[b, 2]+vectors[c, 2]
                    energy = vectors[a, 3]+vectors[b, 3]+vectors[c, 3]
                    m2 = energy*energy-(pt2+z*z)
                    result = math.sqrt(m2) if m2 >= 0 else -math.sqrt(-m2)
    return result


def split_assemble(region, ht, trijet, first_four):
    result = np.zeros(6, dtype=np.float64)
    result[0] = region
    if region >= 0:
        result[1] = ht if region == 0 else trijet
        for i in range(4):
            result[i+2] = first_four[i]
    return result
