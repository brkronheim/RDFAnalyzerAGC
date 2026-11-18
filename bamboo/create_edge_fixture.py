#!/usr/bin/env python3
"""Write bounded threshold/empty-collection tests and a manual HT/count oracle."""
import argparse
from array import array
import copy
import hashlib
import json
import math
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    import ROOT
    args.output.mkdir(parents=True, exist_ok=False)
    base = {'Electron': [], 'Muon': [{'pt': 40., 'eta': .1, 'phi': 0., 'mass': .105,
        'tightId': True, 'sip3d': 1., 'pfRelIso04_all': .1}],
        'Jet': [{'pt': 50., 'eta': .1, 'phi': 0., 'mass': 5., 'jetId': 4,
                 'btagCSVV2': .6 if i == 0 else .1} for i in range(4)]}
    events = [copy.deepcopy(base) for _ in range(17)]
    events[0] = {'Electron': [], 'Muon': [], 'Jet': []}
    events[2]['Muon'][0]['eta'] = 2.1
    events[3]['Muon'][0]['pfRelIso04_all'] = .15
    events[4]['Muon'][0]['pt'] = 30.
    events[5]['Jet'].pop()
    events[6]['Jet'][0]['pt'] = 30.
    electron = {'pt': 40., 'eta': .1, 'phi': 0., 'mass': .0005, 'cutBased': 4, 'sip3d': 1.}
    events[7]['Electron'] = [copy.deepcopy(electron)]  # two selected leptons
    for event in events[8:]:
        event['Electron'], event['Muon'] = [copy.deepcopy(electron)], []
    events[8]['Jet'][0]['eta'] = 2.4
    events[9]['Jet'][0]['btagCSVV2'] = .5
    events[10]['Jet'][1]['btagCSVV2'] = .5  # equality is untagged; still one tag
    events[11]['Jet'][0]['jetId'] = 2
    events[12]['Jet'][1]['btagCSVV2'] = .6
    events[13]['Jet'][-1]['pt'] = 800.
    events[14]['Electron'][0]['cutBased'] = 3
    events[15]['Electron'][0]['sip3d'] = 4.
    events[16]['Electron'][0]['pt'] = 30.
    weights = [-1., 2., 0., -3., 4., -5., 6., -7., 8., -9., 10., -11., 12., -13., 14., -15., 16.]
    path = args.output / 'edges.root'
    output = ROOT.TFile(str(path), 'RECREATE')
    tree = ROOT.TTree('Events', 'Threshold and empty-collection fixture')
    buffers = {'genWeight': array('f', [0.])}
    tree.Branch('genWeight', buffers['genWeight'], 'genWeight/F')
    for collection in ('Electron', 'Muon', 'Jet'):
        template = electron if collection == 'Electron' else base[collection][0]
        count = 'n' + collection
        buffers[count] = array('I', [0])
        tree.Branch(count, buffers[count], count + '/i')
        for name, default in template.items():
            dtype, leaf = ('b', 'O') if isinstance(default, bool) else ('i', 'I') if isinstance(default, int) else ('f', 'F')
            key = collection + '_' + name
            buffers[key] = array(dtype, [0] * 8)
            tree.Branch(key, buffers[key], f'{key}[{count}]/{leaf}')
    for event, weight in zip(events, weights, strict=True):
        buffers['genWeight'][0] = weight
        for collection, objects in event.items():
            buffers['n' + collection][0] = len(objects)
            for index, obj in enumerate(objects):
                for name, value in obj.items():
                    buffers[collection + '_' + name][index] = value
        tree.Fill()
    tree.Write()
    output.Close()
    manifest = {'files': [{'url': str(path.resolve()), 'entries': 17, 'expected_entries': 17,
        'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}]}
    (args.output / 'inputs.json').write_text(json.dumps(manifest, indent=2) + '\n')
    bins = [0.] * 27
    bins[8], bins[26] = 2., 1.
    oracle = {'counts': {'input': 17, 'selected': 3}, 'histograms': {'ht': {'sumw': bins, 'sumw2': bins}},
        'bookkeeping': {'genweight_sum': math.fsum(weights), 'genweight_sign_sum': sum((w > 0) - (w < 0) for w in weights)},
        'selected_event_indices': [1, 10, 13]}
    (args.output / 'oracle.json').write_text(json.dumps(oracle, indent=2) + '\n')


if __name__ == '__main__':
    main()
