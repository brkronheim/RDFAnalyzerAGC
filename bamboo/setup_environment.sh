#!/usr/bin/env bash
# Invoke inside the existing ROOT environment; never changes an existing venv.
set -euo pipefail
bamboo_sources=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ $# -ne 1 || $1 == --help ]]; then
    echo "Usage: $0 NEW_VENV_DIRECTORY" >&2
    [[ ${1:-} == --help ]] && exit 0
    exit 2
fi
bamboo_target=$1
bamboo_base_python=${RDF_BAMBOO_BASE_PYTHON:-python3}
if [[ -e "$bamboo_target" ]]; then
    echo "Refusing to modify existing environment: $bamboo_target" >&2
    exit 1
fi
"$bamboo_base_python" -c 'import ROOT; print("Using ROOT", ROOT.gROOT.GetVersion())'
"$bamboo_base_python" -m venv "$bamboo_target"
"$bamboo_target/bin/python" -m pip install -r "$bamboo_sources/build-requirements.txt"
export CMAKE_BUILD_PARALLEL_LEVEL=2
"$bamboo_target/bin/python" -m pip install --no-build-isolation -r "$bamboo_sources/requirements-lock.txt"
echo "Bamboo installed into $bamboo_target; see README for required ROOT/Boost setup."
