#!/usr/bin/env python3
"""Calibrate a common repeated-file workload for production-duration workers."""
import argparse
import json
from pathlib import Path

from agc_compare import digest
from benchmark_inputs import load_inputs
from framework_compare import BACKENDS, main as compare_main, schedule
from replay_inputs import MAX_OCCURRENCES, calibrated_passes


def plan_campaign(sources, backends, chunksizes, target_s, headroom, repeats):
    if not sources or len(set(backends)) != len(backends) or not backends:
        raise ValueError('calibration sources and unique selected backends required')
    documents = [json.loads(Path(path).read_text()) for path in sources]
    base = documents[0]
    combined = dict(base, runs=[])
    for path, document in zip(sources, documents):
        if document.get('complete') is not True or document.get('runtime_verified_unchanged') is not True:
            raise ValueError('calibration must be completed and immutable: ' + str(path))
        if document.get('input_passes', 1) != 1:
            raise ValueError('use single-pass calibration records to estimate source-list replay')
        if document['input'] != base['input']:
            raise ValueError('calibration physical inputs differ')
        combined['runs'].extend(document['runs'])
    passes = calibrated_passes(combined, backends, chunksizes, target_s, headroom)
    if passes * len(base['input']['files']) > MAX_OCCURRENCES:
        raise ValueError('planned replay exceeds logical file occurrence limit')
    points = schedule(backends, chunksizes, repeats)
    estimates = []
    for repeat, backend, chunk in points:
        rows = [row for row in combined['runs'] if row['backend'] == backend
                and row.get('requested_chunksize') == chunk]
        # A planning estimate only; final measured durations must pass the gate.
        elapsed = sorted(row['execute_s'] for row in rows)[len(rows)//2] * passes
        estimates.append({'repeat': repeat, 'backend': backend, 'chunksize': chunk,
                          'estimated_execute_s': elapsed})
    return {'schema': 'agc-sustained-plan-v1', 'target_execute_seconds': target_s,
            'headroom': headroom, 'input_passes': passes,
            'physical_input_entries': base['input']['total_entries'],
            'logical_input_entries_per_worker': base['input']['total_entries'] * passes,
            'logical_file_occurrences': len(base['input']['files']) * passes,
            'selected_backends': backends, 'requested_chunksizes': chunksizes,
            'repeats': repeats, 'estimated_total_execute_s': sum(row['estimated_execute_s'] for row in estimates),
            'estimated_schedule': estimates,
            'calibration': [{'path': str(Path(path).absolute()), 'sha256': digest(Path(path))} for path in sources],
            'scope': 'one fresh worker and graph/Runner per row; fixed common repeated-data workload; caches uncontrolled'}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--calibration-source', type=Path, nargs='+', required=True)
    parser.add_argument('--validation-source', type=Path, required=True)
    parser.add_argument('--input-list', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--target-seconds', type=float, default=300)
    parser.add_argument('--headroom', type=float, default=1.15)
    parser.add_argument('--backends', choices=BACKENDS, nargs='+', default=list(BACKENDS))
    parser.add_argument('--chunksizes', type=int, nargs='+', default=[1_000_000])
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--plan-only', action='store_true')
    args, forwarded = parser.parse_known_args()
    forbidden = ('--input-passes', '--minimum-execute-seconds', '--monitor-interval', '--timeout', '--smoke')
    if any(token.split('=')[0] in forbidden for token in forwarded):
        parser.error('duration/passes/monitor/timeout/smoke are controlled by the sustained plan')
    if args.repeats < 3 or not args.chunksizes or min(args.chunksizes) < 500_000 or len(set(args.chunksizes)) != len(args.chunksizes):
        parser.error('at least three repeats and unique requested chunks >=500k required')
    try:
        calibration = json.loads(args.calibration_source[0].read_text())
        validation = json.loads(args.validation_source.read_text())
        if validation.get('complete') is not True or validation['input'] != calibration['input']:
            raise ValueError('validation and calibration physical input identities differ')
        actual = load_inputs(manifest=args.input_list)
        if [item['url'] for item in actual] != [item['url'] for item in validation['input']['files']]:
            raise ValueError('planned input list differs from calibration/validation')
        plan = plan_campaign(args.calibration_source, args.backends, args.chunksizes,
                             args.target_seconds, args.headroom, args.repeats)
    except (ValueError, KeyError) as error:
        parser.error(str(error))
    plan['execution_requested'] = not args.plan_only
    plan['validation_source'] = {'path': str(args.validation_source.absolute()), 'sha256': digest(args.validation_source)}
    plan['input_list'] = {'path': str(args.input_list.absolute()), 'sha256': digest(args.input_list)}
    plan['forwarded_framework_arguments'] = forwarded
    plan_path = args.output.absolute().with_name(args.output.name + '-plan.json')
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    with plan_path.open('x') as output:
        output.write(json.dumps(plan, indent=2) + '\n')
    print(json.dumps(plan, indent=2), flush=True)
    if args.plan_only:
        return
    timeout = max(row['estimated_execute_s'] for row in plan['estimated_schedule']) * 2 + 300
    compare_main(['--input-list', str(args.input_list), '--validation-source', str(args.validation_source),
                  '--output', str(args.output), '--input-passes', str(plan['input_passes']),
                  '--minimum-execute-seconds', str(args.target_seconds), '--monitor-interval', '1',
                  '--timeout', str(timeout), '--repeats', str(args.repeats),
                  '--backends', *args.backends, '--chunksizes', *map(str, args.chunksizes), *forwarded])


if __name__ == '__main__':
    main()
