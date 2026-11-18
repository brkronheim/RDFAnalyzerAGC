#!/usr/bin/env python3
"""Revalidate all six accepted HT10 blocks and aggregate their distinct studies.

Reads recorded evidence only. No analysis, ROOT, plotting or dataset import.
An incomplete or changed campaign cannot produce a partial performance report.
"""
import argparse
import hashlib
import json
from pathlib import Path
import statistics

import followup_driver
import sustained_campaign as campaign


def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            value.update(block)
    return value.hexdigest()


def distribution(values):
    return dict(median=statistics.median(values), minimum=min(values), maximum=max(values))


def report(plan):
    followup_driver.guard(plan)
    first = followup_driver.first_report(plan)
    state_path = Path(plan['output']) / 'STATE.json'
    state = campaign.read(state_path)
    if (state.get('schema') != 'agc-ht10-followup-state-v1' or state.get('accepted') is not True
            or state.get('phase') != 'complete' or state.get('plan_sha256') != plan['plan_sha256']
            or [row['block'] for row in state.get('rows', [])] != list(followup_driver.ORDER)
            or state.get('first_report_sha256') != campaign.finite.canonical_hash(first)):
        raise ValueError('complete accepted contiguous five-block continuation and unchanged first report required')
    reports = [('principal-pair0', first)]
    artifacts = {str(state_path): digest(state_path), **plan['metadata_sha256']}
    queue = Path(plan['first_queue'])
    for name in ('STATE.json', 'REPORT.json', 'CAPTURE.json', 'ROOT_REVIEW.json', 'HOST_CONTEXT.json'):
        path = queue / name
        artifacts[str(path)] = digest(path)
    for saved, row in zip(state['rows'], plan['rows']):
        if digest(saved['report']) != saved['sha256']:
            raise ValueError('saved accepted block report bytes changed')
        current = followup_driver.accepted_report(plan, row)
        if campaign.read(saved['report']) != current:
            raise ValueError('saved and freshly revalidated block reports differ')
        artifacts[saved['report']] = saved['sha256']
        reports.append((row['block'], current))
    first_plan = followup_driver.checked_plan(plan['first_principal_plan'])
    sustained = first_plan['sustained_plan']
    expected = {job['id']: job for job in sustained['jobs']}
    if len(expected) != 78 or len(sustained['jobs']) != 78:
        raise ValueError('exact complete78worker source inventory required')
    workers, seen = [], set()
    principal_ratios, chunk_ratios = [], []
    for block, recorded in reports:
        study = 'principal' if block.startswith('principal-') else 'chunks'
        pair = int(block[-1])
        schema = 'agc-ht10-' + ('principal' if study == 'principal' else 'chunk') + '-report-v1'
        if (recorded.get('schema') != schema or recorded.get('accepted') is not True
                or recorded.get('block') != block or recorded.get('logical_events') != sustained['logical_events']
                or len(recorded.get('workers', [])) != (14 if study == 'principal' else 12)):
            raise ValueError('complete correctly scoped accepted block report required')
        for path, sha in recorded['artifact_sha256'].items():
            if path in artifacts and artifacts[path] != sha:
                raise ValueError('conflicting shared evidence identity')
            # The underlying reporters recheck these bytes. Keep a final common
            # immutable-evidence boundary before exporting aggregate claims.
            if digest(path) != sha:
                raise ValueError('accepted report artifact drift')
            artifacts[path] = sha
        for row in recorded['workers']:
            name = row['job']
            job = expected.get(name)
            if (job is None or name in seen or job['study'] != study or job['pair'] != pair
                    or row.get('variant') != job['variant'] or row.get('direction') != job['direction']
                    or row.get('pair') != pair):
                raise ValueError('unique exact study/pair/variant/direction worker inventory required')
            seen.add(name)
            workers.append(dict(row, study=study, requested_chunksize=job['chunksize']))
        if study == 'principal':
            principal_ratios.extend(dict(row, pair=pair) for row in recorded['paired_core_bare_ratios'])
        else:
            chunk_ratios.extend(dict(row, pair=pair) for row in recorded['paired_chunk_ratios'])
    if seen != set(expected):
        raise ValueError('all78 accepted workers required; partial results are not a campaign report')
    summaries = []
    for study, variants in (('principal', campaign.PRINCIPAL), ('chunks', campaign.CHUNK_STUDY)):
        for variant in variants:
            rows = [row for row in workers if row['study'] == study and row['variant'] == variant]
            if (len(rows) != 6 or {(row['pair'], row['direction']) for row in rows}
                    != {(pair, direction) for pair in range(3) for direction in ('forward', 'reverse')}):
                raise ValueError('three complete forward/reverse pairs per study/variant required')
            scopes = sorted({row['processing_scope'] for row in rows})
            qualification = sorted({row['duration_qualification'] for row in rows})
            summaries.append(dict(study=study, variant=variant, workers=6,
                processing_scope=scopes, duration_qualification=qualification,
                processing_khz=distribution([row['processing_khz'] for row in rows]),
                process_khz=distribution([row['process_khz'] for row in rows]),
                verified_root_loop_khz=distribution([row['verified_root_loop_khz'] for row in rows])
                    if all(row['verified_root_loop_khz'] is not None for row in rows) else None,
                peak_observed_tree_rss_mib=distribution([row['peak_observed_tree_rss_kib'] / 1024 for row in rows])))
    expected_principal = {(pair, direction) for pair in range(3) for direction in ('forward', 'reverse')}
    expected_chunks = {(pair, direction, backend, size) for pair in range(3)
        for direction in ('forward', 'reverse') for backend in ('coffea', 'columnflow') for size in (500000, 2000000)}
    if (len(principal_ratios) != 6 or len(chunk_ratios) != 24
            or {(row['pair'], row['direction']) for row in principal_ratios} != expected_principal
            or {(row['pair'], row['direction'], row['backend'], row['chunksize']) for row in chunk_ratios} != expected_chunks
            or any(row['reference_chunksize'] != 1000000 for row in chunk_ratios)):
        raise ValueError('all paired core/bare and chunk-size ratios required')
    followup_driver.guard(plan)
    if campaign.finite.canonical_hash(followup_driver.first_report(plan)) != state['first_report_sha256']:
        raise ValueError('first accepted report changed during aggregation')
    if any(digest(path) != sha for path, sha in artifacts.items()):
        raise ValueError('aggregate immutable evidence changed during export')
    return dict(schema='agc-ht10-complete-campaign-report-v1', accepted=True,
        followup_plan_sha256=plan['plan_sha256'], sustained_plan_sha256=sustained['plan_sha256'],
        logical_events_per_worker=sustained['logical_events'], common_passes=sustained['common_passes'],
        physical_events=sustained['physical_events'], workers=workers, summaries=summaries,
        paired_core_bare_ratios=principal_ratios, paired_chunk_ratios=chunk_ratios,
        artifact_sha256=artifacts, source_sha256={**followup_driver.sources(), str(Path(__file__).resolve()): digest(__file__)},
        scope='all78 recorded accepted workers revalidated; principal and chunk1M rows are separate studies',
        limitations=['HT10 weights and one-sided shape subset; not the full integrated AGC ML task',
            'shared-host repeated local physical files; no independent-event, WAN or HL-LHC ingestion claim',
            'native independently verified ROOT loops and array whole processing windows have distinct scopes',
            'six workers per variant are three forward/reverse pairs, not six independent datasets',
            'RSS is a sampled owned-tree maximum; not continuous peak, PSS or an allocation bound'])


def markdown(result):
    if result.get('schema') != 'agc-ht10-complete-campaign-report-v1' or result.get('accepted') is not True:
        raise ValueError('accepted complete campaign report required for presentation')
    lines = ['# Complete HT10 sustained comparison', '',
        str(len(result['workers'])) + ' accepted workers; ' + format(result['logical_events_per_worker'], ',')
            + ' logical input events each over ' + str(result['common_passes']) + ' passes. Each qualified processing interval is at least300seconds.', '',
        'Each rate is the median [minimum, maximum] across three forward/reverse pairs. Full per-worker clocks, source/input identities, output/flow/Sumw2 checks and paired ratios remain in the JSON report. The principal and chunk1M samples remain separate studies.', '']
    def cell(value):
        if value is None:
            return 'n/a'
        return '{median:.1f} [{minimum:.1f}, {maximum:.1f}]'.format(**value)
    for study, title in (('principal', 'Seven-implementation principal study'), ('chunks', 'Independent array chunk-size study')):
        lines += ['## ' + title, '',
            '| Variant | Processing kHz | ROOT loop kHz | Owned process kHz | Observed tree RSS MiB |',
            '|---|---:|---:|---:|---:|']
        for row in result['summaries']:
            if row['study'] == study:
                lines.append('| {} | {} | {} | {} | {} |'.format(row['variant'], cell(row['processing_khz']),
                    cell(row['verified_root_loop_khz']), cell(row['process_khz']), cell(row['peak_observed_tree_rss_mib'])))
        lines.append('')
    lines += ['## Paired core/bare observations', '',
        '| Pair | Direction | ROOT loop kHz ratio core/bare | Processing kHz ratio | Owned-process kHz ratio |',
        '|---|---|---:|---:|---:|']
    for row in result['paired_core_bare_ratios']:
        lines.append('| {} | {} | {:.4f} | {:.4f} | {:.4f} |'.format(row['pair'], row['direction'],
            row['core_over_bare_verified_loop_khz'], row['core_over_bare_processing_khz'], row['core_over_bare_process_khz']))
    lines += ['', '## Scope', ''] + ['- ' + text for text in result['limitations']]
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--followup-plan', type=Path, required=True)
    parser.add_argument('--format', choices=('json', 'markdown'), default='json')
    args = parser.parse_args()
    result = report(campaign.read(args.followup_plan))
    print(markdown(result) if args.format == 'markdown' else json.dumps(result, indent=2, allow_nan=False), end='\n')


if __name__ == '__main__':
    main()
