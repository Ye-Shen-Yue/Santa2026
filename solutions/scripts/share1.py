import sys, json
sys.path.insert(0, 'tools')
import replay
from collections import defaultdict

cases = replay.puzzles()
progs = replay.verify('data/best_verified.csv', cases)
pool = json.load(open('build/dl/extra/ghazarosbarseghyan91_santa-2026-program-pool/pool.json', encoding='utf8'))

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

def one_fixed(b, r, L):
    res = []
    x = r - b
    if 1 <= x <= L:
        res.append(('+', x, b, x)); res.append(('+', b, x, x))
    x = r + b
    if x <= L:
        res.append(('-', x, b, x))
    if b > r:
        res.append(('-', b, b - r, b - r))
    if b and r % b == 0:
        x = r // b
        if x >= 1:
            res.append(('*', x, b, x)); res.append(('*', b, x, x))
    if b and r <= L // b:
        res.append(('/', r * b, b, r * b))
    if r and b % r == 0:
        x = b // r
        if x >= 1:
            res.append(('/', b, x, x))
    return res

def analyze(pid, label, prog, L_override=None):
    p = cases[pid]
    L = p['value_limit']
    starts = p['starting_values']
    starts_set = set(starts)
    targets = set(p['targets'])
    regs = dict(enumerate(starts))
    nodes = []
    v2n = {}
    for k, (op, i, j, d) in enumerate(prog):
        a, b = regs[i], regs[j]
        v = {'+': a + b, '-': a - b, '*': a * b, '/': a // b}[op]
        regs[d] = v
        nodes.append((v, op, a, b, k))
        v2n[v] = k
    operands = {v: [a, b] for v, op, a, b, k in nodes}
    users = defaultdict(set); children = defaultdict(set)
    for v, op, a, b, k in nodes:
        users[a].add(v); users[b].add(v)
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
    def private_cone(root):
        C = {root}
        while True:
            add = set()
            for x in C:
                for o in operands.get(x, []):
                    if o in v2n and o not in C and users[o] <= C:
                        add.add(o)
            if not add: break
            C |= add
        return C
    # global D1 witness map: all values reachable in 1 op from allvals
    av = sorted(allvals)
    D1 = {}
    n = len(av)
    for i in range(n):
        a = av[i]
        for j in range(n):
            b = av[j]
            for op in '+-*/':
                r = apply_op(op, a, b, L)
                if r is not None and r not in allvals and r not in D1:
                    D1[r] = (op, a, b)
    # per root candidates
    root_info = {}
    cand_by_s = defaultdict(list)
    for v, op, a, b, k in nodes:
        C = private_cone(v)
        ci = len(C)
        if ci < 2:
            continue
        desc = descendants(v)
        excl = C | desc
        B = sorted(allvals - excl)
        Bset = set(B)
        cands = {}
        for bb in B:
            for rop, l, rr, s in one_fixed(bb, v, L):
                if s in allvals or s == v:
                    continue
                if s not in D1:
                    continue
                w = D1[s]
                if w[1] in excl or w[2] in excl:
                    continue
                # ensure root derivation operands valid and don't use v/desc/cone
                if l in excl or rr in excl:
                    continue
                if apply_op(rop, l, rr, L) != v:
                    continue
                if s not in cands:
                    cands[s] = (rop, l, rr, w)
        root_info[v] = (C, desc, Bset, ci)
        for s in cands:
            cand_by_s[s].append((v, cands[s]))
    # group by s and check subsets (greedy: all roots using s; check disjoint cones)
    hits = []
    for s, lst in cand_by_s.items():
        if len(lst) < 2:
            continue
        # sort roots by cone size descending; greedily select roots with disjoint cones/excl compatibility
        lst.sort(key=lambda x: -root_info[x[0]][3])
        selected = []
        used_excl = set()
        used_cone = set()
        for v, w in lst:
            C, desc, Bset, ci = root_info[v]
            excl = C | desc
            if C & used_cone:
                continue
            if excl & used_excl:
                # allow overlap in desc? be conservative: skip
                continue
            # check s witness earlier operands and root operands not in union; already individually; union check
            selected.append((v, w))
            used_cone |= C
            used_excl |= excl
        if len(selected) >= 2:
            sumci = sum(root_info[v][3] for v, w in selected)
            sav = sumci - (1 + len(selected))
            if sav > 0:
                hits.append((sav, s, [(v, w, root_info[v][3], v in targets) for v, w in selected]))
    if hits:
        hits.sort(reverse=True)
        for sav, s, sel in hits[:20]:
            print('SHARE1 HIT', pid, label, 'save', sav, 's', s, 'roots', sel, flush=True)
    else:
        print('SHARE1 none', pid, label, 'candidates s with >=2 roots', sum(1 for x in cand_by_s.values() if len(x)>=2), flush=True)
    return hits

for pid in ['scored_0400', 'scored_0964']:
    analyze(pid, 'cur', progs[pid])
    # equal-length public variants too
    for idx, prog in enumerate(pool[pid]):
        if len(prog) <= len(progs[pid]):
            analyze(pid, f'pool{idx}', prog)
