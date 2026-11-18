#!/usr/bin/env python3
"""Read-only full-output comparison of a generated compiled Bamboo HT10 result."""
import argparse
import json
from pathlib import Path
from compiled_support import compare_saved,digest


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument('--candidate',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();candidate=json.loads(args.candidate.read_text());reference=json.loads(args.reference.read_text())
    if candidate.get('bamboo_version')!='1.1.0':raise ValueError('pinned compiled worker metadata required')
    if reference.get('backend') not in ('core','bare','python','coffea','columnflow','bamboo-dataframe','stdlib-fixture-oracle'):
        raise ValueError('recognized independent reference required')
    if reference['backend']!='stdlib-fixture-oracle' and (type(reference.get('event_loops')) is not int or reference['event_loops']!=1):
        raise ValueError('independent reference requires one event loop')
    comparison=compare_saved(candidate,reference)
    record=dict(numerical_equal=comparison['equal'],comparison=comparison,accepted_for_timing=False,
        scope='full saved-output comparison only; declared manifest identity, no data rehash or throughput acceptance',
        candidate_sha256=digest(args.candidate),reference_sha256=digest(args.reference))
    with args.output.open('x') as stream:json.dump(record,stream,indent=2);stream.write('\n')
    if not comparison['equal']:raise SystemExit('compiled Bamboo result differs')


if __name__=='__main__':main()
