"""Shared contract/configuration; physics kernels remain independent."""
import ast
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
AGC = Path(os.environ.get("RDF_AGC_ANALYSIS_DIR",str(HERE.parent)))
REPO = Path(os.environ.get("RDF_AGC_REPO_ROOT",str(AGC.parents[1])))
sys.path.insert(0, str(AGC/'benchmarks'))
from prepare_ml_stream import BRANCHES
from prepare_ml import COMMIT, RELATIVE

FEATURE_COLUMNS = [f'Jet_{f}' for f in ('pt','eta','phi','mass','btagCSVV2','qgl','jetId')]
FEATURE_COLUMNS += [f'Electron_{f}' for f in ('pt','eta','phi','mass','cutBased','sip3d')]
FEATURE_COLUMNS += [f'Muon_{f}' for f in ('pt','eta','phi','mass','tightId','sip3d','pfRelIso04_all')]
FLOAT_NAMES = ['pt_min','lepton_eta_max','jet_eta_max','sip_max','muon_iso_max','btag_min']
INT_NAMES = ['electron_id','jet_id_mask','min_jets','min_tags','max_jets']
PARAMETER_COLUMNS = ['agc_ml_'+name for name in FLOAT_NAMES+INT_NAMES]
CANDIDATE_SCHEMA={'source_entry':'uint64','event':'uint64',
                  'agc_features':'var * float32','agc_scores':'var * float32'}


def prune_collection(array,name):
    """Keep declared inputs before record slicing; retain NanoAOD vector behavior.

    This is an optional matched I/O optimization, especially for Awkward1 carry
    operations. Selections and the pinned feature function remain unchanged.
    """
    import awkward as ak
    # The measured excess is in Jet carry operations. Keep lepton records
    # intact: recent charged-vector behaviors require their lazy charge field.
    if name!='Jet':return array
    fields=('pt','eta','phi','mass','btagCSVV2','qgl','jetId')
    if 'charge' in ak.fields(array):fields=(*fields,'charge')
    return ak.zip({field:array[field] for field in fields},with_name=name,behavior=array.behavior)


def upstream(checkout):
    """Execute only the audited upstream feature functions, never the notebook."""
    import awkward as ak
    import numpy as np
    import vector
    import subprocess
    from agc_compare import digest
    checkout=Path(checkout)
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=checkout,text=True).strip()!=COMMIT:
        raise ValueError('AGC reference revision differs')
    paths=[RELATIVE/'utils/ml.py',RELATIVE/'utils/config.py']
    manifest=json.loads((AGC/'agc-reference.json').read_text())['reference_files_sha256']
    for path in paths:
        if digest(checkout/path)!=manifest[str(path)]:
            raise ValueError('modified pinned upstream asset: '+str(path))
    nodes=[n for n in ast.parse((checkout/paths[0]).read_text()).body
           if isinstance(n,ast.FunctionDef) and n.name in ('get_features','get_permutations_dict')]
    namespace={'ak':ak,'np':np,'vector':vector}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'pinned_upstream_ml','exec'),namespace)
    # A captured immutable table is cloudpickle-safe for Coffea executors;
    # functools.lru_cache on an exec-defined function cannot be pickled by name.
    original=namespace['get_permutations_dict']
    tables={n:original(n) for n in (4,5,6)}
    def lookup(maximum):
        return tables[maximum]
    namespace['get_permutations_dict']=lookup
    config=ast.literal_eval(ast.parse((checkout/paths[1]).read_text()).body[0].value)
    return namespace['get_features'],config


def promote_kinematics(array):
    import awkward as ak
    for field in ('pt','eta','phi','mass'):
        array=ak.with_field(array,ak.values_astype(array[field],'float64'),field)
    return array


def histogram_result(features, scores, counts, contract, weights=None):
    """First maximum wins, matching upstream ak.argmax, with explicit flow bins."""
    import numpy as np
    start=0
    winners=[]
    for count in counts:
        stop=start+int(count)
        winners.append(start+int(np.argmax(scores[start:stop])))
        start=stop
    if start!=len(scores):
        raise ValueError('permutation counts do not cover score rows')
    winners=np.asarray(winners,dtype=np.int64)
    chosen=features[winners]
    if weights is None:weights=np.ones(len(chosen),dtype='float64')
    weights=np.asarray(weights,dtype='float64')
    if weights.shape!=(len(chosen),):raise ValueError('one weight required per selected event')
    histograms={}
    for i,name in enumerate(contract['feature_names']):
        edges=np.linspace(contract['low'][i],contract['high'][i],contract['bins']+1)
        indices=np.searchsorted(edges,chosen[:,i],side='right')
        bins=np.bincount(indices,weights=weights,minlength=contract['bins']+2).astype('float64')
        variances=np.bincount(indices,weights=weights*weights,minlength=contract['bins']+2).astype('float64')
        histograms[name]={'sumw':bins.tolist(),'sumw2':variances.tolist()}
    return histograms,winners
