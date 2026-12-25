"""Run one Santa2026 puzzle through a rebuild-family engine and keep strict improvements.

Feeds the current best program to the engine (same stdin protocol as
tools/bench_rebuild.py), verifies every candidate with replay.replay, and
saves any strictly shorter program to solutions/<pid>.json.

Usage:
  python solutions/run_search.py --exe build/rebuild.exe --pid scored_0580 \
      --blocks 6 --seconds 300 --effort 6 --plateau 40 --seed 101
"""
import argparse
import json
import subprocess
import sys
import time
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


def run(exe, seed, pid, puzzle, program, seconds, effort, plateau):
    proc = subprocess.Popen([exe, str(seed)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1)
    try:
        proc.stdin.write(f'{seconds} {effort} {plateau}\n' + block(pid, puzzle, program))
        proc.stdin.flush()
        head = proc.stdout.readline().split()
        if not head or head[0] != 'O':
            raise RuntimeError('no result: ' + (proc.stderr.read() or ''))
        stats = {}
        while True:
            line = proc.stdout.readline().split()
            if not line:
                raise RuntimeError('bad format')
            if line[0] == 'S':
                stats[line[1]] = list(map(int, line[2:]))
            elif line[0] == 'E':
                break
        out = [[f[0], *map(int, f[1:])] for f in
               (proc.stdout.readline().split() for _ in range(int(head[3])))]
        replay.replay(puzzle, out)
        return dict(pid=pid, length=int(head[3]), reproduced=head[4] == '1',
                    cpu=float(head[8]), attempts=sum(s[0] for s in stats.values()),
                    stats=stats, program=out)
    finally:
        try:
            proc.stdin.close()
            proc.kill()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--exe', required=True)
    ap.add_argument('--pid', required=True)
    ap.add_argument('--blocks', type=int, default=1)
    ap.add_argument('--seconds', type=float, default=300)
    ap.add_argument('--effort', type=int, default=6)
    ap.add_argument('--plateau', type=int, default=40)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--source', default=str(replay.BEST))
    args = ap.parse_args()

    cases = replay.puzzles()
    current = replay.verify(args.source, cases)
    pid, puzzle = args.pid, cases[args.pid]
    base_prog = current[pid]
    base_len = len(base_prog)
    print(f'{pid}: base len {base_len}', flush=True)

    best_prog, best_len = base_prog, base_len
    for k in range(args.blocks):
        seed = args.seed + k * 7919
        t0 = time.time()
        r = None
        for attempt in range(3):
            try:
                r = run(args.exe, seed, pid, puzzle, best_prog, args.seconds, args.effort, args.plateau)
                break
            except Exception as exc:
                print(f'block {k} seed {seed} attempt {attempt} FAILED: {exc}', flush=True)
        if r is None:
            continue
        tag = ''
        if r['length'] < best_len:
            best_prog, best_len = r['program'], r['length']
            out = ROOT / 'solutions' / f'{pid}.json'
            out.parent.mkdir(exist_ok=True)
            out.write_text(json.dumps(best_prog, separators=(',', ':')), encoding='utf8')
            tag = f'  IMPROVED -> {best_len} (saved {out})'
        print(f"block {k} seed {seed} exe {Path(args.exe).name} len {r['length']} "
              f"attempts {r['attempts']} cpu {r['cpu']:.0f}s wall {time.time() - t0:.0f}s{tag}", flush=True)
    print(f'final {pid}: {base_len} -> {best_len}')


if __name__ == '__main__':
    main()
