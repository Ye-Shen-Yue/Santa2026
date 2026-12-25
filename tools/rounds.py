"""Sequential two-slot search rounds for the two assigned puzzles.

Runs one engine pair at a time (at most two processes), logging one line per
slot. Engines: chain, dual, rebuild (effort 8 / plateau 50), triwalk (pu0
0.08, cap 3). Improvement saving is handled by the runners themselves
(solutions/<pid>.json).

Usage: python tools/rounds.py [--seconds 900]
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
PUZZLES = ['scored_0748', 'scored_0207']

ROUNDS = [
    ('chain', 'tools/single_run.py', dict(exe='build/chain.exe', effort=4, plateau=20)),
    ('dual', 'tools/single_run.py', dict(exe='build/dual.exe', effort=4, plateau=20)),
    ('rebuild8', 'tools/single_run.py', dict(exe='build/rebuild.exe', effort=8, plateau=50)),
    ('triwalk', 'tools/triwalk_run.py', dict(pu0=0.08, cap=3, save_variant=True)),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seconds', type=float, default=900.0)
    ap.add_argument('--seed-base', type=int, default=300)
    args = ap.parse_args()
    for name, script, kwargs in ROUNDS:
        procs = []
        for k, pid in enumerate(PUZZLES):
            cmd = [PY, '-u', str(ROOT / script), pid, '--seed', str(args.seed_base + k),
                   '--seconds' if script.endswith('single_run.py') else '--time', str(args.seconds)]
            for key, val in kwargs.items():
                flag = '--' + key.replace('_', '-')
                if isinstance(val, bool):
                    if val:
                        cmd.append(flag)
                else:
                    cmd += [flag, str(val)]
            log = ROOT / 'build' / f'round_{name}_{pid}.log'
            log.parent.mkdir(exist_ok=True)
            procs.append((pid, subprocess.Popen(cmd, stdout=open(log, 'w'), stderr=subprocess.STDOUT)))
        for pid, proc in procs:
            proc.wait()
            out = (ROOT / 'build' / f'round_{name}_{pid}.log').read_text(encoding='utf8', errors='replace').strip()
            print(f'[{time.strftime("%H:%M:%S")}] {name} {pid}: {out.splitlines()[-1] if out else "(empty)"}', flush=True)


if __name__ == '__main__':
    main()
