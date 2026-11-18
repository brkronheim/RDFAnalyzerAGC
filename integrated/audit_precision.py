#!/usr/bin/env python3
"""Explain original32/common64 ML differences without changing acceptance criteria."""
import argparse,json
from pathlib import Path
import numpy as np
import awkward as ak
import uproot
import xgboost as xgb


def read(path):
    with uproot.open(path,handler=uproot.source.file.MultithreadedFileSource,num_workers=1) as source:
        arrays=source['Events'].arrays(['source_entry','event','agc_features','agc_scores'],library='ak')
    return arrays[np.argsort(ak.to_numpy(arrays.source_entry))]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    common=read(args.suite/'r0-coffea/candidates.root')
    original=read(args.suite/'original32/candidates.root')
    assert np.array_equal(ak.to_numpy(common.source_entry),ak.to_numpy(original.source_entry))
    counts=ak.to_numpy(ak.num(common.agc_scores));offsets=np.cumsum(counts)-counts
    left=ak.to_numpy(ak.flatten(common.agc_scores));right=ak.to_numpy(ak.flatten(original.agc_scores))
    delta=np.abs(left-right)
    flat=int(np.argmax(delta));event_index=int(np.searchsorted(offsets,flat,side='right')-1)
    winner_changes=np.flatnonzero(ak.to_numpy(ak.argmax(common.agc_scores,axis=1))!=ak.to_numpy(ak.argmax(original.agc_scores,axis=1)))
    details=[]
    for index in sorted({event_index,*map(int,winner_changes)}):
        feature_common=ak.to_numpy(common.agc_features[index]).reshape(-1,20)
        feature_original=ak.to_numpy(original.agc_features[index]).reshape(-1,20)
        scores_common=ak.to_numpy(common.agc_scores[index]);scores_original=ak.to_numpy(original.agc_scores[index])
        row=int(np.argmax(abs(scores_common-scores_original)))
        event=int(common.event[index]);fold='even' if event%2 else 'odd'
        model=xgb.Booster(params={'nthread':1});model.load_model(args.suite/f'runtime/models/model_{fold}.json')
        leaves=model.predict(xgb.DMatrix(np.stack([feature_original[row],feature_common[row]])),pred_leaf=True)
        details.append({'source_entry':int(common.source_entry[index]),'event':event,'fold':fold,'rows':len(scores_common),
                        'original_winner':int(np.argmax(scores_original)),'common_winner':int(np.argmax(scores_common)),
                        'largest_delta_row':row,'largest_score_delta':float(abs(scores_common[row]-scores_original[row])),
                        'original_features':feature_original[row].tolist(),'common_features':feature_common[row].tolist(),
                        'changed_tree_indices':np.flatnonzero(leaves[0]!=leaves[1]).tolist()})
    info={'selected_events':len(common),'candidate_rows':len(left),'changed_winners':len(winner_changes),
          'scores_above_2e_minus6':int(np.sum(delta>2e-6)),'scores_above_1e_minus3':int(np.sum(delta>1e-3)),
          'max_abs_score_delta':float(np.max(delta)),'details':details,
          'interpretation':'same XGBoost models; changed intermediate floating-point feature values can cross trained tree thresholds; common64 is a separate declared precision contract'}
    args.output.write_text(json.dumps(info,indent=2))
    print(json.dumps({k:v for k,v in info.items() if k!='details'},indent=2))


if __name__=='__main__':main()
