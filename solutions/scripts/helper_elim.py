import sys, json
sys.path.insert(0, 'tools')
import replay
from collections import defaultdict

cases = replay.puzzles()
progs = replay.verify('data/best_verified.csv', cases)

def apply_op(op, a, b, L):
    if op == '+':
        r = a + b
        return r if 1 <= r <= L else None
    if op == '-':
        return a - b if a > b else None
    if op == '*':
        r = a * b
        return r if 1 <= r <= L else None
    if op == '/':
        return a // b if b and a % b == 0 else None
    return None

def analyze(pid, label, prog):
    p = cases[pid]; L = p['value_limit']
    starts = p['starting_values']; starts_set = set(starts)
    targets = set(p['targets'])
    regs = dict(enumerate(starts)); nodes = []; v2n = {}
    for k, (op, i, j, d) in enumerate(prog):
        a, b = regs[i], regs[j]
        v = {'+': a + b, '-': a - b, '*': a * b, '/': a // b}[op]
        regs[d] = v
        nodes.append((v, op, a, b, k)); v2n[v] = k
    operands = {v: [a, b] for v, op, a, b, k in nodes}
    children = defaultdict(set)
    for v, op, a, b, k in nodes:
        children[a].add(v); children[b].add(v)
    allvals = set(starts_set) | set(v2n)
    def descendants(v):
        seen = set(); st = [v]
        while st:
            x = st.pop()
            for y in children[x]:
                if y not in seen:
                    seen.add(y); st.append(y)
        return seen
    # direct consumers (distinct values) for each value
    consumers = defaultdict(set)
    for v, op, a, b, k in nodes:
        consumers[a].add(v); consumers[b].add(v)
    hits = []
    for h in list(v2n.keys()):
        if h in targets:
            continue
        cons = consumers.get(h, set())
        if len(cons) < 2:
            continue  # single-consumer is single-root cone case already searched
        desc_h = descendants(h)
        A = sorted(allvals - {h} - desc_h)
        # quick D1 of A
        D1 = {}
        nA = len(A)
        for i in range(nA):
            a = A[i]
            for j in range(i, nA):
                b = A[j]
                for op in '+-*/':
                    r = apply_op(op, a, b, L)
                    if r is not None and r not in D1:
                        D1[r] = (op, a, b)
        ok = True
        repl = {}
        for c in cons:
            if c in D1:
                repl[c] = D1[c]
            else:
                ok = False; break
        if ok:
            hits.append((h, len(cons), desc_h, repl))
            print('HELPER-ELIM HIT', pid, label, 'h', h, 'consumers', [(c, repl[c]) for c in cons], 'desc', len(desc_h), flush=True)
    if not hits:
        print('HELPER-ELIM none', pid, label, flush=True)
    return hits

for pid in ['scored_0400', 'scored_0964']:
    analyze(pid, 'cur', progs[pid])
