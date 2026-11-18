#!/usr/bin/env bash
set -euo pipefail
agc_scripts=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ $# -gt 0 && $1 != -* ]]; then
    agc_output=$1
    shift
    set -- --output "$agc_output" "$@"
fi
exec "${RDF_AGC_PYTHON:-python3}" -u "$agc_scripts/systematic_campaign.py" "$@"
