"""Value-fusion analyzer: find single-step replacements for multi-step subtrees.

For each program step s with subtree size k >= 2, check whether val_s can be
produced by ONE op from two values already available before the subtree of s
begins. If so, the subtree can be replaced by a single instruction, saving
k-1 steps (minus the cost of re-producing intermediates shared with other
subtrees, reported separately).

Usage: python -I build/fusion.py <pid>
"""
import json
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
    regs = start + [None] * (48 - len(start))
    # producer step of each register content, per position in time
    # snap[t] = tuple of register contents after step t
    snaps = []
    prod_step = {}  # value -> earliest producing step
    step_val = []
    for idx, ins in enumerate(prog, 1):
        op, i, j, d = ins
        a, b = regs[i], regs[j]
        v = {'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b, '/': lambda: a // b}[op]()
        regs[d] = v
        snaps.append(tuple(regs))
        step_val.append(v)
        if v not in prod_step:
            prod_step[v] = idx

    # subtree: earliest step each register was written by the subtree
    # compute consumers: for each step t (writing reg d), who reads reg d later (first read step)
    n = len(prog)
    write_step_of = [None] * (n + 1)  # per step: the register it writes
    # descendants via register flow: step t reads regs i,j -> depends on last write of i,j before t
    last_write = {}
    dep = []  # dep[t] = list of steps t depends on
    for t, ins in enumerate(prog):
        op, i, j, d = ins
        deps = []
        for r in (i, j):
            if r in last_write:
                deps.append(last_write[r])
        dep.append(deps)
        last_write[d] = t

    # subtree earliest step (including self), and subtree step set size via memo
    sub_min = [None] * n
    sub_set = [None] * n
    def calc(t):
        if sub_set[t] is not None:
            return sub_set[t]
        s = {t}
        for p in dep[t]:
            s |= calc(p)
        sub_set[t] = s
        return s

    # earliest availability step: a value v (register content) is available at step t
    # if some register holds v after step p for p <= t. We use prod_step (earliest).
    targets = set(puzzle['targets'])
    print(f'== {pid}: len {n}, targets {len(targets)}')
    cands = []
    for t in range(n):
        v = step_val[t]
        ss = calc(t)
        k = len(ss)
        if k < 2:
            continue
        earliest = min(ss)  # subtree starts at step earliest (1-based)
        # pair values available strictly before step `earliest` (produced at step < earliest)
        avail = []
        seen = set()
        for p in range(earliest - 1):
            w = step_val[p]
            if w not in seen:
                seen.add(w)
                avail.append(w)
        amap = set(avail)
        found = []
        for x in avail:
            for y in avail:
                for op in '+-*/':
                    if op == '+':
                        z = x + y
                    elif op == '-':
                        z = x - y
                    elif op == '*':
                        z = x * y
                    else:
                        if y != 0 and x % y == 0:
                            z = x // y
                        else:
                            continue
                    if z == v and not (1 <= z <= puzzle['value_limit']):
                        continue
                    if z == v:
                        found.append((op, x, y))
        if found:
            is_t = 'TARGET' if v in targets else 'helper'
            # intermediates of subtree shared with outside consumers
            shared = []
            for p in ss:
                w = prog[p][3]  # written register
                wv = step_val[p]
                # consumed by any step outside subtree at/after? crude: any other step reads that register after p and outside set
                outside_reads = [q for q in range(p + 1, n)
                                 if prog[q][1] == w or prog[q][2] == w]
                if any(q not in ss for q in outside_reads):
                    shared.append(wv)
            cands.append((k - 1, t + 1, v, is_t, found[0], len(found), sorted(shared)))
    cands.sort(reverse=True)
    for saving, t1, v, is_t, f, nf, shared in cands[:40]:
        print(f'saving {saving}: step {t1} val {v} [{is_t}] as {f[0]} ({f[1]} {f[0]} {f[2]}) x{nf} shared_out={shared[:4]}')
    print('total candidates:', len(cands), 'max saving:', cands[0][0] if cands else 0)


if __name__ == '__main__':
    analyze(sys.argv[1])
