"""Thin compiled Bamboo adapter: scalar actions and persistent build products.

The package's FullyCompiledBackend still generates and compiles the complete
physics graph. This module adds only output bookkeeping and uses the release's
missing source templates from a version-pinned local copy.
"""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import time
from bamboo.dataframebackend import FullyCompiledBackend

TEMPLATES = Path(__file__).resolve().parent / 'compiled'


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class AgcCompiledBackend(FullyCompiledBackend):
    skeleton_cmake = str(TEMPLATES / 'upstream_v1_1_0/CMakeLists.txt')
    skeleton_cpp = str(TEMPLATES / 'main.cc')

    def __init__(self, tree, build_dir):
        self.cleanupTmp = False
        self.tmpDir = None
        super().__init__(tree)
        shutil.rmtree(self.tmpDir)
        # Disable base cleanup before any operation that can reject an existing
        # destination; its destructor must never remove a user build directory.
        self.cleanupTmp = False
        self.tmpDir = str(Path(build_dir).resolve())
        Path(self.tmpDir).mkdir(parents=True, exist_ok=False)
        # Initialize release header formatting through its dependency hook;
        # otherwise this release keeps literal #include "hdr" placeholders.
        FullyCompiledBackend._addGenEntries("includes", [])
        # Upstream buildGraph explicitly accesses its base class template attrs.
        # Process-local override selects our archived/instrumented templates;
        # the external package on disk remains unmodified.
        FullyCompiledBackend.skeleton_cmake = self.skeleton_cmake
        FullyCompiledBackend.skeleton_cpp = self.skeleton_cpp
        shutil.copyfile(TEMPLATES / 'upstream_v1_1_0/FindFilesystem.cmake',
                        Path(self.tmpDir) / 'FindFilesystem.cmake')
        boost = Path(os.environ['ROOT_INCLUDE_PATH'].split(os.pathsep)[0]).parent
        self.cmakeConfigOptions += [f'-DBOOST_ROOT={boost}', '-DBoost_NO_BOOST_CMAKE=ON',
                                    f'-DCMAKE_MODULE_PATH={self.tmpDir}',
                                    '-DCMAKE_POLICY_VERSION_MINIMUM=3.5']
        # Parent implementation appends its package data path after our option;
        # source CMAKE_MODULE_PATH is also patched in the generated cmake below.
        self.cmakeBuildOptions = ['--parallel', '1']

    def _writeWithSubstitution(self, skeletonFile, placeholder):
        super()._writeWithSubstitution(skeletonFile, placeholder)
        if Path(skeletonFile).name == 'CMakeLists.txt':
            path = Path(self.tmpDir) / 'CMakeLists.txt'
            text = path.read_text().replace('project(BambooExecutor LANGUAGES CXX)',
                'project(BambooExecutor LANGUAGES CXX)\nlist(PREPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}")')
            path.write_text(text)

    def buildGraph(self, plots):
        # Force the accepted-selection expression into the generated graph, then
        # add lazy scalar actions before the backend emits/compiles its program.
        accepted = self.selDFs['4j1b'].fdnd.df
        self.resultDefinitions += [
            'results.inputCount = df0.Count();',
            f'results.selectedCount = {accepted}.Count();',
            'results.generatorSum = df0.Define("agc_genweight", [](float w) { return double(w); }, {"genWeight"}).Sum<double>("agc_genweight");',
            'results.generatorSignSum = df0.Define("agc_sign", [](float w) { return double((w>0)-(w<0)); }, {"genWeight"}).Sum<double>("agc_sign");',
            'results.scalars.emplace_back(results.inputCount); results.scalars.emplace_back(results.selectedCount); results.scalars.emplace_back(results.generatorSum); results.scalars.emplace_back(results.generatorSignSum);',
        ]
        cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
        start = time.perf_counter()
        super().buildGraph(plots)
        end = time.perf_counter()
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        executable = Path(self.tmpDir) / 'bambooExecutor'
        # ldd is identity collection, outside native processing or compile time.
        import subprocess
        linked = subprocess.check_output(['ldd', str(executable)], text=True)
        libraries = {}
        for line in linked.splitlines():
            if '=>' in line:
                target = line.split('=>', 1)[1].strip().split(' ', 1)[0]
                if Path(target).is_file():
                    libraries[str(Path(target).resolve())] = sha256(target)
        report = {'complete': True, 'backend': 'compiled', 'build_s': end-start,
                  'build_cpu_s': after.ru_utime+after.ru_stime-cpu.ru_utime-cpu.ru_stime,
                  'build_peak_rss_kib': after.ru_maxrss,
                  'build_peak_rss_scope': 'maximum child (compiler), not aggregate tree RSS',
                  'executable': str(executable), 'executable_sha256': sha256(executable),
                  'generated_sha256': {p.name: sha256(p) for p in
                      (Path(self.tmpDir)/'main.cc', Path(self.tmpDir)/'CMakeLists.txt')},
                  'adapter_sha256': {str(p.relative_to(TEMPLATES.parent)): sha256(p)
                      for p in (TEMPLATES.parent/'minimal_ht.py', Path(__file__).resolve(),
                                TEMPLATES/'main.cc', TEMPLATES/'upstream_v1_1_0/main.cc',
                                TEMPLATES/'upstream_v1_1_0/CMakeLists.txt')},
                  'linked_libraries_sha256': libraries, 'ldd': linked,
                  'native_package_modified': False,
                  'scope': 'Bamboo generated physics; scalar actions and timing/output instrumentation adapter'}
        (Path(self.tmpDir)/'agc-build.json').write_text(json.dumps(report, indent=2)+'\n')
        return report
