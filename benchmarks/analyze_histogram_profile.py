#!/usr/bin/env python3
"""Account exclusive instruction costs without summing inclusive call stacks."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from profile_histogram_booking import instruction_total


def exclusive_costs(path):
    """Read one Ir/line dump; call-edge costs are inclusive and excluded."""
    names, objects = {}, {}
    current, current_object = None, 'unknown object'
    skip_edge = False
    costs = Counter()
    def resolve(text, table):
        match = re.fullmatch(r'\((\d+)\)(?: (.*))?', text)
        if not match:
            return text
        key, value = match.groups()
        if value is not None:table[key] = value
        if key not in table:raise ValueError('unknown compressed symbol ID: '+key)
        return table[key]
    for line in Path(path).read_text().splitlines():
        if line.startswith('positions:') and line.split()[1:] != ['line']:
            raise ValueError('expected line-position Callgrind data')
        if line.startswith('ob='):
            current_object = resolve(line[3:], objects)
        elif line.startswith('cob='):
            resolve(line[4:], objects)
        elif line.startswith('fn='):
            current = resolve(line[3:], names); skip_edge = False
        elif line.startswith('cfn='):
            resolve(line[4:], names)
        elif line.startswith('calls='):
            skip_edge = True
        elif line and line[0] in '*+-0123456789':
            fields = line.split()
            if len(fields) != 2:raise ValueError('expected one Ir cost per position')
            value = int(fields[1])
            if skip_edge:
                skip_edge = False
            else:
                if current is None:raise ValueError('instruction costs precede a function')
                costs[current_object, current] += value
    expected = instruction_total(path)
    if sum(costs.values()) != expected:
        raise ValueError(f'exclusive accounting differs from total: {sum(costs.values())} != {expected}')
    return costs


def category(name, obj):
    if 'RunAndCheckFilters' in name:return 'event loop dispatch'
    if 'CountHelper' in name:return 'count actions'
    if 'RFilter<' in name or 'RFilterBase' in name:return 'selection filters'
    if any(token in name for token in ('Histo1D', 'FillHelper', 'TH1::', 'TH1D::', 'TAxis::')):return 'histograms'
    if any(token in name for token in ('RDefineReader', 'RDefine<', 'RDefineBase', 'RColumnReader', 'RColumnValue')):return 'definitions and column dispatch'
    if any(token in name for token in ('BDTManager', 'FastForest')):return 'native inference'
    if 'correction::' in name or 'CorrectionManager' in name:return 'corrections'
    if any(token in name for token in ('TTreeReader', 'TBranch', 'TLeaf', 'TBasket', 'TFile', 'InputCache', 'RTreeColumnReader', 'LZ4', 'R__unzip')):return 'input and decompression'
    if any(token in name for token in ('memcpy', 'memmove', 'memset', 'malloc', 'free', 'operator new', 'operator delete', 'NRT_')):return 'allocation and memory operations'
    if name == '???' or name.startswith('0x'):return 'unresolved or JIT code'
    return 'other native code'


def analyze(root):
    root = Path(root)
    state = json.loads((root/'profile.json').read_text())
    if state.get('status') != 'complete':raise ValueError('instruction comparison is incomplete')
    result = dict(schema='agc-exclusive-instruction-analysis-v1', profiles={},
        source_sha256=hashlib.sha256((root/'profile.json').read_bytes()).hexdigest(),
        driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scope='exclusive event-filter/action instruction counts on one file under Valgrind; not wall time, sampled cycles or full-workload attribution')
    for row in state['profiles']:
        if row['status'] != 'accepted' or not row['comparison']['equal']:raise ValueError('profile is not accepted')
        path = root/row['profile']/'callgrind.out'
        costs = exclusive_costs(path)
        grouped = Counter()
        for (obj, name), value in costs.items():grouped[category(name, obj)] += value
        total = sum(costs.values())
        result['profiles'][row['profile']] = dict(total_instructions=total,
            input_events=row['counts']['input'],
            instructions_per_input_event=total/row['counts']['input'],
            categories=dict(grouped), source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            top_functions=[dict(object=obj, function=name, instructions=value)
                           for (obj, name), value in costs.most_common(30)])
    baseline = result['profiles']['python-old']['total_instructions']
    for metrics in result['profiles'].values():metrics['instruction_ratio_vs_control'] = metrics['total_instructions']/baseline
    return result


def plot_costs(data, prefix):
    """Publication/export artifacts, separate from event processing."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    names=('python-old','python','python-batch')
    groups=(('Selection filters',('selection filters',),'#4477aa'),
            ('Count actions',('count actions',),'#ee6677'),
            ('Loop / column dispatch',('event loop dispatch','definitions and column dispatch'),'#ccbb44'),
            ('Histograms / inference / corrections / input',('histograms','native inference','corrections','input and decompression'),'#228833'),
            ('Other / unresolved JIT',('allocation and memory operations','unresolved or JIT code','other native code'),'#aaaaaa'))
    fig,ax=plt.subplots(figsize=(8.2,5.6));bottom=np.zeros(3)
    for label,keys,color in groups:
        values=np.array([sum(data['profiles'][name]['categories'][key] for key in keys)/data['profiles'][name]['input_events']/1000 for name in names])
        ax.bar(np.arange(3),values,bottom=bottom,width=.6,color=color,label=label)
        bottom+=values
    for index,value in enumerate(bottom):ax.text(index,value+.6,f'{value:.1f}',ha='center',fontsize=11)
    ax.set_xticks(range(3),('Previous module\nordinary','Candidate\nordinary','Candidate\nbatch'))
    ax.set_ylabel('Thousands of exclusive instructions / input event')
    ax.set_title('AGC weight-only event-loop instruction profile',pad=12)
    ax.set_ylim(0,max(bottom)*1.14);ax.spines[['top','right']].set_visible(False)
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.15),frameon=False,ncol=2,fontsize=8.5)
    fig.text(.5,.015,'One 36,651-event ttbar file; identical physics outputs. Instrumented counts, not throughput.',ha='center',fontsize=8)
    fig.subplots_adjust(bottom=.29,left=.12,right=.98,top=.9)
    for suffix in ('.pdf','.png'):fig.savefig(str(prefix)+suffix,dpi=180,bbox_inches='tight')
    plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',type=Path);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--plot-prefix',type=Path)
    args=parser.parse_args();result=analyze(args.profile)
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    if args.plot_prefix:plot_costs(result,args.plot_prefix)


if __name__=='__main__':main()
