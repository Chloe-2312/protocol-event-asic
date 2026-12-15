#!/usr/bin/env bash
# Use scripts/test-local.sh to ensure each parameter set is compiled from scratch.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${EXPERIMENT_OUT:-$PWD/output/deep-experiments}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
for policy in 0 1 2 3 4; do
    modules=test_scheduler_policy
    if [[ $policy == 0 || $policy == 3 || $policy == 4 ]]; then
        modules+=,test_slot_order,test_service_capacity
    fi
    if [[ $policy == 4 ]]; then modules+=,test_rank_invariants; fi
    POLICY_TRACE="$out/asic-policy-$policy.json" SLOT_TRACE="$out/sorted-$policy.json" \
        SERVICE_TRACE="$out/service-$policy.json" bash scripts/test-local.sh TARGET=policy \
        ARBITRATION="$policy" COCOTB_TEST_MODULES="$modules"
done
cmp "$out/asic-policy-1.json" "$out/asic-policy-2.json"
cmp "$out/asic-policy-3.json" "$out/asic-policy-4.json"
cmp "$out/service-3.json" "$out/service-4.json"
INTAKE_TRACE="$out/asic-intake.json" CLOCK_TRACE="$out/phases-final.json" \
    WINDOW_TRACE="$out/window-pairs.json" LAG_TRACE="$out/host-lag.json" \
    TIMING_TRACE="$out/final-3.json" bash scripts/test-local.sh ARBITRATION=3 \
    PACKED_TASK_UPLOAD=1 FST=-none \
    COCOTB_TEST_MODULES=test_event,test_timing_benchmark,test_task_intake,test_event_clock,test_window_pairs,test_host_lag
bash scripts/test-local.sh ARBITRATION=4 PACKED_TASK_UPLOAD=1 COCOTB_TEST_MODULES=test_ranked_spi
python3 scripts/compare_queue_models.py "$out"
python3 scripts/compare_timing_traces.py "$out/final-3.json" --json "$out/timing-comparison.json"
