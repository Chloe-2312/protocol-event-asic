#!/usr/bin/env bash
# Run from the repository root. This does not include SRAM or interconnect area.
set -euo pipefail
: "${PDK_ROOT:?set PDK_ROOT to the directory containing ihp-sg13cmos5l}"
lib="$PDK_ROOT/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib"
out=${MAP_OUT:-output/deep-experiments/maps}
mkdir -p "$out"
top=tt_um_chloe2312_event_control
for variant in "${@:-all}"; do
    if [[ $variant == all ]]; then
        bash "$0" 00 10 20 30 01 31 40 41
        exit
    fi
    [[ $variant =~ ^[0-9][01][01]?[048]?$ ]]
    chain=${variant:2:1}
    depth=${variant:3:1}
    yosys -ql "$out/$variant.log" -p "
      read_liberty -lib $lib;
      read_verilog src/project_event.v src/event_control_system.v src/event_protocol_engine.v src/event_sram_bb.v src/event_scheduler.v src/forg_host_spi.v;
      hierarchy -top $top -chparam BATCH_DEPTH ${depth:-0} -chparam CHAINS ${chain:-0} -chparam ARBITRATION ${variant:0:1} -chparam PACKED_TASK_UPLOAD ${variant:1:1};
      synth -flatten -top $top -noabc;
      dfflibmap -liberty $lib; abc -liberty $lib;
      clean; check -assert; scc -expect 0; stat -liberty $lib;
      write_verilog -noattr $out/$variant.v" > "$out/$variant.stdout" 2>&1
    echo "$variant $(grep 'Chip area for' "$out/$variant.log")"
done
