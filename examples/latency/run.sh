#!/bin/bash
# Usage: ./run.sh rtl|gates
# Needs Python with cocotb 2.0.1 and Icarus Verilog on PATH (13.0 for gates).
# PDK overrides the directory that contains the two pinned IHP Verilog models.
set -euo pipefail
MODE=${1:?rtl or gates}
case "$MODE" in
  rtl|gates) ;;
  *) echo "Usage: bash examples/latency/run.sh rtl|gates" >&2; exit 2 ;;
esac
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=${REPO:-$(cd "$HERE/../.." && pwd)}
PDK=${PDK:-$REPO/.cache/pdk/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog}
if [ "$MODE" = gates ] && { [ ! -f "$PDK/sg13cmos5l_udp.v" ] || [ ! -f "$PDK/sg13cmos5l_stdcell.v" ]; }; then
  echo "Missing IHP models in $PDK. See examples/latency/README.md." >&2
  exit 1
fi
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
for GROUP in busy load; do
  W="$WORK/$GROUP"; mkdir -p "$W/test"
  cp -r "$REPO/src" "$REPO/firmware" "$REPO/scripts" "$W/"
  cp "$REPO"/test/*.py "$REPO"/test/tb*.v "$REPO/test/Makefile" "$HERE/test_latency.py" "$W/test/"
  cp -r "$REPO/test/sram_model" "$W/test/"
  cd "$W/test"
  FLAGS=(PWD="$W/test" COCOTB_TEST_MODULES=test_latency COCOTB_TEST_FILTER= TOPLEVEL=tb TESTBENCH=tb_event.v)
  if [ "$MODE" = gates ]; then
    gunzip -c "$REPO/docs/evidence/3551ad5/tt_um_chloe2312_event_control.v.gz" > gate_level_netlist.v
    python3 - <<'P'
import hashlib
assert hashlib.sha256(open("gate_level_netlist.v", "rb").read()).hexdigest() == \
    "e46498dc55548b904e1baac63c2aa8af88617609660132b1d394bbcd81c180de", "Unexpected netlist"
P
    cp "$PDK"/sg13cmos5l_udp.v "$PDK"/sg13cmos5l_stdcell.v .
    FLAGS+=(GATES=yes "VERILOG_SOURCES=\$(SRAM_MODEL) $W/test/sg13cmos5l_udp.v $W/test/sg13cmos5l_stdcell.v $W/test/gate_level_netlist.v $W/test/tb_event.v")
  fi
  LATENCY_GROUP=$GROUP make "${FLAGS[@]}" > log 2>&1 || { tail -30 log; exit 1; }
  grep -E "case |TESTS=" log
  python3 -m cocotb_tools.check_results results.xml
  cmp latency-trace.json "$HERE/evidence/$MODE/$GROUP.json"
  cmp "$HERE/evidence/rtl/$GROUP.json" "$HERE/evidence/gates/$GROUP.json"
  echo "$GROUP: matches both archived traces"
done
