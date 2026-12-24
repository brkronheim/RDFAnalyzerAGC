#!/usr/bin/env bash
# Run authentic pinned reconstruction lanes on a nominated input manifest.
set -euo pipefail
if [[ $# -lt 8 ]]; then
  echo 'usage: run_published_performance.sh MODE INVENTORY METADATA OUTPUT REFERENCE THREADS FILES_PER_SHARD CPU ...' >&2
  exit 2
fi
mode="$1"; inventory="$2"; metadata="$3"; output="$4"; reference="$5"; threads="$6"; shard="$7"; shift 7
case "$mode" in
  root)
    if [[ "$threads" != 1 ]]; then
      echo 'The published ROOT campaign wrapper allocates one CPU per worker.' >&2
      exit 2
    fi
    tool=benchmarks/published_root_campaign.py
    opts=(--checkout "$reference")
    ;;
  virtual|dask)
    tool=benchmarks/published_coffea_campaign.py
    opts=(--mode "$mode" --reference "$reference" --threads-per-worker "$threads")
    if [[ "$mode" == dask ]]; then
      opts+=(--calver "${AGC_CALVER_SOURCE:?set AGC_CALVER_SOURCE for Dask}" --chunksize "${AGC_DASK_CHUNKSIZE:-500000}")
    fi
    ;;
  *) echo 'expected root, virtual, or dask' >&2; exit 2;;
esac
/usr/bin/time -v -o "$output.time" "${AGC_PY:-python3}" "$tool" \
  --inventory "$inventory" --metadata "$metadata" --files-per-shard "$shard" \
  --output "$output" --cpus "$@" "${opts[@]}"
