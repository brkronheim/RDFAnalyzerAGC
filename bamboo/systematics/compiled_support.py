"""Stdlib identity and serialization contracts for the compiled Bamboo HT10 adapter."""
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

from contract import COUNT_KEYS,HIST_KEYS,LABELS,contract_sha256
from readiness import compare_outputs,validate


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def scalar_definitions(nominal_node,shifted_node):
    for node in (nominal_node,shifted_node):
        if not isinstance(node,str) or not re.fullmatch(r'df[0-9]+',node):raise ValueError('unexpected generated dataframe node')
    return ['results.inputCount = df0.Count();',
        f'results.selectedCount = {nominal_node}.Count();',f'results.shiftedCount = {shifted_node}.Count();',
        'results.generatorSum = df0.Define("agc_genweight", [](float w) { return double(w); }, {"genWeight"}).Sum<double>("agc_genweight");',
        'results.generatorSignSum = df0.Define("agc_sign", [](float w) { return double((w>0)-(w<0)); }, {"genWeight"}).Sum<double>("agc_sign");',
        'results.scalars.emplace_back(results.inputCount); results.scalars.emplace_back(results.selectedCount); results.scalars.emplace_back(results.shiftedCount); results.scalars.emplace_back(results.generatorSum); results.scalars.emplace_back(results.generatorSignSum);']


def export_definitions(names):
    if set(names)!=set(LABELS) or len(set(names.values()))!=10:raise ValueError('exact unique histogram name mapping required')
    pairs=', '.join('{'+json.dumps(names[label])+', '+json.dumps('4j1b/'+label)+'}' for label in LABELS)
    return ['const char* kContractSha256 = '+json.dumps(contract_sha256())+';',
        'const std::array<std::pair<const char*, const char*>, 10> kHistogramKeys = {{ '+pairs+' }};']


def load_inputs(path):
    document=json.loads(Path(path).read_text());files=document['files'] if isinstance(document,dict) else document
    urls=[item['url'] if isinstance(item,dict) else item for item in files]
    if not urls or any(not isinstance(url,str) or not url or '\n' in url or '\r' in url or '://' in url for url in urls):
        raise ValueError('compiled adapter supports only nonempty local newline-free input URLs')
    return urls


def runtime_libraries(binary):
    completed=subprocess.run(['ldd',str(binary)],capture_output=True,text=True,check=True,timeout=30)
    if 'not found' in completed.stdout+completed.stderr:raise ValueError('unresolved compiled runtime library')
    result={}
    for line in completed.stdout.splitlines():
        match=re.match(r'\s*(\S+)\s+=>\s+(/.+?)\s+\(0x[0-9a-f]+\)',line)
        loader=re.match(r'\s*(/\S+)\s+\(0x[0-9a-f]+\)',line)
        if match:name,path=match.groups()
        elif loader:path=loader.group(1);name=Path(path).name
        else:continue
        if name in result or not Path(path).is_file():raise ValueError('ambiguous/missing resolved runtime library')
        result[name]=dict(path=path,sha256=digest(path))
    if not result:raise ValueError('no compiled shared runtime dependencies resolved')
    return result


def validate_build_manifest(build_dir):
    build_dir=Path(build_dir).resolve();manifest=json.loads((build_dir/'ht10-build.json').read_text())
    if manifest.get('schema')!='bamboo-compiled-ht10-build-v1' or manifest.get('complete') is not True or manifest.get('bamboo_version')!='1.1.0' or manifest.get('contract_sha256')!=contract_sha256():
        raise ValueError('incomplete/wrong compiled build manifest')
    binary=build_dir/'bambooExecutor'
    if digest(binary)!=manifest.get('executable_sha256'):raise ValueError('compiled executable changed')
    for path,value in manifest['source_sha256'].items():
        if digest(path)!=value:raise ValueError('compiled source/template changed: '+path)
    for name,value in manifest['generated_sha256'].items():
        if digest(build_dir/name)!=value:raise ValueError('generated source changed: '+name)
    if runtime_libraries(binary)!=manifest['runtime_libraries']:raise ValueError('compiled runtime resolution/content changed')
    return manifest,binary


def validate_native_output(document):
    validate(document)
    if document.get('backend')!='bamboo-compiled' or type(document.get('event_loops')) is not int or document['event_loops']!=1:
        raise ValueError('compiled Bamboo output requires one actual event loop')
    for clock in ('native_setup_s','native_execute_s'):
        value=document.get(clock)
        if type(value) not in (int,float) or not math.isfinite(value) or value<=0:raise ValueError('invalid native compiled clock')


def compare_saved(candidate,reference):
    validate_native_output(candidate);comparison=compare_outputs(candidate,reference)
    for field in ('input_manifest_sha256','input_urls'):
        if not candidate.get(field) or candidate.get(field)!=reference.get(field):raise ValueError('ordered input identity differs')
    return comparison
