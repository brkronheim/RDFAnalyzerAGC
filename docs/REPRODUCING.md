# Reproduce the analysis

## Build with the public Core SDK

Run from this repository. Use x86-64 EL9 with the environment from
[RDFAnalyzerCore 1.2.0](https://github.com/brkronheim/RDFAnalyzerCore/tree/v1.2.0)
and access to the public CERN CVMFS software distribution for this recipe.
Use scratch space with several GB free for the build, virtual environment,
SDK and frozen runtime. Set `TMPDIR` to choose the scratch filesystem.
The tested combination is GCC 11.5.0, ROOT 6.40.04, Python 3.12.11, Boost 1.88.0
and CPU ONNX Runtime 1.24.1. The Core-only build relies on public software and input files. The SDK also supports a separately installed ABI-matched ROOT
and compiler environment following the [Core SDK guide](https://github.com/brkronheim/RDFAnalyzerCore/blob/v1.2.0/docs/ANALYZER_SDK.md).

```bash
export AGC_WORK="$(mktemp -d)"
export AGC_CORE="$AGC_WORK/core"
export AGC_SDK="$AGC_WORK/sdk"
git clone --branch "${AGC_CORE_REF:-v1.2.0}" https://github.com/brkronheim/RDFAnalyzerCore.git "$AGC_CORE"
git -C "$AGC_CORE" rev-parse HEAD
git -C "$AGC_CORE" submodule update --init --recursive -- core/extern
export RDF_CVMFS_ROOT_RELEASE=6.40.04
source "$AGC_CORE/env.sh"

python3.12 -m venv "$AGC_WORK/venv"
export AGC_PY="$AGC_WORK/venv/bin/python"
"$AGC_PY" -m pip install -r requirements-modern-py312.lock
"$AGC_PY" -m pip check

cmake -S "$AGC_CORE" -B "$AGC_WORK/core-build" \
  -DCMAKE_BUILD_TYPE=Release -DPython_EXECUTABLE="$AGC_PY" \
  -DRDF_BUILD_ANALYZER_SDK=ON -DRDF_BUILD_EXTENSIONS=OFF \
  -DRDF_ENABLE_XRD_ADAPTOR=OFF -DUSE_CUDA=OFF \
  -DONNXRUNTIME_USE_CUDA=OFF -DBUILD_TESTS=OFF
cmake --build "$AGC_WORK/core-build" --target analyzerSDKArtifacts rdfanalyzer --parallel 2
cmake --install "$AGC_WORK/core-build" --prefix "$AGC_SDK" --component AnalyzerSDK
cmake --install "$AGC_WORK/core-build" --prefix "$AGC_SDK" --component Python

export PYTHONPATH="$AGC_SDK/python${PYTHONPATH:+:$PYTHONPATH}"
export LD_LIBRARY_PATH="$AGC_SDK/lib:$AGC_SDK/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export RDF_AGC_CORE_PYTHON_DIR="$AGC_SDK/python"
export RDF_AGC_REPO_ROOT="$AGC_CORE"

cmake -S . -B "$AGC_WORK/agc-build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$AGC_SDK"
cmake --build "$AGC_WORK/agc-build" --target rdf-agc-benchmark rdf-agc-integrated --parallel 2
"$AGC_PY" -c 'import ROOT, rdfanalyzer; print(ROOT.gROOT.GetVersion(), rdfanalyzer.__version__)'
```

Core can download the pinned CPU ONNX runtime during configuration. To use an
existing copy, add `-DONNXRUNTIME_ROOT_DIR=/path/to/onnxruntime-linux-x64-1.24.1`.
Keep the SDK library directory on the loader path because the benchmark
copies the Python binding into each benchmark's runtime directory. For a
checkout-linked build, place this repository at `analyses/AGC` under the
pinned Core checkout and configure with `-DRDF_ANALYSES=AGC`. The raw
FastForest kernel diagnostic requires the checkout-linked `fastforest` object
target. The standalone `rdf-agc-inference` executable uses the public BDT
manager.

The modern lock is shared by the Core Python/Numba and Coffea workers.
The [legacy/PocketCoffea lock](../requirements-pocket-py311.lock) and
[local scheduler lock](../requirements-dask-driver-py312.lock) describe
separate environments. Bamboo and ColumnFlow have their own pins and build
instructions in [bamboo/](../bamboo/README.md) and
[columnflow/](../columnflow/README.md).

## Deterministic smoke test

Choose an available CPU. The default single-thread worker configuration is
appropriate for this test.

```bash
export AGC_CPU="$("$AGC_PY" -c 'import os; print(min(os.sched_getaffinity(0)))')"
agc_compare() {
  "$AGC_PY" benchmarks/agc_compare.py run \
    --executable "$AGC_WORK/agc-build/rdf-agc-benchmark" \
    --core-source "$AGC_CORE" --module-dir "$AGC_SDK/python" \
    --rdf-python "$AGC_PY" --coffea-python "$AGC_PY" --cpu "$AGC_CPU" "$@"
}
agc_compare --synthetic-events 1200 --repeats 1 --output "$AGC_WORK/smoke"
"$AGC_PY" -m unittest discover -s tests
```

A passing smoke processes 1,200 entries, with 8 in 4j1b and 18 in 4j2b
for nominal and scale-up. All four workers check 20 weighted histogram slices,
including flows. The fixture occupies about 228 kB. Once built, allow under a
minute and about 1 GiB of RAM for the cold smoke test. Native compilation
and dependency installation are separate. Elapsed time varies with the host.

The checkout-linked build can also run the repository's C++ workload
regressions. Configure it with `-DBUILD_TESTS=ON`, build target
`testAgcWorkload`, and run `ctest --test-dir CORE_BUILD -R '^AgcWorkloadTest$'
--output-on-failure`. These tests exercise boundary cuts and trijet
reconstruction.

## Small public CMS checkpoint

```bash
export AGC_REFERENCE="$AGC_WORK/upstream"
git clone --branch v2.0.0 https://github.com/iris-hep/analysis-grand-challenge.git "$AGC_REFERENCE"
"$AGC_PY" benchmarks/stage_public.py --manifest datasets/cms-small.json \
  --directory "$AGC_WORK/cms-small" --output "$AGC_WORK/cms-small.json"
AGC_INPUT="$("$AGC_PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["files"][0]["url"])' "$AGC_WORK/cms-small.json")"

agc_compare --input-list "$AGC_WORK/cms-small.json" --repeats 3 --output "$AGC_WORK/public"
"$AGC_PY" benchmarks/upstream_ttbar.py --input "$AGC_INPUT" --reference "$AGC_REFERENCE" \
  --benchmark "$AGC_WORK/public/results.json" --output "$AGC_WORK/upstream-validation.json"
"$AGC_PY" benchmarks/release_report.py --benchmark "$AGC_WORK/public/results.json" \
  --output "$AGC_WORK/public-report"
```

The file is 92.7 MB. The comparison hashes the local bytes before timing.
The public manifest lists an alternate UNL XRootD URL if the primary CERN
endpoint is unavailable. Point the manifest at that URL and keep the pinned
hash. Allow a few minutes and about 1 GiB of RAM for this three-trial
checkpoint after download.

For a longer single-machine run, stage [the six-file manifest](../datasets/cms-six.json),
use `agc_compare --input-list LOCAL_MANIFEST --chunksize 1000000 --repeats 3`
with a fresh output directory, and keep the same CPU setting. Use
`--build-manifest BUILD_JSON` to record build type, compiler and flags from
your Core and AGC CMake caches, ROOT version, allocator/loader configuration,
and the filesystem used for your input files. The six
nominal files total 15.88 GB and 6,426,452 input events. Larger tiers and
remote access assumptions are described in [DATASETS.md](../DATASETS.md).

## Integrated reconstruction and ML

```bash
cmake --build "$AGC_WORK/agc-build" --target rdf-agc-integrated rdf-agc-inference --parallel 2
"$AGC_PY" benchmarks/prepare_ml.py --reference "$AGC_REFERENCE" --input "$AGC_INPUT" \
  --output "$AGC_WORK/models"

"$AGC_PY" integrated/compare.py --input-list "$AGC_WORK/cms-small.json" \
  --reference "$AGC_REFERENCE" --models "$AGC_WORK/models" \
  --executable "$AGC_WORK/agc-build/rdf-agc-integrated" \
  --python-module-directory "$AGC_SDK/python" --core-build-directory "$AGC_WORK/core-build" \
  --python "$AGC_PY" --cpu "$AGC_CPU" --repeats 1 \
  --systematics --reconstruction --audit-rows --output "$AGC_WORK/integrated"
```

The small file yields 47,004 upstream feature rows in 831 nominal 4j2b
events. Keep the row audit untimed when reporting throughput. Use
[streaming preparation](../ML_BENCHMARK.md) for larger inputs.

## Nine-sample run and fit

Use one file per sample from the public starter inventory. This is a
10,455,719-event, 22.88 GB input set. Running the command as shown uses
remote XRootD reads. For local processing, stage the same inventory with
`stage_public.py --dataset one-file-per-sample`, then use a copy of the
starter inventory with that group's `files` set to the staged local
manifest's `files`. Retain each process, variation and file entry count.
The CERN s-channel file is the complete copy for this checkpoint.

```bash
"$AGC_PY" benchmarks/full_compare.py --reference "$AGC_REFERENCE" --models "$AGC_WORK/models" \
  --executable "$AGC_WORK/agc-build/rdf-agc-integrated" \
  --python-module-directory "$AGC_SDK/python" --core-build-directory "$AGC_WORK/core-build" \
  --python "$AGC_PY" --cpu "$AGC_CPU" --repeats 1 --output "$AGC_WORK/nine"

"$AGC_PY" benchmarks/collect_full_outputs.py --suite "$AGC_WORK/nine/results.json" \
  --output "$AGC_WORK/nine-exports"
"$AGC_PY" -m pip install -r requirements-fit-py312.lock
for backend in core python coffea; do
  "$AGC_PY" benchmarks/fit_ttbar.py --histograms "$AGC_WORK/nine-exports/$backend.root" \
    --reference "$AGC_REFERENCE" --output "$AGC_WORK/fit-$backend"
done
"$AGC_PY" benchmarks/validate_fit.py --reference "$AGC_REFERENCE" \
  --core "$AGC_WORK/fit-core" --python "$AGC_WORK/fit-python" --coffea "$AGC_WORK/fit-coffea" \
  --output "$AGC_WORK/fit-validation.json"
```

Replay the known mass-boundary diagnosis with
`benchmarks/audit_trijet_edge.py --output NEW_REPORT.json`. The script streams
the official scaledown file and checks the 370 GeV edge in both arithmetic modes.

The strict external check exits nonzero on deterministic bin differences and
still writes its full report. The shipped nine-sample evidence includes one
adjacent-bin migration. Independent workspace reproduction from the saved
[v1.1.0 fit workspace](../evidence/cms-nine/workspace.json) or the fresh
[development candidate workspace](../evidence/development/nine-workspace.json) needs only
the fit stack. The candidate command adds `--strict --native-booking helper`
to `full_compare.py`.

### Run the full CMS inventory

The full run reads 787 public files directly through XRootD. It groups files
by sample and variation and keeps the full sample normalization denominator
for every shard. It builds the nominal and systematic templates, verifies
source coverage, and merges only complete shard outputs.

Clone the [pinned AGC reference](#small-public-cms-checkpoint) and
[export its BDT model folds](#integrated-reconstruction-and-ml). Use the
Core SDK and the `rdf-agc-integrated` target built above. The example uses
two CPUs on different physical cores. Keep the remote worker count low
enough to leave bandwidth for other users on a shared link.

```bash
AGC_CPUS=(2 4) # replace with two available CPUs
AGC_INVENTORY="$PWD/evidence/remote/cms-v2-inventory.json"
"$AGC_PY" benchmarks/remote_inventory.py preflight --inventory "$AGC_INVENTORY" \
  --output "$AGC_WORK/cms-metadata.jsonl"
"$AGC_PY" benchmarks/remote_campaign.py \
  --inventory "$AGC_INVENTORY" --metadata "$AGC_WORK/cms-metadata.jsonl" \
  --reference "$AGC_REFERENCE" --models "$AGC_WORK/models" \
  --executable "$AGC_WORK/agc-build/rdf-agc-integrated" --sdk "$AGC_SDK" \
  --core-build-directory "$AGC_WORK/core-build" \
  --core-revision "$(git -C "$AGC_CORE" rev-parse HEAD)" \
  --cpus "${AGC_CPUS[@]}" --backends core --files-per-shard 8 \
  --worker-timeout 1200 --attempts 3 \
  --native-setting rootInputBackend=root --native-setting treeCacheEnabled=1 \
  --native-setting treeCacheSizeMB=32 --native-setting treeCacheAsyncPrefetch=1 \
  --native-setting treeCacheAsyncOpenNext=1 --native-setting treeCacheStats=0 \
  --native-setting treeCachePrefetchNextFile=0 --native-setting agcHistogramBank=true \
  --native-setting bdtNodeLayout=packed --native-setting agcFoldScores=true \
  --output "$AGC_WORK/full"
"$AGC_PY" benchmarks/merge_remote_campaign.py --campaign "$AGC_WORK/full" \
  --inventory "$AGC_INVENTORY" --output "$AGC_WORK/merged"
"$AGC_PY" benchmarks/collect_full_outputs.py --suite "$AGC_WORK/merged/suite.json" \
  --output "$AGC_WORK/exports"
"$AGC_PY" -m pip install -r requirements-fit-py312.lock
"$AGC_PY" benchmarks/fit_ttbar.py --histograms "$AGC_WORK/exports/core.root" \
  --reference "$AGC_REFERENCE" --output "$AGC_WORK/fit"
```

To resume, rerun the campaign with the same arguments and output directory.
The runner reuses accepted shards. The [Core 1.2 benchmark](CORE_1_2_BENCHMARK.md)
describes the release run and its physics checks.

## ATLAS and partitioned execution

Download the twelve files using the [ATLAS manifest](../datasets/atlas-v2-files.json)
and `stage_public.py`. Build target `rdf-agc-atlas` and run
`atlas/compare.py --inputs DATA_DIRECTORY --reference "$AGC_REFERENCE" --output NEW_DIRECTORY`
with `--executable "$AGC_WORK/agc-build/rdf-agc-atlas" --module-dir "$AGC_SDK/python"
--python "$AGC_PY" --cpu "$AGC_CPU"`. The input is 302 MB.
[ATLAS direct-TTree analysis](../atlas/README.md).

For a partition/retry/reduction checkpoint, build an unpartitioned nominal
oracle using the frozen runtime from the completed integrated comparison.
Use two physical CPUs allowed by your affinity mask.

```bash
"$AGC_PY" -m pip install -r requirements-dask-driver-py312.lock
export AGC_DASK_CPUS=8,9  # Select two available physical CPUs.

"$AGC_PY" integrated/compare.py --reference "$AGC_REFERENCE" \
  --input-list "$AGC_WORK/cms-small.json" --models "$AGC_WORK/models" \
  --runtime-source "$AGC_WORK/integrated/runtime" --backends coffea \
  --python "$AGC_PY" --cpu "$AGC_CPU" --repeats 1 --output "$AGC_WORK/nominal"

"$AGC_PY" benchmarks/partition_compare.py run --executor dask \
  --input-list "$AGC_WORK/cms-small.json" --runtime "$AGC_WORK/nominal/runtime" \
  --validation-source "$AGC_WORK/nominal/results.json" --reference "$AGC_REFERENCE" \
  --python "$AGC_PY" --cpu "$AGC_DASK_CPUS" --worker-counts 2 \
  --range-mode source --chunksize 20000 --diagnostic-small-partitions \
  --fail-partition 0 --repeats 1 --output "$AGC_WORK/dask-checkpoint"
```

In the [released checkpoint](../evidence/cms-integrated/local-dask-validation.json),
each frontend retries one failed pre-commit task, commits both ranges exactly
once, and matches the unpartitioned reference. Coffea in this test uses
virtual arrays within each range. Use `--executor local` for the same
partition contract without the scheduler. Measure distributed startup,
dispatch and merge independently. For multiple hosts, stage the same byte
manifest, ROOT ABI, model assets and output destination on every worker
and provide a deployment-specific workflow. The Core Snakemake production
DAG provides the deployment pattern.
[Core production examples](https://github.com/brkronheim/RDFAnalyzerCore/tree/v1.1.0/examples/snakemake).

## Core development qualification candidate

The tested candidate is the local development revision
`35a9ed598f9579b1f34ecb8a835b2737ff366978`. The original v1.1.0
recipe remains available and reproduces the evidence shipped with that
release. Use a checkout of the exact candidate for this qualification.
Build the SDK, Python module, and AGC executables in separate prefixes
for the two versions. Pass `-DAGC_CORE_VERSION` set to the version reported by the installed historical SDK when configuring the
standalone AGC build for the candidate.

Keep the ROOT ABI, compiler and Python versions from the original recipe.
Set `RDF_AGC_REPO_ROOT`, `RDF_AGC_CORE_PYTHON_DIR`, `PYTHONPATH`, and
`LD_LIBRARY_PATH` to the candidate source and installed SDK. Use the
following options with the commands above.

| Workflow | Candidate options |
| --- | --- |
| Small CMS | `--backends bare core core-strict python python-strict coffea --audit-events` with one supplied file and one thread |
| CMS event parity | `benchmarks/validate_event_rows.py --benchmark RESULTS.json --input PUBLIC_FILE --output NEW_REPORT.json` |
| Six-file matrix | `--backends core-baseline core core-strict bare coffea python-strict --baseline-executable OLD_BINARY --baseline-core-source OLD_CORE --repeats 3 --chunksize 1000000` |
| Integrated CMS and nine-sample templates | `--strict --native-booking helper` |
| ATLAS | `--strict`. Add `--sample mc_361106.Zee.4lep --audit-events` for the signed-weight checkpoint |
| Dask source ranges | `--strict` on the nominal partition driver |
| Runtime booking A/B | `benchmarks/native_booking_ab.py --source INTEGRATED_RESULT_DIRECTORY --output NEW_OUTPUT --cpu CPU_ID` with a completed matched comparison run without audit flags |

Use `core` and `python` for the legacy histogram comparison. For the
legacy integrated graph, omit `--strict` and use `--native-booking manual`. For the
native fault diagnostics, build `rdf-agc-strict-probe` and pass a strict
native YAML from the small CMS comparison and one mode from `definition`,
`helper` and `raw`. The probe opens the small input and uses separate
processes for the scenarios. [Graph and authoring findings](STRICT_AUTHORING.md).

### Candidate performance diagnostics

For integrated timing, stage the first regular nominal ttbar input from
[the six-file manifest](../datasets/cms-six.json). Run the integrated command
with the one-file local manifest, `--chunksize 1000000 --repeats 2`,
`--backends core python-batch coffea --share-matrix --prune-records`, and
`--strict --native-booking helper`. Omit the row audit from these
timed runs. Run `--systematic-mode nominal`,
`weights`, `shapes` and `all` in separate output directories. For the
feature-call diagnostic, use the small file, add `--audit-calls` and keep
those runs out of the timing table.

For Python startup, `benchmarks/session_compare.py run` takes the validated
six-file input and `--reference` pointing at a completed matched comparison.
Use `--partitions 2 --repeats 2 --strict` and pass `--core-source`,
`--core-build-directory` and `--module-dir` for the candidate artifacts.
The runner alternates independent fresh jobs and a process that reuses a
bounded session across the same disjoint input groups.

The synthetic storage diagnostic uses the standalone
`rdf-agc-hist-stress` target. Run `benchmarks/histogram_stress.py` with
`--strict --entries 250000 --cases baseline weights0
--modes boost-sparse boost-dense coffea --repeats 2`, its executable and
the candidate `--core-build-directory`. Compare its CPU and wall clocks
with the documented native ROOT export overhead and keep the results
outside the ordinary AGC physics benchmark.
