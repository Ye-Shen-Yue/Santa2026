"""Static rewrite analysis: dead instructions and equal-value dedupe.

For a given puzzle program, report:
1. Dead steps: produced value is not uniquely covering a target AND the
   destination register is never read afterwards.
2. Duplicate-value steps: two steps produce the same value; the later step can
   be deleted if its destination register is redirected to the earlier one,
   which is valid when the earlier register is never written afterwards.
3. Reader-redirect feasibility per duplicate pair.

Usage: python tools/rewrite_scan.py <pid> [csv_path]
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import replay


def load_best(path):
    best = {}
    with Path(path).open(encoding='utf-8', newline='') as f:
        for pid, cell in csv.reader(f):
            if pid == 'id':
                continue
            best[pid] = json.loads(cell)
    return best


def analyze(pid, program, puzzle):
    n = len(program)
    targets = set(puzzle['targets'])
    start = puzzle['starting_values']
    regs = start + [None] * (48 - len(start))
    values = []
    for t, ins in enumerate(program):
        op, i, j, d = ins
        a, b = regs[i], regs[j]
        v = {'+': a + b, '-': a - b, '*': a * b, '/': a // b}[op]
        regs[d] = v
        values.append(v)
    produced = {}
    for t, v in enumerate(values):
        produced.setdefault(v, []).append(t)
    dead = []
    for t, ins in enumerate(program):
        op, i, j, d = ins
        v = values[t]
        readers = [s for s in range(t + 1, n) if program[s][1] == d or program[s][2] == d]
        unique_target = v in targets and len(produced[v]) == 1
        if not readers and not unique_target:
            dead.append((t, v, d))
    dupes = []
    for v, ts in produced.items():
        if len(ts) < 2:
            continue
        for a_idx in range(len(ts)):
            for b_idx in range(a_idx + 1, len(ts)):
                t1, t2 = ts[a_idx], ts[b_idx]
                d1, d2 = program[t1][3], program[t2][3]
                # earlier reg must keep the value forever; later reg readers must be redirectable
                writes_after_d1 = [s for s in range(t1 + 1, n) if program[s][3] == d1]
                readers_d2 = [s for s in range(t2 + 1, n) if program[s][1] == d2 or program[s][2] == d2]
                # also writes to d2 between t2+1..n-1 kill readers regardless
                dupes.append(dict(value=v, t1=t1, t2=t2, d1=d1, d2=d2,
                                  d1_rewritten=bool(writes_after_d1),
                                  readers_d2=readers_d2))
    return dead, dupes


def main():
    pid = sys.argv[1]
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / 'data/best_verified.csv'
    cases = replay.puzzles()
    best = load_best(path)
    program = best[pid]
    puzzle = cases[pid]
    dead, dupes = analyze(pid, program, puzzle)
    print(f'{pid}: len={len(program)}')
    print(f'dead steps: {dead}')
    actionable = [d for d in dupes if not d['d1_rewritten']]
    print(f'dup values (earlier reg stable): {len(actionable)}')
    for d in actionable:
        print('  ', d)


if __name__ == '__main__':
    main()
