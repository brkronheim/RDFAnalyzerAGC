#!/usr/bin/env python3
"""Derive cost tables from accepted sustained CMS weight/shape/ML runs."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics

from watch_authoring_reports import accepted_record


def analyze(campaign):
    campaign = Path(campaign)
    state = json.loads((campaign/'campaign.json').read_text())
    if state.get('status') != 'complete':
        raise ValueError('Campaign is not complete')
    result = dict(schema='agc-systematic-cost-analysis-v1', sources={}, modes={},
                  driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  scope='different workloads, sequential modes on a shared host; descriptive cost ratios, not paired optimization trials')
    for mode in state['modes']:
        path = campaign/('sustained-'+mode)/'results.json'
        record = accepted_record(path)
        if len(record.get('comparisons', [])) != len(record['runs']) or not all(item['equal'] for item in record['comparisons']):
            raise ValueError('Numerical comparison failed')
        result['sources'][mode] = dict(path=str(path.resolve()), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        metrics = {}
        for backend in dict.fromkeys(row['backend'] for row in record['runs']):
            rows = [row for row in record['runs'] if row['backend'] == backend]
            histogram_counts = {len(row['histograms']) for row in rows}
            if len(histogram_counts) != 1:
                raise ValueError('Histogram inventory changes across repetitions')
            events = record['input']['total_entries']
            metrics[backend] = dict(samples=len(rows), input_events=events,
                histogram_count=histogram_counts.pop(),
                execute_khz=statistics.median(row['execute_throughput_khz'] for row in rows),
                worker_khz=statistics.median(row['throughput_khz'] for row in rows),
                execute_us_per_input_event=statistics.median(row['execute_s']*1e6/events for row in rows),
                setup_s=statistics.median(row['setup_s'] for row in rows),
                peak_tree_rss_mib=statistics.median(row['sampled_tree_peak_rss_mib'] for row in rows),
                execute_s=[row['execute_s'] for row in rows],
                smt_sibling_max_busy_percent=max((value for row in rows
                    for cpu, value in row.get('host_cpu_observation', {}).get('busy_percent', {}).items()
                    if str(cpu) not in map(str, row.get('host_cpu_observation', {}).get('requested', []))), default=None))
        result['modes'][mode] = metrics
    if 'nominal' in result['modes']:
        for mode, values in result['modes'].items():
            for backend, metrics in values.items():
                baseline = result['modes']['nominal'][backend]['execute_us_per_input_event']
                metrics['execute_time_vs_nominal'] = metrics['execute_us_per_input_event']/baseline
                metrics['extra_us_vs_nominal'] = metrics['execute_us_per_input_event']-baseline
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.campaign)
    args.output.write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    main()
