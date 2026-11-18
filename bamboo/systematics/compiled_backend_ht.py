"""Actual FullyCompiledBackend with HT10 scalar/output instrumentation only."""
import importlib.util
import json
from pathlib import Path
import resource
import time

from bamboo.dataframebackend import FullyCompiledBackend,makeHistoName
from compiled_support import digest,export_definitions,runtime_libraries,scalar_definitions
from contract import LABELS,contract_sha256

NOMINAL_ADAPTER=Path(__file__).resolve().parent.parent/'compiled_backend.py'
_spec=importlib.util.spec_from_file_location('agc_bamboo_nominal_compiled_adapter',NOMINAL_ADAPTER)
_nominal=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_nominal)


class HT10CompiledBackend(_nominal.AgcCompiledBackend):
    skeleton_cpp=str(Path(__file__).with_name('compiled_ht10_main.cc'))

    def __init__(self,tree,build_dir):
        super().__init__(tree,build_dir)
        self.cmakeConfigOptions.append('-DCMAKE_EXPORT_COMPILE_COMMANDS=ON')

    @property
    def genCode(self):
        code=super().genCode
        code['agc_contract']=export_definitions(self.ht10_names)
        return code

    def _writeWithSubstitution(self,skeletonFile,placeholder):
        super()._writeWithSubstitution(skeletonFile,placeholder)
        if Path(skeletonFile).resolve()==Path(self.skeleton_cpp).resolve():
            # Upstream names its output after the template; CMake expects main.cc.
            (Path(self.tmpDir)/Path(skeletonFile).name).replace(Path(self.tmpDir)/'main.cc')

    def buildGraph(self,plots):
        if len(plots)!=1 or plots[0].name!='ht':raise ValueError('one actual HT plot required')
        if set(self.allSysts)!=set(LABELS[1:]):raise ValueError('automatic nuisance inventory differs')
        selected=self.selDFs['4j1b'].fdnd
        if 'pt_scale_up' not in selected.var:raise ValueError('actual shifted acceptance branch required')
        self.ht10_names={label:makeHistoName(plots[0],variation=label) for label in LABELS}
        # Force both generated cut nodes before appending their native Count actions.
        self.resultDefinitions+=scalar_definitions(selected.df,selected.var['pt_scale_up'].df)
        before=resource.getrusage(resource.RUSAGE_CHILDREN);started=time.perf_counter()
        # Bypass nominal adapter's single-slice bookkeeping; Bamboo still emits
        # every physics definition/filter/weight and all ten histogram actions.
        FullyCompiledBackend.buildGraph(self,plots)
        elapsed=time.perf_counter()-started;after=resource.getrusage(resource.RUSAGE_CHILDREN)
        build=Path(self.tmpDir);binary=build/'bambooExecutor';here=Path(__file__).resolve().parent
        sources=[here/name for name in ('analysis.py','contract.py','readiness.py','compiled_support.py',
                 'compiled_backend_ht.py','compiled_analysis.py','compiled_ht10_main.cc')]
        sources += [NOMINAL_ADAPTER,_nominal.TEMPLATES/'upstream_v1_1_0/CMakeLists.txt',
                    _nominal.TEMPLATES/'upstream_v1_1_0/FindFilesystem.cmake']
        record=dict(schema='bamboo-compiled-ht10-build-v1',complete=True,contract_sha256=contract_sha256(),
            backend='Bamboo1.1.0 FullyCompiledBackend',build_s=elapsed,
            build_cpu_s=after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime,
            build_peak_child_rss_kib=after.ru_maxrss,
            build_peak_child_rss_scope='RUSAGE_CHILDREN lifetime maximum single child; not aggregate tree RSS or isolated build delta',
            executable_sha256=digest(binary),
            source_sha256={str(path):digest(path) for path in sources},
            generated_sha256={name:digest(build/name) for name in ('main.cc','CMakeLists.txt','FindFilesystem.cmake','compile_commands.json','CMakeCache.txt')},
            runtime_libraries=runtime_libraries(binary),histogram_names=self.ht10_names,
            native_package_modified=False,event_processing_run=False,accepted_for_timing=False,
            scope='Bamboo-generated graph; scalar actions and output serializer only; compilation does not establish numerical correctness')
        (build/'ht10-build.json').write_text(json.dumps(record,indent=2)+'\n')
        return record
