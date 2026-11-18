"""Local benchmark config and TAFs for unmodified historical CF task run methods.

The identity calibrator deliberately persists genWeight, exercising calibration
I/O without introducing a new physics correction into the minimal HT contract.
"""
import json
import os
from pathlib import Path
import awkward as ak
import numpy as np
from columnflow.calibration import calibrator
from columnflow.selection import selector
from columnflow.columnar_util import set_ak_column
from minimal_overlay import minimal_selection, minimal_features
from agc.config.analysis_agc import analysis_agc

analysis = analysis_agc
config = analysis.get_config('cms_opendata_2015_agc').copy(
    name='minimal_local', id=6106)
items = json.loads(Path(os.environ['CF_BENCHMARK_INPUTS']).read_text())['files']
# Replay occurrences deliberately have distinct names even when ROOT UUIDs and
# physical file targets coincide. Keep their names through real task planning.
paths = [str(Path(item['url']).absolute()) for item in items]
if not paths or any('://' in item['url'] or not Path(item['url']).is_file() for item in items):
    raise ValueError('benchmark accepts explicit existing local files only')
dataset = config.get_dataset('tt_powheg')
dataset.info['nominal'].n_files = len(paths)
dataset.info['nominal'].n_events = sum(item.get('entries', item.get('expected_entries', 0)) for item in items)
dataset.info['nominal'].keys = ['local_supplied_files']
config.x.get_dataset_lfns = lambda dataset_inst, shift_inst, dataset_key: paths
config.x.get_dataset_lfns_remote_fs = lambda dataset_inst: 'local_fs'
config.x.get_dataset_lfns_sandbox = ''
config.x.validate_dataset_lfns = True
config.x.default_calibrator = 'minimal_identity'
config.x.default_selector = 'minimal_workflow_selection'
config.x.default_producer = 'minimal_features'
config.x.default_ml_model = None
config.x.default_variables = ('ht',)
config.x.event_weights = {}
config.x.keep_columns['cf.ReduceEvents'] = {
    'run', 'luminosityBlock', 'event', 'Jet.pt', 'process_id', 'category_ids',
}
config.get_variable('ht').binning = (25, 50., 550.)

@calibrator(uses={'genWeight'}, produces={'genWeight'})
def minimal_identity(self, events, **kwargs):
    return set_ak_column(events, 'genWeight', events.genWeight)

@selector(uses={minimal_selection, 'genWeight'}, produces={'process_id', 'category_ids'}, exposed=True)
def minimal_workflow_selection(self, events, stats, **kwargs):
    events, result = self[minimal_selection](events, **kwargs)
    weights = ak.to_numpy(events.genWeight)
    selected = ak.to_numpy(result.event)
    stats['num_events'] += len(events)
    stats['num_events_selected'] += int(np.sum(selected))
    stats['sum_mc_weight'] += float(np.sum(weights, dtype=np.float64))
    stats['sum_mc_weight_selected'] += float(np.sum(weights[selected], dtype=np.float64))
    stats['sum_mc_weight_sign'] += float(np.sum(np.sign(weights), dtype=np.float64))
    events = set_ak_column(events, 'process_id', np.full(len(events), 1, dtype=np.int32))
    events = set_ak_column(events, 'category_ids', ak.singletons(np.ones(len(events), dtype=np.int32)))
    return events, result
