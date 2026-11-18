"""AGC event-level ML feature construction authored in Python/NumPy.

The ordered W pair is deliberately reversed (w1 > w2): the pinned upstream
permutation function retains the second of each exchange-equivalent W pair.
Delta-phi in its delta-R features is deliberately not wrapped.
"""
import math
import numpy as np
try:
    from numba.extending import register_jitable
except ImportError:
    def register_jitable(function):
        return function


@register_jitable
def add_p4(a, b):
    # Match Vector's polar-coordinate addition, including intermediate mass.
    diff = b[2] - a[2]
    u, v = b[0]*math.cos(diff), b[0]*math.sin(diff)
    pt = math.sqrt((a[0]+u)**2 + v*v)
    phi = (a[2] + math.atan2(v, a[0]+u) + math.pi) % (2*math.pi) - math.pi
    z = a[0]*math.sinh(a[1]) + b[0]*math.sinh(b[1])
    eta = math.asinh(z/pt)
    ea = math.exp(-a[1]); eb = math.exp(-b[1]); ec = math.exp(-eta)
    ia = .5*(1+ea*ea)/ea; ib = .5*(1+eb*eb)/eb; ic = .5*(1+ec*ec)/ec
    energy = math.sqrt(max(a[3]*abs(a[3])+a[0]*a[0]*ia*ia, 0)) + math.sqrt(max(b[3]*abs(b[3])+b[0]*b[0]*ib*ib, 0))
    mass2 = energy*energy - pt*pt*ic*ic
    return (pt, eta, phi, math.copysign(math.sqrt(abs(mass2)), mass2))


@register_jitable
def delta_r(aeta, aphi, beta, bphi):
    return math.sqrt((aeta-beta)**2 + (aphi-bphi)**2)


def features(jpt, jeta, jphi, jmass, btag, qgl, jid,
             ept, eeta, ephi, emass, eid, esip,
             mpt, meta, mphi, mmass, mid, msip, miso, parameters=None):
    """Flattened float32[permutations,20]; float64 feature arithmetic."""
    if parameters is None:
        parameters = np.array([30.,2.1,2.4,4.,.15,.5,4.,4.,4.,2.,6.],dtype=np.float64)
    pt_min, lepton_eta_max, jet_eta_max = parameters[0], parameters[1], parameters[2]
    sip_max, iso_max, btag_min = parameters[3], parameters[4], parameters[5]
    electron_id, jet_id_mask = int(parameters[6]), int(parameters[7])
    min_jets, min_tags, max_jets = int(parameters[8]), int(parameters[9]), int(parameters[10])
    if max_jets < 4 or max_jets > 6:
        raise ValueError("AGC model contract requires maximum jets in [4,6]")
    lepton_count = 0
    lepton = (0., 0., 0., 0.)
    for i in range(len(ept)):
        if ept[i] > pt_min and abs(eeta[i]) < np.float32(lepton_eta_max) and eid[i] == electron_id and esip[i] < sip_max:
            lepton_count += 1
            lepton = (np.float64(ept[i]), np.float64(eeta[i]), np.float64(ephi[i]), np.float64(emass[i]))
    for i in range(len(mpt)):
        if mpt[i] > pt_min and abs(meta[i]) < np.float32(lepton_eta_max) and mid[i] and msip[i] < sip_max and miso[i] < np.float32(iso_max):
            lepton_count += 1
            lepton = (np.float64(mpt[i]), np.float64(meta[i]), np.float64(mphi[i]), np.float64(mmass[i]))
    if lepton_count != 1:
        return np.empty(0, dtype=np.float32)
    selected = np.empty(max_jets, dtype=np.int64)
    count, tags = 0, 0
    for i in range(len(jpt)):
        if jpt[i] > pt_min and abs(jeta[i]) < np.float32(jet_eta_max) and jid[i] & jet_id_mask:
            if count < max_jets:
                selected[count] = i
            count += 1
            tags += btag[i] > btag_min
    if count < min_jets or tags < min_tags:
        return np.empty(0, dtype=np.float32)
    n = min(count, max_jets)
    output = np.empty((n*(n-1)*(n-2)*(n-3)//2)*20, dtype=np.float32)
    p4 = np.empty((n, 4), dtype=np.float64)
    for i in range(n):
        ix = selected[i]
        p4[i, 0], p4[i, 1], p4[i, 2], p4[i, 3] = jpt[ix], jeta[ix], jphi[ix], jmass[ix]
    # The same lepton+b jet and pair distances recur in many assignments.
    # Keep double intermediates and the original arithmetic/order of each
    # calculation; only its repetition changes. One small allocation per event.
    geometry=np.empty((n,n+2),dtype=np.float64)
    for i in range(n):
        geometry[i,0]=delta_r(lepton[1],lepton[2],p4[i,1],p4[i,2])
        geometry[i,1]=add_p4(lepton,p4[i])[3]
        for j in range(n):
            geometry[i,j+2]=delta_r(p4[i,1],p4[i,2],p4[j,1],p4[j,2])
    offset = 0
    for a in range(n):
        for b in range(a):
            w = add_p4(p4[a], p4[b])
            for c in range(n):
                if c == a or c == b:
                    continue
                top = add_p4(w, p4[c])
                for d in range(n):
                    if d == a or d == b or d == c:
                        continue
                    output[offset] = geometry[d,0]
                    output[offset+1] = geometry[a,b+2]
                    output[offset+2] = geometry[a,c+2]
                    output[offset+3] = geometry[b,c+2]
                    output[offset+4], output[offset+5], output[offset+6], output[offset+7] = geometry[d,1], w[3], top[3], top[0]
                    for slot, index in enumerate((a, b, c, d)):
                        source = selected[index]
                        output[offset+8+slot], output[offset+12+slot], output[offset+16+slot] = jpt[source], btag[source], qgl[source]
                    offset += 20
    return output


def choose_scores(even, odd, event):
    return even if event % 2 else odd


def winning_features(values, scores):
    if len(values) != len(scores)*20 or len(scores) == 0:
        raise ValueError("feature/score dimensions do not match")
    best = 0
    for i in range(1, len(scores)):
        if scores[i] > scores[best]:
            best = i
    return values[best*20:(best+1)*20].copy()


def parameter_vector(pt,leta,jeta,sip,iso,btag,eid,jid,njet,ntag,maxjet):
    return np.array([pt,leta,jeta,sip,iso,btag,eid,jid,njet,ntag,maxjet],dtype=np.float64)


def reconstruct(jpt,jeta,jphi,jmass,btag,jid):
    """AGC 4j1b HT or highest-pT tagged trijet mass, without the ML jet cap."""
    selected=np.empty(len(jpt),dtype=np.int64)
    count,tags,ht=0,0,0.
    for i in range(len(jpt)):
        if jpt[i]>30 and abs(jeta[i])<np.float32(2.4) and jid[i]&4:
            selected[count]=i;count+=1;tags+=btag[i]>.5;ht+=np.float64(jpt[i])
    if count<4 or tags==0:return np.array([-1.,0.],dtype=np.float64)
    if tags==1:return np.array([0.,ht],dtype=np.float64)
    best_pt,best_mass=-1.,0.
    for a in range(count):
        ia=selected[a];pa=(np.float64(jpt[ia]),np.float64(jeta[ia]),np.float64(jphi[ia]),np.float64(jmass[ia]))
        for b in range(a+1,count):
            ib=selected[b];pb=(np.float64(jpt[ib]),np.float64(jeta[ib]),np.float64(jphi[ib]),np.float64(jmass[ib]))
            pair=add_p4(pa,pb)
            for c in range(b+1,count):
                ic=selected[c]
                if max(btag[ia],btag[ib],btag[ic])<=.5:continue
                top=add_p4(pair,(np.float64(jpt[ic]),np.float64(jeta[ic]),np.float64(jphi[ic]),np.float64(jmass[ic])))
                if top[0]>best_pt:best_pt,best_mass=top[0],top[3]
    return np.array([1.,best_mass],dtype=np.float64)


def one_lepton(ept,eeta,eid,esip,mpt,meta,mid,msip,miso,pt,eta,sip,iso,electron_id):
    count=0
    for i in range(len(ept)):
        count += ept[i]>pt and abs(eeta[i])<eta and eid[i]==electron_id and esip[i]<sip
    for i in range(len(mpt)):
        count += mpt[i]>pt and abs(meta[i])<eta and mid[i] and msip[i]<sip and miso[i]<iso
    return count==1
