"""Shortest-rebuild analyzer: can each subtree root be produced in 2 ops from
values available strictly before its subtree begins (saving k-2 steps)?

A 2-op production is v = (a IOP b) OOP c  (or v = c OOP (a IOP b) for the
reflected forms R- and R/). All of a, b, c must be available before the
subtree starts.

Usage: python -I build/slack.py <pid>
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import replay as R


def analyze(pid):
    cases = R.puzzles()
    puzzle = cases[pid]
    best = R.verify(ROOT / 'data' / 'best_verified.csv', cases)
    prog = best[pid]
    start = puzzle['starting_values']
    L = puzzle['value_limit']
    regs = start + [None] * (48 - len(start))
    step_val = []
    avail = {}
    for s, v in enumerate(start):
        avail[v] = -1
    for idx, ins in enumerate(prog):
        op, i, j, d = ins
        a, b = regs[i], regs[j]
        v = {'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b, '/': lambda: a // b}[op]()
        regs[d] = v
        step_val.append(v)
        if v not in avail:
            avail[v] = idx

    V = sorted(avail)
    targets = set(puzzle['targets'])
    print(f'== {pid}: len {len(prog)}, distinct values {len(V)}')

    last_write = {}
    dep = []
    for t, ins in enumerate(prog):
        op, i, j, d = ins
        deps = [last_write[r] for r in (i, j) if r in last_write]
        dep.append(deps)
        last_write[d] = t
    sub_set = [None] * len(prog)
    def calc(t):
        if sub_set[t] is not None:
            return sub_set[t]
        s = {t}
        for p in dep[t]:
            s |= calc(p)
        sub_set[t] = s
        return s

    # inner pair dict
    pair = {}
    for i, a in enumerate(V):
        for b in V[:i + 1]:
            z = a + b
            if 1 <= z <= L and z not in pair:
                pair[z] = ('+', a, b)
            if a > b and (a - b) not in pair:
                pair[a - b] = ('-', a, b)
            z = a * b
            if 1 <= z <= L and z not in pair:
                pair[z] = ('*', a, b)
            if b != 0 and a % b == 0:
                z = a // b
                if 1 <= z <= L and z not in pair:
                    pair[z] = ('/', a, b)
    print('pair dict size', len(pair))

    def two_op(v):
        """All ways to write v as (a IOP b) OOP c or c OOP (a IOP b).
        Returns list of (OOP, IOP, a, b, c)."""
        res = []
        P = pair.get
        for c in V:
            w = v - c                       # v = w + c
            p = P(w)
            if p:
                res.append(('+', p[0], p[1], p[2], c))
            w = v + c                       # v = w - c
            p = P(w)
            if p:
                res.append(('-', p[0], p[1], p[2], c))
            if c > v:
                p = P(c - v)                # v = c - w
                if p:
                    res.append(('R-', p[0], p[1], p[2], c))
            if c and v % c == 0:
                p = P(v // c)               # v = w * c
                if p:
                    res.append(('*', p[0], p[1], p[2], c))
            w = v * c                       # v = w / c
            if w <= L:
                p = P(w)
                if p:
                    res.append(('/', p[0], p[1], p[2], c))
            if v and c % v == 0:
                p = P(c // v)               # v = c / w
                if p:
                    res.append(('R/', p[0], p[1], p[2], c))
        return res

    n = len(prog)
    report = []
    for t in range(n):
        v = step_val[t]
        ss = calc(t)
        k = len(ss)
        earliest = min(ss)
        cands = []
        for oop, iop, a, b, c in two_op(v):
            if all(avail.get(x, 10 ** 9) < earliest for x in (a, b, c)):
                cands.append((oop, iop, a, b, c))
        if cands:
            report.append((k - 2, t + 1, v, k, cands, 'TARGET' if v in targets else 'helper'))
    report.sort(key=lambda r: -r[0])
    for saving, t1, v, k, cands, tag in report[:30]:
        oop, iop, a, b, c = cands[0]
        print(f'saving {saving}: step {t1} val {v} k={k} [{tag}] '
              f'v = ({a} {iop} {b}) {oop if oop[0] != "R" else oop[1]+"(rev)"} {c}   ({len(cands)} ways)')
    print('total 2-op candidates:', len(report))


if __name__ == '__main__':
    analyze(sys.argv[1])
