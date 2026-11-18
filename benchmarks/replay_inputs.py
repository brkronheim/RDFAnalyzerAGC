"""Explicit local file replay for long single-graph benchmark workers.

Distinct campaign-owned symlink names preserve each logical occurrence through
readers that deduplicate filenames. Physical input data is never copied/changed.
"""
import copy
import math
from pathlib import Path

SCHEMA = 'agc-file-replay-v1'
MAX_OCCURRENCES = 100_000


def positive_int(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(name + ' must be a positive integer')
    return value


def scale_payload(reference, passes):
    """Each replay is an additional fill: sumw2 scales linearly too."""
    positive_int(passes, 'passes')
    result = copy.deepcopy({name: reference[name] for name in ('counts', 'histograms', 'bookkeeping')})
    for key, value in result['counts'].items():
        if type(value) is not int or value < 0:
            raise ValueError('oracle counts must be nonnegative integers')
        result['counts'][key] = value * passes
    for histogram in result['histograms'].values():
        for field in ('sumw', 'sumw2'):
            histogram[field] = [value * passes for value in histogram[field]]
    result['bookkeeping'] = {key: value * passes for key, value in result['bookkeeping'].items()}
    return result


def create_replay_inputs(validated, passes, directory):
    positive_int(passes, 'passes')
    if passes < 2:
        raise ValueError('replay requires at least two passes')
    sources = copy.deepcopy(validated['files'])
    if not sources or len(sources) * passes > MAX_OCCURRENCES:
        raise ValueError('replay file occurrence count exceeds bounded limit')
    for source in sources:
        url = source['url']
        if '://' in url:
            raise ValueError('file replay currently requires local inputs; remote replay is separate work')
        path = Path(url).resolve(strict=True)
        if not path.is_file() or path.stat().st_size != source['bytes']:
            raise ValueError('replay source is missing/incomplete: ' + url)
        if any(c in str(path) for c in (',', '\n', '\r')):
            raise ValueError('invalid replay source path')
        if type(source['entries']) is not int or source['entries'] < 0 or not source.get('sha256'):
            raise ValueError('replay requires checksummed source entries/bytes')
        source['url'] = str(path)
    if len({item['url'] for item in sources}) != len(sources):
        raise ValueError('physical replay sources must be unique')
    root = Path(directory).absolute()
    if any(c in str(root) for c in (',', '\n', '\r')):
        raise ValueError('replay directory must contain no comma or newline')
    root.mkdir(parents=True, exist_ok=False)
    files = []
    for replay in range(passes):
        subdirectory = root / f'pass-{replay:06d}'
        subdirectory.mkdir()
        for index, source in enumerate(sources):
            alias = subdirectory / f'input-{index:04d}.root'
            alias.symlink_to(source['url'])
            files.append({**source, 'url': str(alias), 'replay_source': source['url'],
                          'replay_pass': replay, 'replay_file_index': index})
    result = {'files': files, 'total_entries': passes * sum(item['entries'] for item in sources),
              'total_bytes': passes * sum(item['bytes'] for item in sources),
              'validation_outside_timing': True,
              'replay': {'schema': SCHEMA, 'passes': passes, 'source_files': sources,
                         'alias_directory': str(root), 'physical_files': len(sources),
                         'physical_bytes': sum(item['bytes'] for item in sources),
                         'cache_scope': 'same physical files revisited; page/server caches uncontrolled; not unique-data ingestion'}}
    load_replay_items(result)
    return result


def load_replay_items(document):
    """Validate aliases and their ordered source identities, preserving names."""
    replay = document['replay']
    if replay.get('schema') != SCHEMA:
        raise ValueError('unsupported replay manifest schema')
    passes = positive_int(replay['passes'], 'passes')
    sources, items = replay['source_files'], document['files']
    if passes < 2 or not sources or len(items) != passes * len(sources) or len(items) > MAX_OCCURRENCES:
        raise ValueError('replay occurrence inventory differs')
    root = Path(replay['alias_directory'])
    if not root.is_absolute():
        raise ValueError('replay alias directory must be absolute')
    if any(c in str(root) for c in (',', '\n', '\r')):
        raise ValueError('invalid replay alias directory')
    urls = set()
    for position, item in enumerate(items):
        replay_index, source_index = divmod(position, len(sources))
        source = sources[source_index]
        expected = root / f'pass-{replay_index:06d}' / f'input-{source_index:04d}.root'
        alias = Path(item['url'])
        if str(alias) != str(expected) or str(alias) in urls or not alias.is_symlink():
            raise ValueError('replay requires distinct ordered campaign-owned symlink occurrences')
        urls.add(str(alias))
        if item.get('replay_pass') != replay_index or item.get('replay_file_index') != source_index:
            raise ValueError('replay occurrence order differs')
        if item.get('replay_source') != source['url'] or alias.resolve(strict=True) != Path(source['url']).resolve(strict=True):
            raise ValueError('replay alias target differs')
        if any(item.get(key) != source.get(key) for key in ('entries', 'bytes', 'sha256')):
            raise ValueError('replay source identity differs')
        if alias.stat().st_size != source['bytes']:
            raise ValueError('replay source bytes changed')
    return [dict(item) for item in items]


def replay_coverage(items, chunks):
    """Prove no missing/duplicated chunk ranges for each logical file occurrence."""
    expected = {item['url']: item['entries'] for item in items}
    observed = {name: [] for name in expected}
    for chunk in chunks:
        name = chunk.get('filename', chunk.get('file'))
        if name not in expected:
            raise ValueError('unknown replay chunk occurrence: ' + str(name))
        start = chunk.get('entrystart', chunk.get('start'))
        stop = chunk.get('entrystop', chunk.get('stop'))
        if type(start) is not int or type(stop) is not int or stop <= start or chunk['entries'] != stop-start:
            raise ValueError('invalid replay chunk range')
        observed[name].append((start, stop))
    for name, total in expected.items():
        offset = 0
        for start, stop in sorted(observed[name]):
            if start != offset:
                raise ValueError('duplicate or missing replay chunk range: ' + name)
            offset = stop
        if offset != total:
            raise ValueError('replay occurrence not fully processed: ' + name)
    return {'complete': True, 'logical_files': len(expected),
            'entries': sum(expected.values()), 'chunks': len(chunks)}


def calibrated_passes(calibration, backends, chunksizes, target_s, headroom=1.15):
    if not math.isfinite(target_s) or target_s <= 0 or not math.isfinite(headroom) or headroom < 1:
        raise ValueError('positive finite target and headroom >=1 required')
    if calibration.get('complete') is not True or calibration.get('runtime_verified_unchanged') is not True:
        raise ValueError('completed immutable calibration campaign required')
    entries = calibration['input']['total_entries']
    positive_int(entries, 'calibration entries')
    rates, covered = [], set()
    for row in calibration['runs']:
        backend, chunk = row['backend'], row.get('requested_chunksize')
        if backend not in backends or (chunk is not None and chunk not in chunksizes):
            continue
        if row.get('comparison', {}).get('equal') is not True:
            raise ValueError('calibration row has not passed numerical validation')
        elapsed = row['execute_s']
        if not isinstance(elapsed, (int, float)) or not math.isfinite(elapsed) or elapsed <= 0:
            raise ValueError('invalid calibration execution time')
        if row['counts']['input'] != entries:
            raise ValueError('calibration input denominator differs')
        covered.add((backend, chunk))
        rates.append(entries / elapsed)
    for backend in backends:
        points = [chunk for candidate, chunk in covered if candidate == backend]
        if not points or (None not in points and not set(chunksizes).issubset(points)):
            raise ValueError('missing calibration points for ' + backend)
    return max(2, math.ceil(target_s * max(rates) * headroom / entries))
