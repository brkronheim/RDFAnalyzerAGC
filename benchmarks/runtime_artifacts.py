"""Freeze the project-owned dynamic runtime without copying the external ROOT ABI.

Build modules use DT_RPATH, which precedes LD_LIBRARY_PATH. Preload the frozen
SONAMEs for RDF workers so a subsequent build cannot replace their libraries.
Coffea/Pocket workers must retain their own Python package runtime.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil


def sha256(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def copy_verified(source, destination):
    source, destination = Path(source), Path(destination)
    before = source.stat()
    expected = sha256(source)
    shutil.copy2(source, destination)
    after = source.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise RuntimeError(f'artifact changed during staging: {source}')
    if sha256(source) != expected or sha256(destination) != expected:
        raise RuntimeError(f'artifact changed during staging: {source}')
    return expected


def freeze_python_frontend(repository,destination):
    """Snapshot the top-level frontend closure without replacing staged modules.

    Existing native binding files can share the destination. All Python sources
    are checked again after copying, so concurrent edits cannot silently produce
    an accepted mixed source snapshot. No module is imported while staging.
    """
    source=Path(repository)/'core/python';destination=Path(destination)
    files=sorted(source.glob('*.py'))
    if not (source/'rdfanalysis.py').is_file():raise ValueError('frontend source is missing rdfanalysis.py')
    if any((destination/path.name).exists() or (destination/path.name).is_symlink() for path in files):
        raise ValueError('refusing to overwrite an existing frozen Python frontend')
    destination.mkdir(parents=True,exist_ok=True)
    hashes={path.name:copy_verified(path,destination/path.name) for path in files}
    if sorted(path.name for path in source.glob('*.py'))!=sorted(hashes):
        raise RuntimeError('frontend source inventory changed during staging')
    if any(sha256(source/name)!=expected for name,expected in hashes.items()):
        raise RuntimeError('frontend source changed during staging')
    return hashes


def runtime_hashes(directory):
    """Content inventory; generated Python bytecode is outside the snapshot."""
    root=Path(directory)
    return {str(path.relative_to(root)):sha256(path) for path in sorted(root.rglob('*'))
            if path.is_file() and '__pycache__' not in path.relative_to(root).parts and path.suffix!='.pyc'}


def runtime_matches(directory,expected):
    """Check both content and inventory, so an added shadow module is detected."""
    if not isinstance(expected,dict):raise ValueError('runtime hashes must be a mapping')
    for name in expected:
        if not isinstance(name,str) or Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('runtime hash keys must be relative paths inside the snapshot')
    return runtime_hashes(directory)==expected


def freeze_project_libraries(runtime, repository, *, build_directory=None):
    runtime = Path(runtime)
    build = Path(build_directory) if build_directory is not None else Path(repository) / 'build'
    library = runtime / 'lib'
    if library.exists():
        return {'origin': 'reused frozen library payload', 'loader': 'LD_PRELOAD SONAMEs'}
    library.mkdir()
    origins = {}
    adaptor = build / 'core/xrd'
    # Read the configured library rather than guessing a downloaded version.
    cache = (build / 'CMakeCache.txt').read_text().splitlines()
    adaptor_enabled='RDF_ENABLE_XRD_ADAPTOR:BOOL=OFF' not in cache
    candidates = [adaptor / 'libRDFXrdAdaptor.so'] if adaptor_enabled else []
    if adaptor_enabled:
        candidates += sorted(adaptor.glob('*.pcm')) + sorted(adaptor.glob('*.rootmap')) + sorted(adaptor.glob('*.h'))
    onnx = next((line.split('=', 1)[1] for line in cache if line.startswith('ONNXRUNTIME_LIBRARY:FILEPATH=')), None)
    if onnx and not onnx.endswith('-NOTFOUND'):
        directory = Path(onnx).parent
        candidates += sorted(directory.glob('libonnxruntime*.so*'))
        for name in ('LICENSE', 'ThirdPartyNotices.txt'):
            source = directory.parent / name
            if source.is_file():
                candidates.append(source)
    for source in candidates:
        destination = library / source.name
        # Dereference source symlinks, including SONAME aliases. The independent
        # files are small enough here and remain portable inside the snapshot.
        origins[source.name] = {'source': str(source), 'sha256': copy_verified(source, destination)}
    required=(["libRDFXrdAdaptor.so"] if adaptor_enabled else [])+(["libonnxruntime.so.1"] if 'libonnxruntime.so.1' in origins else [])
    (library/'runtime-libraries.json').write_text(json.dumps({'required_sonames':required},indent=2))
    return {'origin': 'configured build at staging', 'build_directory': str(build), 'files': origins,
            'loader': 'LD_PRELOAD SONAMEs', 'external_abi': 'ROOT, XRootD, compiler and system libraries are environment-owned'}


def rdf_runtime_environment(runtime, environment):
    result = dict(environment)
    library = Path(runtime) / 'lib'
    if not library.is_dir():
        return result
    manifest=library/'runtime-libraries.json'
    if manifest.is_file():
        names=json.loads(manifest.read_text())['required_sonames']
        if any(Path(name).name!=name for name in names):raise ValueError('invalid frozen library SONAME')
        preload=[library/name for name in names]
    else:
        preload = [library / 'libRDFXrdAdaptor.so']
        onnx = library / 'libonnxruntime.so.1'
        if onnx.is_file():preload.append(onnx)
    if any(not path.is_file() for path in preload):
        raise ValueError('incomplete frozen RDF library payload')
    if preload:
        result['LD_PRELOAD'] = ':'.join(map(str, preload)) + (':' + result['LD_PRELOAD'] if result.get('LD_PRELOAD') else '')
    result['LD_LIBRARY_PATH'] = str(library) + (':' + result['LD_LIBRARY_PATH'] if result.get('LD_LIBRARY_PATH') else '')
    return result
