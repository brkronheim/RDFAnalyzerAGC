"""Numba-compatible deterministic shape inputs and AGC weight inputs.

AGC's resolution prescription is Gaussian sigma=5%, without a fixed RNG stream.
Use event/run/lumi/jet/seed keys so results do not depend on chunk scheduling.
This is an explicitly declared RNG implementation, not upstream random-state
bitwise parity. Shape pT is double; scale-up retains upstream float32 rounding.
"""
import math
import numpy as np
try:
    from numba.extending import register_jitable
except ImportError:
    def register_jitable(function):return function


@register_jitable
def mix(value):
    value=(value ^ (value >> np.uint64(30)))*np.uint64(0xbf58476d1ce4e5b9)
    value=(value ^ (value >> np.uint64(27)))*np.uint64(0x94d049bb133111eb)
    return value ^ (value >> np.uint64(31))


def nominal_pt(pt):
    return pt.astype(np.float64)


def scale_pt(pt):
    result=np.empty(len(pt),dtype=np.float64)
    for i in range(len(pt)):
        result[i]=np.float64(np.float32(pt[i]*np.float32(1.03)))
    return result


def resolution_pt(pt,event,run,lumi):
    result=np.empty(len(pt),dtype=np.float64)
    key=np.uint64(event) ^ (np.uint64(run)<<np.uint64(32)) ^ (np.uint64(lumi)<<np.uint64(16)) ^ np.uint64(1741)
    for i in range(len(pt)):
        counter=key+np.uint64(2*i+1)*np.uint64(0x9e3779b97f4a7c15)
        first=mix(counter)
        second=mix(counter+np.uint64(0x9e3779b97f4a7c15))
        u=(np.float64(first>>np.uint64(11))+.5)*(1./9007199254740992.)
        v=(np.float64(second>>np.uint64(11))+.5)*(1./9007199254740992.)
        normal=math.sqrt(-2.*math.log(u))*math.cos(2.*math.pi*v)
        result[i]=np.float64(pt[i])*(1.+.05*normal)
    return result


def selected_weight_pts(pt,eta,jetid):
    # Upstream uses the first four selected jets, not sorted pT or BDT roles.
    result=np.zeros(4,dtype=np.float64)
    count=0
    for i in range(len(pt)):
        if pt[i]>30. and abs(eta[i])<np.float32(2.4) and jetid[i]&4:
            if count<4:result[count]=np.float64(pt[i])
            count+=1
    return result
