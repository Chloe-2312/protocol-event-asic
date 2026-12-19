# Reproducing the pin-level results

## Four-engine regression

The hardware is [`90c2abc`](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789).
Use a checkout that includes the [evidence directory](evidence/90c2abc/README.md)
added after routing. Run all commands from the repository root.

### Check the archived results

Verify the 20 tracked JSON traces and reproduce the PIO comparison with
Python 3.11. This step does not need an HDL simulator.

```sh
shasum -a 256 -c docs/evidence/90c2abc/traces.sha256
mkdir -p output/timing-comparison
python3 scripts/compare_timing_traces.py docs/evidence/3551ad5/timing-trace.json \
  --json output/timing-comparison/replay.json
cmp output/timing-comparison/replay.json docs/evidence/90c2abc/pio-replay.json
```

The timing input retained its original path because the four-engine RTL
and gate simulations both reproduced the same bytes. A successful `cmp`
prints nothing. The [workload comparison](timing-comparison.md) explains the models.

### Run the simulations

Install Icarus Verilog 13.0, GNU Make and Python 3.11. Use a virtual
environment in a path without spaces. Keep the same shell for these steps.

```sh
envdir=$(mktemp -d)
python3.11 -m venv "$envdir/venv"
. "$envdir/venv/bin/activate"
python3 -m pip install -r test/requirements.txt
python3 scripts/verify_release.py rtl --suite hx711
```

The last command runs one focused test on the current RTL. For the full
regression, start a fresh directory and decompress the [hosted netlist](evidence/90c2abc/tt_um_chloe2312_event_control.v.gz).
The following block verifies the netlist and retrieves only missing IHP
models from the same pinned PDK used in the test workflow.

```sh
mkdir -p output
run=$(mktemp -d output/four-check.XXXXXX)
python3 - "$run" <<'PY'
from pathlib import Path
from urllib.request import urlopen
import gzip, hashlib, json, sys
sys.path.insert(0, "scripts")
from verify_release import CELL_DIR, MODELS, PDK_REV
evidence = Path("docs/evidence/90c2abc")
name = "tt_um_chloe2312_event_control.v"
data = gzip.decompress((evidence / (name + ".gz")).read_bytes())
if hashlib.sha256(data).hexdigest() != json.loads((evidence / "sha256.json").read_text())[name]:
    raise SystemExit("Unexpected netlist hash")
(Path(sys.argv[1]) / name).write_bytes(data)
folder = Path(".cache/pdk") / CELL_DIR
folder.mkdir(parents=True, exist_ok=True)
for filename, expected in MODELS.items():
    path = folder / filename
    url = f"https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/{PDK_REV}/{CELL_DIR}/{filename}"
    model = path.read_bytes() if path.exists() else urlopen(url, timeout=60).read()
    if hashlib.sha256(model).hexdigest() != expected:
        raise SystemExit(f"Unexpected model hash for {filename}")
    if not path.exists():
        path.write_bytes(model)
PY
```

Run RTL first. The gate run compares test names and JSON traces with that
RTL run, suite by suite. Each invocation creates new suite directories.

```sh
python3 scripts/four_regression.py --output "$run" &&
python3 scripts/four_regression.py --output "$run" --pdk .cache/pdk \
  --netlist "$run/tt_um_chloe2312_event_control.v"
```

Both runs should finish with `Tests, traces: (42, 20)` and exit successfully.
The runner saves logs, XML and traces under `$run/rtl` and `$run/gates`.
The five smoke wrappers are included in 42. These functional tests use
behavioral SRAM and zero cell delay. See [static timing](multi-engine.md#routed-layout)
for the physical implementation. Use the [flow guide](../flow/README.md)
only if rebuilding the layout.

---

## Earlier single-engine gate model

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

### Choose a smaller suite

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

### Which hardware is being tested?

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

### Earlier local evidence

The [archived RTL results](evidence/3551ad5/rtl-17.xml) cover 17 tests.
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
