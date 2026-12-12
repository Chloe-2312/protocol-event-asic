#!/usr/bin/env bash
# Use paths without spaces for both the simulator checkout and cocotb installation.
set -euo pipefail
repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v iverilog >/dev/null
run_dir="$(mktemp -d /tmp/forg-wcrl-sim.XXXXXX)"
trap 'rm -rf "$run_dir"' EXIT
ln -s "$repo_dir" "$run_dir/repo"
if [[ -n "${FORG_TEST_PYTHON:-}" ]]; then
  python_bin="$FORG_TEST_PYTHON"
else
  command -v uv >/dev/null
  export UV_CACHE_DIR="${UV_CACHE_DIR:-$repo_dir/.cache/uv}"
  uv venv --python 3.11 "$run_dir/venv"
  uv pip install --python "$run_dir/venv/bin/python" -r "$repo_dir/test/requirements.txt"
  python_bin="$run_dir/venv/bin/python"
fi
export PATH="$(dirname "$python_bin"):$PATH"
export LIBPYTHON_LOC="$("$python_bin" -m find_libpython)"
cd "$run_dir/repo/test"
make -B "PWD=$run_dir/repo/test" "$@"
"$python_bin" - <<'PY'
import xml.etree.ElementTree as ET
root = ET.parse("results.xml").getroot()
cases = list(root.iter("testcase"))
if not cases or list(root.iter("failure")) or list(root.iter("error")):
    raise SystemExit("Simulation failed or reported no test cases")
if list(root.iter("skipped")):
    raise SystemExit("Bootstrap verification requires all tests to execute")
print(f"Verified results.xml: {len(cases)} passed, no failures or skipped cases")
PY
