"""Single-puzzle rebuild runner for last-mile search.

Usage: python build/one_run.py <pid> <seconds> <seed> <effort> <plateau> <out.csv> [exe]
Feeds the current best program from data/best_verified.csv to build/rebuild.exe,
verifies any shorter output with replay, and appends improvements to out.csv.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import replay  # noqa: E402


def block(pid, puzzle, program):
    lines = ['P {} {} {}'.format(pid, len(puzzle['starting_values']), ' '.join(map(str, puzzle['starting_values']))),
             '{} {}'.format(len(puzzle['targets']), ' '.join(map(str, puzzle['targets']))),
             '{} {} {}'.format(puzzle['value_limit'], puzzle['registers'], len(program))]
    lines += ['{} {} {} {}'.format(*step) for step in program]
    return '\n'.join(lines) + '\n'


def main():
    pid, seconds, seed, effort, plateau, out_csv = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
    exe = sys.argv[7] if len(sys.argv) > 7 else str(ROOT / 'build' / 'rebuild.exe')
    cases = replay.puzzles()
    puzzle = cases[pid]
    best = replay.verify(ROOT / 'data' / 'best_verified.csv', cases)
    program = best[pid]
    t0 = time.time()
    proc = subprocess.Popen([exe, str(seed)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1)
    try:
        proc.stdin.write(f'{int(seconds)} {effort} {plateau}\n' + block(pid, puzzle, program))
        proc.stdin.flush()
        head = proc.stdout.readline().split()
        if not head or head[0] != 'O':
            raise RuntimeError('no result: ' + (proc.stderr.read() if proc.stderr else ''))
        stats = {}
        while True:
            line = proc.stdout.readline().split()
            if not line:
                raise RuntimeError('bad format')
            if line[0] == 'S':
                stats[line[1]] = list(map(int, line[2:]))
            elif line[0] == 'E':
                break
        out = [[f[0], *map(int, f[1:])] for f in (proc.stdout.readline().split() for _ in range(int(head[3])))]
        replay.replay(puzzle, out)
        base_len, new_len = len(program), len(out)
        attempts = sum(s[0] for s in stats.values())
        cpu = float(head[8])
        print(f'{pid}: base {base_len} -> {new_len} reproduced={head[4]} attempts={attempts} cpu={cpu:.1f} wall={time.time()-t0:.1f}', flush=True)
        if new_len < base_len:
            with Path(out_csv).open('a', encoding='utf8') as fh:
                fh.write(json.dumps({'pid': pid, 'base_len': base_len, 'len': new_len,
                                     'seed': seed, 'program': out}, separators=(',', ':')) + '\n')
            print('IMPROVED', pid, base_len, '->', new_len, flush=True)
    finally:
        try:
            proc.stdin.close()
            proc.kill()
        except Exception:
            pass


if __name__ == '__main__':
    main()
