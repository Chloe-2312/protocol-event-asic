# Reproducing the pin-level results

Use a checkout containing [the release runner](../scripts/verify_release.py)
and the [new protocol programs](../examples/protocols/). The original hardware commit
`3551ad5` predates these extensions. The tests below use its existing routed design,
so they do not need synthesis, routing, Docker, a GitHub login or an FPGA.

## Quick start

Run from the repository root with Python 3.11, [uv](https://docs.astral.sh/uv/),
GNU Make, Bash and Icarus Verilog **13.0** (`iverilog` and `vvp`) on PATH.
The local run used cocotb 2.0.1. The launcher installs
[test dependencies](../test/requirements.txt) in a temporary environment.

Use the [pinned Icarus build in CI](../.github/workflows/test.yaml) for gate
simulation. The Ubuntu Icarus 12.0 build [reported unresolved outputs on
the first reset cycle](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49867031703/job/153666885281).
The test still requires defined output values from the first cycle.

```sh
python3 scripts/verify_release.py rtl
python3 scripts/verify_release.py gates --fetch-models
(
  set -e
  for name in batch branch overlap timing hx711 uart spi i2c; do
    cmp "output/release-checks/rtl-full/$name-trace.json" "output/release-checks/gates-full/$name-trace.json"
  done
)
```

Each run must report **17 passed, zero failures and zero skips**. The final
loop prints nothing when all eight trace pairs are byte-identical.
Each run writes `results.xml` and JSON traces under `output/release-checks/`
in a directory named for the mode and suite. A failed run returns a nonzero
exit code. Check the exit code before using any previously saved output.

To use an existing Python environment instead of uv, install the dependencies
in it and set `export FORG_TEST_PYTHON="$(command -v python3)"` first.

## Choose a smaller suite

| Question | Command from the repository root | Expected |
| --- | --- | --- |
| Can I check UART, SPI and I²C on RTL? | `python3 scripts/verify_release.py rtl --suite protocols` | 3 passes, 45 cases |
| Can I check the same cases on the existing gates? | `python3 scripts/verify_release.py gates --suite protocols --fetch-models` | 3 passes, 45 cases |
| Can I reproduce the original routed regression? | `python3 scripts/verify_release.py gates --suite original --fetch-models` | 13 passes |
| Does a new program work on RTL? | `python3 scripts/verify_release.py rtl --suite hx711` | 1 pass, seven transactions |
| Does that program work on the routed design? | `python3 scripts/verify_release.py gates --suite hx711 --fetch-models` | 1 pass, seven transactions |

The original [Tiny Tapeout gate job](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153/job/153240316507)
runs a five-test subset. A plain `GATES=yes` selects that subset in the
[Makefile](../test/Makefile). The runner explicitly sets the test modules and
clears the smoke filter, so these counts are separate. The additional
[CI job](../.github/workflows/test.yaml) runs separate HX711 and UART/SPI/I²C jobs. Each checks RTL, the gate model and the archived results.

## Which hardware is being tested?

The [compressed netlist](evidence/3551ad5/tt_um_chloe2312_event_control.v.gz)
contains the Verilog file from the original [Tiny Tapeout GDS build](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153).
See its [commit record](evidence/3551ad5/commit_id.json) and
[PDK record](evidence/3551ad5/pdk.json). The runner verifies the decompressed
SHA-256 before compiling. An independently downloaded copy can be supplied
with `--netlist /path/to/tt_um_chloe2312_event_control.v`.

```text
e46498dc55548b904e1baac63c2aa8af88617609660132b1d394bbcd81c180de
```

The first `--fetch-models` run downloads two missing Verilog models from
[IHP-Open-PDK at e73adb4](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog).
It verifies both SHA-256 values and caches the files under `.cache/pdk`.
To work offline, preinstall the Python dependencies, omit `--fetch-models`
and use the cache or pass `--pdk /path/to/root`. That directory must contain
`ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/` with
`sg13cmos5l_udp.v` and `sg13cmos5l_stdcell.v` at the pinned revision.

The simulation uses the repository's [behavioural SRAM](../test/sram_model/).
It checks digital pin behaviour without SDF. For timing margins use the
[post-route metrics](evidence/3551ad5/metrics.csv) and
[verification record](verification-status.md). A future RTL revision must
be matched to its own routed netlist before claiming hardware equivalence.

The four-engine design has a [separate netlist](evidence/multi-engine/tt_um_chloe2312_event_control.v.gz)
from a local build. Its SHA-256 is in [build.json](evidence/multi-engine/build.json).
The release runner does not accept it. The results came from
`output/audit/regress.py`, with `GATE_NETLIST` set to the decompressed file.

## Evidence from the local runs

The [current RTL results](evidence/3551ad5/rtl-17.xml) cover 17 tests.
The [first 14 gate tests](evidence/3551ad5/gates-full.xml) and the
[three additional gate tests](evidence/3551ad5/gates-protocols.xml) ran
separately on the same netlist. The full command above runs all 17 together.
Separate gate runs also cover the [13 original tests](evidence/3551ad5/gates-original.xml)
and the [new HX711 test](evidence/3551ad5/gates-hx711.xml). The XML file
attributes use repository-relative test paths in place of temporary paths.
The [batch](../test/batch-trace.json), [branch](../test/branch-trace.json),
[overlap](../test/overlap-trace.json), [timing](evidence/3551ad5/timing-trace.json),
[HX711](evidence/3551ad5/hx711-trace.json), [UART](evidence/3551ad5/uart-trace.json),
[SPI](evidence/3551ad5/spi-trace.json) and [I²C](evidence/3551ad5/i2c-trace.json) traces matched byte for byte
across the two models. Per-run seeds and wall times can differ.
