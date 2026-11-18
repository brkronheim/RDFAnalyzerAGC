#!/usr/bin/env python3
"""File-only full-output comparison. This never runs backends or accepts timing."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from contract import COUNT_KEYS,HIST_KEYS,contract_sha256


def validate(document):
    if document.get('schema')!='agc-4j1b-systematics-result-v1' or document.get('contract_sha256')!=contract_sha256():
        raise ValueError('wrong/missing declared physics contract')
    if set(document.get('counts',{}))!=set(COUNT_KEYS):raise ValueError('count inventory differs')
    for value in document['counts'].values():
        if type(value) is not int or value<0:raise ValueError('invalid count')
    if any(document['counts'][key]>document['counts']['input'] for key in COUNT_KEYS[1:]):raise ValueError('selected count exceeds input')
    if set(document.get('histograms',{}))!=set(HIST_KEYS):raise ValueError('histogram inventory differs')
    for hist in document['histograms'].values():
        if set(hist)!={'sumw','sumw2'}:raise ValueError('histogram fields differ')
        for field,values in hist.items():
            if not isinstance(values,list) or len(values)!=27:raise ValueError('flow-inclusive histogram size differs')
            if any(type(value) not in (int,float) or not math.isfinite(value) or field=='sumw2' and value<0 for value in values):raise ValueError('invalid histogram value/variance')
    if set(document.get('bookkeeping',{}))!={'genweight_sum','genweight_sign_sum'}:raise ValueError('bookkeeping inventory differs')
    if any(type(value) not in (int,float) or not math.isfinite(value) for value in document['bookkeeping'].values()):raise ValueError('invalid bookkeeping')


def compare_outputs(candidate,reference):
    validate(candidate);validate(reference)
    differences=[]
    if candidate['counts']!=reference['counts']:differences.append('counts')
    for key in HIST_KEYS:
        for field in ('sumw','sumw2'):
            if any(not math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-8) for a,b in zip(candidate['histograms'][key][field],reference['histograms'][key][field])):
                differences.append(key+'/'+field)
    for key in reference['bookkeeping']:
        if not math.isclose(candidate['bookkeeping'][key],reference['bookkeeping'][key],rel_tol=1e-10,abs_tol=1e-8):differences.append('bookkeeping/'+key)
    return dict(equal=not differences,differences=differences,rtol=1e-10,atol=1e-8)


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument('--candidate',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--input-list',type=Path,required=True)
    parser.add_argument('--reference-kind',choices=('fixture','native'),required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    candidate=json.loads(args.candidate.read_text());reference=json.loads(args.reference.read_text())
    if candidate.get('backend')!='bamboo-dataframe' or candidate.get('bamboo_version')!='1.1.0' or type(candidate.get('event_loops')) is not int or candidate['event_loops']!=1:
        raise ValueError('actual pinned Bamboo dataframe result and one event loop required')
    if args.reference_kind=='fixture':
        if reference.get('backend')!='stdlib-fixture-oracle':raise ValueError('fixture reference backend differs')
    elif reference.get('backend') not in ('core','bare','python','coffea','columnflow') or type(reference.get('event_loops')) is not int or reference['event_loops']!=1:
        raise ValueError('independent native reference and one event loop required')
    manifest=json.loads(args.input_list.read_text());files=manifest['files']
    if not files or any(type(item.get('entries')) is not int or item['entries']<0 or not item.get('url') or type(item.get('bytes')) is not int or item['bytes']<=0 or len(item.get('sha256',''))!=64 for item in files):
        raise ValueError('complete declared input identities required')
    identity=hashlib.sha256(args.input_list.read_bytes()).hexdigest();urls=[item['url'] for item in files]
    for document in (candidate,reference):
        if document.get('input_manifest_sha256')!=identity or document.get('input_urls')!=urls or document['counts']['input']!=sum(item['entries'] for item in files):raise ValueError('ordered input identity or event count differs')
    comparison=compare_outputs(candidate,reference)
    record=dict(scope='file-only output readiness; manifest identities declared, actual input bytes not rehashed here',
        numerical_equal=comparison['equal'],comparison=comparison,reference_kind=args.reference_kind,
        native_oracle_accepted=args.reference_kind=='native' and comparison['equal'],accepted_for_timing=False,
        candidate_sha256=hashlib.sha256(args.candidate.read_bytes()).hexdigest(),reference_sha256=hashlib.sha256(args.reference.read_bytes()).hexdigest(),input_manifest_sha256=identity)
    with args.output.open('x') as stream:json.dump(record,stream,indent=2);stream.write('\n')
    if not comparison['equal']:raise SystemExit('full output comparison failed')


if __name__=='__main__':main()
