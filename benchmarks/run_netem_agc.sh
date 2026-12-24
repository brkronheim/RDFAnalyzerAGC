#!/usr/bin/env bash
# Run one AGC latency diagnostic inside a private network namespace.
set -euo pipefail
if [[ $# -lt 3 || ! "$2" =~ ^[0-9]+$ ]]; then
  echo 'usage: run_netem_agc.sh FIXTURE_DIRECTORY ONE_WAY_DELAY_MS command [args...]' >&2
  exit 2
fi
fixture="$(realpath "$1")"
delay="$2"
shift 2
test -d "$fixture/data/events"
export AGC_FIXTURE_START_DELAY_S="${AGC_FIXTURE_START_DELAY_S:-0}"
if [[ ! "$AGC_FIXTURE_START_DELAY_S" =~ ^[0-9]+$ ]]; then
  echo 'AGC_FIXTURE_START_DELAY_S must be a non-negative integer' >&2
  exit 2
fi
caller_uid="$(id -u)"
caller_gid="$(id -g)"
export RDF_XRD_LOCATE_TIMEOUT_SECONDS=0
unshare -Urn bash -s "$fixture" "$delay" "$caller_uid" "$caller_gid" "$@" <<'NAMESPACE'
set -euo pipefail
fixture="$1"; delay="$2"; caller_uid="$3"; caller_gid="$4"
shift 4
ip link set lo up
if ((delay>0)); then
  tc qdisc add dev lo root netem delay "${delay}ms"
fi
tc qdisc show dev lo > "$fixture/netem-${delay}.txt"
ping -n -q -i .2 -c 5 127.0.0.1 > "$fixture/rtt-${delay}.txt"
(
  if ((AGC_FIXTURE_START_DELAY_S>0)); then sleep "$AGC_FIXTURE_START_DELAY_S"; fi
  exec unshare -U --map-user="$caller_uid" --map-group="$caller_gid" \
    env -u LD_LIBRARY_PATH /usr/bin/xrootd -c "$fixture/xrootd.cfg" -l "$fixture/server-${delay}.log"
) &
srv=$!
trap 'kill "$srv" 2>/dev/null || true; wait "$srv" 2>/dev/null || true' EXIT
if ((AGC_FIXTURE_START_DELAY_S>0)); then
  "$@" </dev/null
  exit
fi
for step in {1..8}; do
  if timeout 3 xrdfs root://127.0.0.1:19109 ls /events > "$fixture/available-${delay}.txt" 2>/dev/null; then
    "$@" </dev/null
    exit
  fi
  sleep .2
done
echo 'isolated XRootD fixture did not start' >&2
exit 1
NAMESPACE
