#!/usr/bin/env bash
# Compare the opt-in scheduler with the exact 8-batch design staged for place and route.
set -euo pipefail
cd "$(dirname "$0")/.."
ref="${1:-output/lookahead/batch/src/event_scheduler.v}"
test -f "$ref"
yosys -p "
  read_verilog $ref
  chparam -set ARBITRATION 6 -set CHAINS 1 -set BATCH_DEPTH 8 event_scheduler
  prep -top event_scheduler
  memory
  opt
  rename event_scheduler gold
  design -stash first
  read_verilog src/event_scheduler.v
  chparam -set ARBITRATION 6 -set CHAINS 1 -set BATCH_DEPTH 8 event_scheduler
  prep -top event_scheduler
  memory
  opt
  rename event_scheduler revised
  design -copy-from first gold
  equiv_make gold revised check
  hierarchy -top check
  opt_clean
  equiv_simple -seq 2
  equiv_induct -seq 2
  equiv_status -assert
"
