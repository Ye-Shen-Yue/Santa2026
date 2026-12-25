"""Horner2 static scan: re-derive a value as one direct operand pair.

The engine's propose() offers Horner3/Horner4/split21/split22 but never
Horner2: "root = u op v with both operands kept" (an empty new-value group is
skipped). This scan finds such moves statically and performs the program
surgery directly:

1. cut(v): transitive single-consumer chain of removable (non-start, non-
   target) operand values feeding v. Deleting the cut keeps every other
   derivation intact.
2. Candidate pair (u, w) from the remaining values whose ancestor closures
   avoid the cut and v, available in registers at v's position.
3. Emit [op, ru, rw, rd] in place of v's instruction, drop cut instructions,
   accept only if replay passes and length shrinks.

Usage: python tools/horner2_scan.py <pid> [--csv data/best_verified.csv]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import replay


def load_best(path):
    best = {}
    with Path(path).open(encoding='utf-8', newline='') as f:
        for pid, cell in csv_reader(f):
            if pid == 'id':
                continue
            best[pid] = json.loads(cell)
    return best


def csv_reader(stream):
    import csv
    return csv.reader(stream, strict=True)


def simulate(puzzle, program):
    start = puzzle['starting_values']
    regs = list(start) + [None] * (48 - len(start))
    steps = []
    for ins in program:
        op, i, j, d = ins
        a, b = regs[i], regs[j]
        v = {'+': a + b, '-': a - b, '*': a * b, '/': a // b}[op]
        regs[d] = v
        steps.append((v, op, a, b, d))
    return regs, steps


def scan(pid, program, puzzle):
    starts = set(puzzle['starting_values'])
    targets = set(puzzle['targets'])
    _, steps = simulate(puzzle, program)
    n = len(program)
    # value -> producing position (values are unique in these programs)
    pos = {}
    for p, (v, op, a, b, d) in enumerate(steps):
        pos[v] = p
    # consumers: value -> set of consumer positions
    consumers = {}
    for p, (v, op, a, b, d) in enumerate(steps):
        consumers.setdefault(a, set()).add(p)
        consumers.setdefault(b, set()).add(p)
    # operand pairs per position
    operands = [(a, b) for (v, op, a, b, d) in steps]
    # transitive ancestors (including self)
    anc = {}
    for p, (v, op, a, b, d) in enumerate(steps):
        s = anc.get(a, {a}) | anc.get(b, {b})
        anc[v] = s | {v}

    def removable(w):
        return w not in starts and w not in targets

    def cut_of(v):
        cut = []
        seen = {v}
        stack = [w for w in dict.fromkeys(operands[pos[v]])]
        while stack:
            w = stack.pop()
            if w in seen or not removable(w):
                continue
            cs = consumers.get(w, set())
            if len(cs) != 1:
                continue
            cut.append(w)
            seen.add(w)
            stack.extend(dict.fromkeys(operands[pos[w]]))
        return cut

    forbidden_cache = {}

    results = []
    for v, p_v in sorted(pos.items(), key=lambda kv: kv[1]):
        if v in starts:
            continue
        cut = cut_of(v)
        if len(cut) < 1:
            continue
        cutset = frozenset(cut) | {v}
        forb = forbidden_cache.get(cutset)
        if forb is None:
            forb = {w for w in pos if w not in cutset and (anc[w] & cutset)}
            forbidden_cache[cutset] = forb
        allowed = [w for w in pos if w not in forb and w not in cutset]
        # registers holding each allowed value at position p_v
        regs, _ = simulate(puzzle, program[:p_v])
        holder = {}
        for r, val in enumerate(regs):
            if val is not None:
                holder[val] = r
        found = None
        m = len(allowed)
        L = puzzle['value_limit']
        for ai in range(m):
            u = allowed[ai]
            ru = holder.get(u)
            if ru is None:
                continue
            for bi in range(ai, m):
                w = allowed[bi]
                rw = holder.get(w)
                if rw is None:
                    continue
                for op, x, y, rx, ry in (('+', u, w, ru, rw), ('+', w, u, rw, ru),
                                         ('*', u, w, ru, rw), ('*', w, u, rw, ru),
                                         ('-', u, w, ru, rw), ('/', u, w, ru, rw)):
                    if op == '+' and x + y > L:
                        continue
                    if op == '*' and x * y > L:
                        continue
                    if op == '-' and not x > y:
                        continue
                    if op == '/' and (x == y or x % y != 0):
                        continue
                    res = {'+': x + y, '*': x * y, '-': x - y, '/': x // y}[op]
                    if res != v:
                        continue
                    found = (op, rx, ry, cut)
                    break
                if found:
                    break
            if found:
                break
        if found:
            results.append(dict(value=v, position=p_v, gain=len(cut), cut=cut, new_ins=found[:3]))
    return results


def apply_surgery(program, position, cut_positions, new_ins):
    cutpos = set(cut_positions)
    out = []
    for p, ins in enumerate(program):
        if p in cutpos:
            continue
        if p == position:
            op, i, j = new_ins
            out.append([op, i, j, ins[3]])
            continue
        out.append(list(ins))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pid')
    ap.add_argument('--csv', default='data/best_verified.csv')
    ap.add_argument('--apply', action='store_true', help='save best verified surgery')
    args = ap.parse_args()
    cases = replay.puzzles()
    program = replay.verify(ROOT / args.csv, cases)[args.pid]
    puzzle = cases[args.pid]
    results = scan(args.pid, program, puzzle)
    print(f'{args.pid}: len={len(program)} horner2 candidates={len(results)}')
    best = None
    for r in results:
        cut_positions = [pos_of for pos_of in []]  # filled below
    # map cut values to positions
    _, steps = simulate(puzzle, program)
    valpos = {s[0]: p for p, s in enumerate(steps)}
    for r in results:
        cp = [valpos[w] for w in r['cut']]
        newprog = apply_surgery(program, r['position'], cp, r['new_ins'])
        ok = True
        try:
            replay.replay(puzzle, newprog)
        except ValueError as exc:
            ok = False
            print(f"  REJECT value={r['value']} gain={r['gain']}: {exc}")
        if ok:
            print(f"  OK value={r['value']} gain={r['gain']} cut={r['cut']} new={r['new_ins']} -> len={len(newprog)}")
            if best is None or len(newprog) < len(best):
                best = newprog
    if args.apply and best is not None:
        dest = ROOT / 'solutions' / f'{args.pid}.json'
        dest.parent.mkdir(exist_ok=True)
        dest.write_text(json.dumps(best, separators=(',', ':')), encoding='utf-8')
        print('SAVED', dest, 'len', len(best))


if __name__ == '__main__':
    main()
