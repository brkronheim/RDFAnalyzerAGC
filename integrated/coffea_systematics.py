"""Vectorized reference implementation of the declared event-key RNG."""
def resolution_pt(jets,events):
    import awkward as ak
    import numpy as np
    count=ak.to_numpy(ak.num(jets))
    event=ak.to_numpy(events.event).astype('uint64')
    run=ak.to_numpy(events.run).astype('uint64')
    lumi=ak.to_numpy(events.luminosityBlock).astype('uint64')
    key=event ^ (run<<np.uint64(32)) ^ (lumi<<np.uint64(16)) ^ np.uint64(1741)
    index=ak.to_numpy(ak.flatten(ak.local_index(jets.pt))).astype('uint64')
    counter=np.repeat(key,count)+(2*index+1)*np.uint64(0x9e3779b97f4a7c15)
    def mix(x):
        x=(x^(x>>np.uint64(30)))*np.uint64(0xbf58476d1ce4e5b9)
        x=(x^(x>>np.uint64(27)))*np.uint64(0x94d049bb133111eb)
        return x^(x>>np.uint64(31))
    first=mix(counter);second=mix(counter+np.uint64(0x9e3779b97f4a7c15))
    u=((first>>np.uint64(11)).astype('float64')+.5)/9007199254740992.
    v=((second>>np.uint64(11)).astype('float64')+.5)/9007199254740992.
    factors=1.+.05*np.sqrt(-2.*np.log(u))*np.cos(2.*np.pi*v)
    return ak.unflatten(ak.to_numpy(ak.flatten(jets.pt)).astype('float64')*factors,count)
