#!/usr/bin/env python3
"""Run the pin tests in a clean directory, optionally on the 3551ad5 gate artifact."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PDK_REV = "e73adb4045731ddec21634146d536380057f6a26"
CELL_DIR = "ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog"
MODELS = {
    "sg13cmos5l_udp.v": "5491a3edf7468792b5222e7abe057e0583a407c01b2086d4fd44a55b6cf88055",
    "sg13cmos5l_stdcell.v": "485945f1b167daa68354548f46c95bdbff7d931516fc5b4edd47f2e2cd555735",
}
NETLIST_SHA = "e46498dc55548b904e1baac63c2aa8af88617609660132b1d394bbcd81c180de"
EVIDENCE = ROOT / "docs/evidence/3551ad5"
ORIGINAL = ["test_event", "test_timing_benchmark", "test_chain_pins", "test_batch_pins", "test_overlap"]
TARGETS = ("spi_target", "i2c_target", "spi_fast", "i2c_serve")
DEMOS = ("line", "bench", "scale", *TARGETS)
TWO_CHIPS = ("bench", *TARGETS)
DEMO_DIR = ROOT / "examples/two_roles"


def checked(data, expected, name):
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f"SHA-256 mismatch for {name}. Use the documented 3551ad5 inputs.")
    return data


def gate_inputs(args, work):
    netlist = args.netlist.read_bytes()
    if args.netlist.suffix == ".gz":
        netlist = gzip.decompress(netlist)
    (work / "gate_level_netlist.v").write_bytes(checked(netlist, NETLIST_SHA, args.netlist))
    for name, digest in MODELS.items():
        source = args.pdk / CELL_DIR / name
        if not source.exists() and args.fetch_models:
            url = f"https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/{PDK_REV}/{CELL_DIR}/{name}"
            with urllib.request.urlopen(url, timeout=60) as response:
                data = checked(response.read(), digest, name)
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(data)
        if not source.is_file():
            raise SystemExit(f"Missing {source}. Supply --pdk or use --fetch-models.")
        (work / name).write_bytes(checked(source.read_bytes(), digest, source))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["rtl", "gates"])
    ap.add_argument("--suite", choices=["original", "hx711", "protocols", "full", "two-roles", *DEMOS],
                    default="full", help="full runs the release regression. two-roles runs all seven paper demos.")
    ap.add_argument("--netlist", type=Path, default=EVIDENCE / "tt_um_chloe2312_event_control.v.gz")
    ap.add_argument("--pdk", type=Path, default=ROOT / ".cache/pdk")
    ap.add_argument("--fetch-models", action="store_true", help="Fetch missing pinned IHP models")
    args = ap.parse_args()
    suites = DEMOS if args.suite == "two-roles" else (args.suite,)
    for suite in suites:
        run_suite(args, suite)


def run_suite(args, suite):
    modules = ORIGINAL.copy() if suite in ("original", "full") else []
    count = 13 if modules else 0
    if suite in ("hx711", "full"):
        modules.append("test_hx711")
        count += 1
    if suite in ("protocols", "full"):
        modules.append("test_protocols")
        count += 3
    if suite in DEMOS:
        modules = [f"test_{suite}"]
        count = 1
    output = ROOT / "output" / "release-checks" / f"{args.mode}-{suite}"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pin-check-") as tmp:
        repo = Path(tmp)
        work = repo / "test"
        work.mkdir()
        for name in ("src", "firmware"):
            (repo / name).symlink_to(ROOT / name, target_is_directory=True)
        shutil.copytree(ROOT / "scripts", repo / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        for pattern in ("*.py", "tb*.v", "requirements.txt", "Makefile"):
            for f in (ROOT / "test").glob(pattern):
                shutil.copy2(f, work)
        shutil.copytree(ROOT / "test/sram_model", work / "sram_model")
        if "test_hx711" in modules:
            for name in ("test_hx711.py", "hx711.asm"):
                shutil.copy2(ROOT / "examples/hx711" / name, work)
        if "test_protocols" in modules:
            for name in ("test_protocols.py", "programs.py"):
                shutil.copy2(ROOT / "examples/protocols" / name, work)
        if suite in DEMOS:
            for name in ("role_programs.py", f"test_{suite}.py", "tb_pair.v"):
                shutil.copy2(DEMO_DIR / name, work)
            if suite in TARGETS:
                for name in ("bus_targets.py", "target_bench.py", "i2c_bus.py"):
                    shutil.copy2(DEMO_DIR / name, work)
                shutil.copy2(ROOT / "examples/protocols/programs.py", work)
        flags = ["COCOTB_TEST_MODULES=" + ",".join(modules), "COCOTB_TEST_FILTER=", "TEST_DEPTH=4"]
        top_file = "tb_event.v"
        if suite in TWO_CHIPS:
            top_file = "tb_pair.v"
            flags += ["TOPLEVEL=tb_pair", "TESTBENCH=" + top_file]
            if args.mode == "rtl":
                flags.append("COMPILE_ARGS=-DSIM -DFUNCTIONAL -I$(SRC_DIR)")
        if args.mode == "gates":
            gate_inputs(args, work)
            # The project netlist has no pad ring. Only the UDP and standard cells
            # are required in addition to the repository's behavioural SRAM.
            flags += ["GATES=yes", "VERILOG_SOURCES=$(SRAM_MODEL) " +
                      " ".join("$(PWD)/" + f for f in [*MODELS, "gate_level_netlist.v", top_file])]
        env = os.environ.copy()
        env.setdefault("UV_CACHE_DIR", str(ROOT / ".cache/uv"))
        subprocess.run(["bash", "scripts/test-local.sh", *flags], cwd=repo, check=True, env=env)
        cases = ET.parse(work / "results.xml").findall(".//testcase")
        if len(cases) != count:
            raise SystemExit(f"Expected {count} tests, got {len(cases)}")
        expected = set()
        if suite in DEMOS:
            trace = f"{suite}-trace.json"
            if (work / trace).read_bytes() != (DEMO_DIR / "evidence" / trace).read_bytes():
                raise SystemExit(f"{args.mode} {suite} trace differs from the archived result")
            expected.add(suite)
        if "test_event" in modules:
            expected.update(("timing", "branch", "batch", "overlap"))
        if "test_hx711" in modules:
            expected.add("hx711")
        if "test_protocols" in modules:
            expected.update(("uart", "spi", "i2c"))
        for f in [work / "results.xml", *(work / f"{name}-trace.json" for name in sorted(expected))]:
            shutil.copy2(f, output)
        print(f"{args.mode} {suite} passed {count}/{count}. Evidence in {output}")


if __name__ == "__main__":
    main()
