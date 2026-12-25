"""Single-puzzle runner for the standalone triwalk engine (src/triwalk.cpp).

triwalk has its own main(): CLI options --time/--seed/--pu0/--pu1/--cycles/
--rb/--cap, reads puzzle blocks on stdin, prints "R <pid> <oldlen> <newlen>"
followed by the program only on a strict improvement ("V" for equal-length
variants). This wrapper feeds one puzzle from the seed CSV, parses the R
block, validates with replay, and saves solutions/<pid>.json.

Usage:
  python tools/triwalk_run.py <pid> --exe build/triwalk.exe --seed 1 \
      --time 600 [--pu0 0.03] [--rb 0.1] [--csv data/best_verified.csv]

Exit codes: 0 improved and saved, 1 clean run without improvement, 2 error.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import replay


def block(pid, puzzle, program):
    lines = ['P {} {} {}'.format(pid, len(puzzle['starting_values']), ' '.join(map(str, puzzle['starting_values']))),
             '{} {}'.format(len(puzzle['targets']), ' '.join(map(str, puzzle['targets']))),
             '{} {} {}'.format(puzzle['value_limit'], puzzle['registers'], len(program))]
    lines += ['{} {} {} {}'.format(*step) for step in program]
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pid')
    ap.add_argument('--exe', default='build/triwalk.exe')
    ap.add_argument('--seed', default='1')
    ap.add_argument('--time', type=float, default=600.0)
    ap.add_argument('--pu0', type=float, default=0.0)
    ap.add_argument('--pu1', type=float, default=1e-5)
    ap.add_argument('--cycles', type=int, default=1)
    ap.add_argument('--rb', type=float, default=0.0)
    ap.add_argument('--cap', type=int, default=2)
    ap.add_argument('--save-variant', action='store_true',
                    help='store equal-length V variants under build/variants/')
    ap.add_argument('--csv', default='data/best_verified.csv')
    args = ap.parse_args()

    cases = replay.puzzles()
    seed_prog = replay.verify(ROOT / args.csv, cases)[args.pid]
    puzzle = cases[args.pid]
    seed_len = len(seed_prog)

    exe = ROOT / args.exe
    if not exe.exists():
        print(f'ERROR missing engine {exe}')
        return 2
    cmd = [str(exe), '--time', str(args.time), '--seed', str(args.seed),
           '--pu0', str(args.pu0), '--pu1', str(args.pu1),
           '--cycles', str(args.cycles), '--rb', str(args.rb), '--cap', str(args.cap)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1)
    try:
        proc.stdin.write(block(args.pid, puzzle, seed_prog))
        proc.stdin.flush()
        proc.stdin.close()
        improved = False
        out_prog = []
        header = None
        for line in proc.stdout:
            parts = line.split()
            if not parts:
                continue
            if parts[0] in ('R', 'V') and header is None:
                header = parts
                improved = parts[0] == 'R'
                continue
            if header is not None and len(header) == 4 and len(out_prog) < int(header[3]):
                op = parts[0]
                out_prog.append([op, *map(int, parts[1:])])
        err = proc.stderr.read()
    finally:
        try:
            proc.kill()
        except Exception:
            pass

    if header is not None and args.save_variant:
        vdir = ROOT / 'build' / 'variants'
        vdir.mkdir(parents=True, exist_ok=True)
        vpath = vdir / f'{args.pid}_{args.seed}.json'
        vpath.write_text(json.dumps(out_prog, separators=(',', ':')), encoding='utf-8')

    if header is None:
        print('NOGAIN', json.dumps(dict(pid=args.pid, seed_len=seed_len,
                                        engine='triwalk', seed=args.seed, time=args.time,
                                        pu0=args.pu0, rb=args.rb)))
        return 1
    out_len = int(header[3])
    summary = dict(pid=args.pid, engine='triwalk', seed=args.seed, time=args.time,
                   pu0=args.pu0, rb=args.rb, seed_len=seed_len, out_len=out_len)
    if not improved or out_len >= seed_len:
        print('NOGAIN', json.dumps(summary))
        return 1
    try:
        replay.replay(puzzle, out_prog)
    except ValueError as exc:
        print(f'ERROR invalid program: {exc}')
        return 2
    dest = ROOT / 'solutions' / f'{args.pid}.json'
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out_prog, separators=(',', ':')), encoding='utf-8')
    summary['saved'] = str(dest.relative_to(ROOT))
    summary['gain'] = seed_len - out_len
    print('IMPROVED', json.dumps(summary))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
