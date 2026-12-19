#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
case ${1:-} in
  latency) module=test_multi_latency ;;
  shift) module=test_shift ;;
  *) module=test_multi ;;
esac
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
mkdir "$work/repo"
cp -r "$repo"/{src,firmware,scripts,test,examples} "$work/repo/"
cd "$work/repo/test"
export PYTHONPATH="$work/repo/examples/multi_engine:$work/repo/test"
make -B "PWD=$PWD" FST= COCOTB_TEST_MODULES=$module COCOTB_TEST_FILTER= PLUSARGS=+nodump > log 2>&1 || { tail -25 log; exit 1; }
grep -E "case |PASS|FAIL" log || { tail -20 log; exit 1; }
grep -q " FAIL=0 " log
python3 -m cocotb_tools.check_results results.xml
mkdir -p "$repo/examples/multi_engine/evidence"
for f in multi-trace.json multi-latency-trace.json shift-trace.json; do
  [[ -f $f ]] && cp "$f" "$repo/examples/multi_engine/evidence/"
done
exit 0
