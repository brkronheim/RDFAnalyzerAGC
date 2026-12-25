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
pinned Core checkout and configure with `-DRDF_ANALYSES=AGC`.

The modern lock is shared by the Core Python/Numba and Coffea workers.
The optional PocketCoffea comparison uses a separate Python 3.11 environment
with [its own lock](../requirements-pocket-py311.lock). Pass its interpreter
as `--pocket-python` when selecting that backend for nominal-only comparisons.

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
`benchmarks/prepare_ml_stream.py --input-list LOCAL_MANIFEST` for larger inputs.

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

The strict fit check writes a report before returning nonzero on
deterministic bin differences.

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

## ATLAS

Download the twelve files using the [ATLAS manifest](../datasets/atlas-v2-files.json)
and `stage_public.py`. Build target `rdf-agc-atlas` and run
`atlas/compare.py --inputs DATA_DIRECTORY --reference "$AGC_REFERENCE" --output NEW_DIRECTORY`
with `--executable "$AGC_WORK/agc-build/rdf-agc-atlas" --module-dir "$AGC_SDK/python"
--python "$AGC_PY" --cpu "$AGC_CPU"`. The input is 302 MB.
[ATLAS direct-TTree analysis](../atlas/README.md).
