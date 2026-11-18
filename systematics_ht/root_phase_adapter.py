"""Manifest-bound wrapper around the separately validated public ROOT INFO parser.

No ROOT import, logger activation, process or event work occurs here. Format
readiness does not establish native driver/runtime or physics acceptance.
"""
import importlib.util
import os
from pathlib import Path

import sustained_campaign as campaign

REPO = Path(os.environ.get('RDF_AGC_REPO_ROOT', Path(__file__).resolve().parents[3])).resolve()
PARSER = REPO / 'benchmarks/ux_nd_facade_sustained_20261108/root_info_clock.py'
READINESS = PARSER.parent / 'logging-probe-v4/CLOCK_READINESS.json'
MARKERS = ('Starting event loop number', 'Finished event loop number')


def make_phase_parser(expected_readiness_sha256, *, readiness_path=READINESS, parser_path=PARSER):
    readiness_path, parser_path = Path(readiness_path).resolve(), Path(parser_path).resolve()
    if campaign.digest(readiness_path) != expected_readiness_sha256:
        raise ValueError('reviewed ROOT clock-format readiness metadata changed')
    record = campaign.read(readiness_path)
    expected_parser = record.get('files_sha256', {}).get(str(parser_path))
    version = record.get('actual_result', {}).get('root_version')
    if record.get('accepted') is not True or version != '6.40.04' or not expected_parser or campaign.digest(parser_path) != expected_parser:
        raise ValueError('matching accepted ROOT INFO parser/version required')
    dependencies = {str(readiness_path): expected_readiness_sha256, str(parser_path): expected_parser}
    spec = importlib.util.spec_from_file_location('frozen_ht10_root_info_clock', parser_path)
    parser = importlib.util.module_from_spec(spec);spec.loader.exec_module(parser)
    def phase(result, row, stdout, stderr, identity):
        if any(campaign.digest(path) != sha for path, sha in dependencies.items()):
            raise ValueError('ROOT phase parser/format guard changed during campaign')
        if result.get('counts', {}).get('input') != identity['entries'] or type(result.get('event_loops')) is not int or result['event_loops'] != 1:
            raise ValueError('ROOT phase wrapper requires observed full input count/one graph loop')
        log = Path(row['result']).with_suffix('.native.log') if row['backend'] == 'bamboo-compiled' else Path(stderr)
        for other in (Path(stdout), Path(stderr)):
            if other != log and any(marker in other.read_text() for marker in MARKERS):
                raise ValueError('unexpected ROOT loop marker outside the selected native stream')
        parsed = parser.parse_info_log(log.read_text(), root_version=version)
        return dict(schema='agc-ht10-root-loop-clock-v1', accepted=True,
            scope='validated log-format and manifest/count wrapper only; caller still verifies native/runtime/owned/full-output proof',
            input_manifest_sha256=identity['sha256'], processed_entries=identity['entries'], loop_count=parsed['loop_count'],
            event_loop_s=parsed['event_loop_s'], event_loop_cpu_s=parsed['event_loop_cpu_s'],
            duration_guard_lower_bound_s=parsed['duration_guard_lower_bound_s'], duration_guard_margin_s=parsed['duration_guard_margin_s'],
            clock_source=parsed['clock_source'], root_version=version, log_sha256={str(log): campaign.digest(log)},
            parser_dependencies_sha256=dependencies, parsed_clock=parsed)
    phase.phase_root_libraries = {item['path']: item['sha256'] for item in record['actual_result']['libraries'].values()}
    phase.phase_parser_dependencies = dependencies
    return phase
