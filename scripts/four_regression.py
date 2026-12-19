"""Pin-level regression on current RTL or on the netlist of a specific build.

Run RTL first, then pass --netlist and --pdk (root of ihp-sg13cmos5l).
Each simulation works in its own directory and saves the XML and pin traces.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PAIRED = {'bench', 'spi_fast', 'spi_target', 'i2c_target', 'i2c_serve'}
SUITES = ['smoke', 'full', 'busy', 'load', 'multi', 'shift', 'multi_latency',
          'line', 'scale', *sorted(PAIRED)]
MODULES = {
    'smoke': 'test_gate_smoke',
    'full': 'test_event,test_timing_benchmark,test_chain_pins,test_batch_pins,'
            'test_overlap,test_hx711,test_protocols',
    'load': 'test_latency', 'busy': 'test_latency',
}


def simulate(tag, args):
    model = 'gates' if args.netlist else 'rtl'
    dest = args.output/model/tag
    dest.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='four-engine-') as tmp:
        root = Path(tmp)
        work = root/'test'
        for folder in ['src', 'test', 'examples', 'scripts', 'firmware']:
            shutil.copytree(ROOT/folder, root/folder, ignore=shutil.ignore_patterns(
                '*.fst', '*.vcd', '__pycache__', 'sim_build', '*.xml', '*-trace.json'))
        env = os.environ.copy()
        paths = ['examples/multi_engine', 'test', 'scripts', 'examples/latency',
                 'examples/two_roles', 'examples/protocols', 'examples/hx711']
        env.update(PYTHONPATH=os.pathsep.join(str(root/d) for d in paths), LATENCY_GROUP=tag)
        flags = ['make', '-B', f'PWD={work}', 'TEST_DEPTH=4', 'FST=', 'COCOTB_TEST_FILTER=',
                 'COCOTB_PLUSARGS=+nodump', 'COCOTB_TEST_MODULES='+MODULES.get(tag, 'test_'+tag)]
        tb = 'tb_event.v'
        if tag == 'full':
            for name in ['hx711/hx711.asm', 'hx711/test_hx711.py', 'protocols/test_protocols.py']:
                shutil.copy2(root/'examples'/name, work)
        if tag in PAIRED:
            tb = 'tb_pair.v'
            shutil.copy2(root/'examples/two_roles'/tb, work)
            flags.extend(['TOPLEVEL=tb_pair', 'TESTBENCH='+tb])
            if not args.netlist:
                flags.append('COMPILE_ARGS=-DSIM -DFUNCTIONAL -I$(SRC_DIR)')
        if args.netlist:
            shutil.copy2(args.netlist, work/'gate.v')
            models = ['sg13cmos5l_udp.v', 'sg13cmos5l_stdcell.v']
            for file in models:
                shutil.copy2(args.pdk/'ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog'/file, work)
            sources = ' '.join(str(work/f) for f in models+['gate.v', tb])
            flags.extend(['GATES=yes', 'VERILOG_SOURCES=$(SRAM_MODEL) '+sources])
        with (dest/'log').open('w') as log:
            subprocess.run(flags, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
        shutil.copy2(work/'results.xml', dest)
        tree = ET.parse(dest/'results.xml')
        cases = tree.findall('.//testcase')
        if not cases or any(tree.findall('.//'+k) for k in ['failure','error','skipped']):
            raise RuntimeError(f'{tag} failed. Check {dest}/log')
        traces = {}
        for f in work.glob('*-trace.json'):
            shutil.copy2(f, dest)
            traces[f.name] = f.read_bytes()
        if args.netlist:
            reference = args.output/'rtl'/tag
            expected = {f.name:f.read_bytes() for f in reference.glob('*-trace.json')}
            old = ET.parse(reference/'results.xml').findall('.//testcase')
            if traces != expected or [c.get('name') for c in cases] != [c.get('name') for c in old]:
                raise RuntimeError(f'{tag} differs from RTL')
        print(f'{tag} passed {len(cases)} tests, {len(traces)} traces', flush=True)
        return len(cases), len(traces)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--netlist', type=Path)
    parser.add_argument('--pdk', type=Path, default=ROOT/'.cache/pdk')
    parser.add_argument('--output', type=Path, default=ROOT/'output/four-regression')
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda tag: simulate(tag,args), SUITES))
    print('Tests, traces:', tuple(map(sum, zip(*results))))
