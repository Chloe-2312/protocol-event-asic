#!/usr/bin/env bash
# Icarus + cocotb. PIO_PYTHON needs rp2040-pio-emulator==0.88.0.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${EXPERIMENT_OUT:-$PWD/output/lookahead}"
mkdir -p "$out/validation"
out="$(cd "$out" && pwd)"
run_test() {
    local name="$1"
    shift
    if ! bash scripts/test-local.sh FST=-none "$@" > "$name.log" 2>&1; then
        tail -35 "$name.log"
        exit 1
    fi
    cp test/results.xml "$name.xml"
    tail -1 "$name.log"
}
for variant in 0 1; do
    sub="$out"
    if [[ "$variant" == 1 ]]; then sub="$out/validation"; fi
    for policy in 3 5 6 7 8 9; do
        ADVANCE_VALIDATION="$variant" ADVANCE_TRACE="$sub/policy-$policy.json" \
          run_test "$sub/policy-$policy" TARGET=policy ARBITRATION="$policy" CHAINS=1 COCOTB_TEST_MODULES=test_advance
    done
    if [[ "$variant" == 1 ]]; then
        python3 scripts/compare_advance.py "$sub" --validation
    else
        python3 scripts/compare_advance.py "$sub"
    fi
done
for seed in 31415926 27182818; do
    python3 scripts/advance_holdout.py "$out" "$seed"
done
for depth in 4 8; do
    modules=test_batch_pins
    if [[ "$depth" == 8 ]]; then
        modules+=,test_chain_pins,test_event,test_timing_benchmark,test_task_intake
    fi
    TEST_DEPTH="$depth" BATCH_TRACE="$out/batch$depth.json" BRANCH_TRACE="$out/branches.json" \
      TIMING_TRACE="$out/timing.json" INTAKE_TRACE="$out/intake.json" \
      run_test "$out/batch$depth" ARBITRATION=6 BATCH_DEPTH="$depth" CHAINS=1 PACKED_TASK_UPLOAD=1 COCOTB_TEST_MODULES="$modules"
done
"${PIO_PYTHON:-python3}" scripts/pio_branch_replay.py "$out"
"${PIO_PYTHON:-python3}" scripts/pio_batch_replay.py "$out"
OVERLAP_TRACE="$out/overlap.json" run_test "$out/overlap" ARBITRATION=6 BATCH_DEPTH=8 \
    CHAINS=1 PACKED_TASK_UPLOAD=1 COCOTB_TEST_MODULES=test_overlap
"${PIO_PYTHON:-python3}" scripts/pio_overlap_replay.py "$out"
