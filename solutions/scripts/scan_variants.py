import sys, json, glob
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
        res.append(('+', x, b, x))
        res.append(('+', b, x, x))
    x = r + b
    if x <= L:
        res.append(('-', x, b, x))
    if b > r:
        res.append(('-', b, b - r, b - r))
    if b and r % b == 0:
        x = r // b
        if x >= 1:
            res.append(('*', x, b, x))
            res.append(('*', b, x, x))
    if b and r <= L // b:
        res.append(('/', r * b, b, r * b))
    if r and b % r == 0:
        x = b // r
        if x >= 1:
            res.append(('/', b, x, x))
    return res

def build_D1(B, L):
    D1 = {}
    n = len(B)
    for i in range(n):
        a = B[i]
        for j in range(i, n):
            b = B[j]
            for op in '+-*/':
                r = apply_op(op, a, b, L)
                if r is not None and r not in D1:
                    D1[r] = (op, a, b)
    return D1

def find_le2(root, B, Bset, D1, L):
    if root in Bset:
        return (0, root)
    for b in B:
        for op, l, r, other in one_fixed(b, root, L):
            if other in Bset:
                return (1, (op, l, r))
            if other in D1:
                w = D1[other]
                otree = (w[0], w[1], w[2])
                left = otree if l == other else b
                right = otree if r == other else b
                return (2, (op, left, right))
    return None

def find_le3(root, B, Bset, D1, L):
    res = find_le2(root, B, Bset, D1, L)
    if res:
        return res
    # Unbalanced (0,2)/(2,0): one side in B, other <=2 ops
    for b in B:
        for op, l, r, other in one_fixed(b, root, L):
            if other == b:
                continue
            h = find_le2(other, B, Bset, D1, L)
            if h:
                otree = h[1]
                left = otree if l == other else b
                right = otree if r == other else b
                return (1 + h[0], (op, left, right))
    # Balanced (1,1): both sides in D1
    D1set = D1
    for d1 in D1:
        w1 = D1[d1]
        t1 = (w1[0], w1[1], w1[2])
        # root = d1 + d2
        d2 = root - d1
        if d2 in D1set:
            w2 = D1set[d2]
            return (3, ('+', t1, (w2[0], w2[1], w2[2])))
        # root = d1 - d2
        if d1 > root and (d1 - root) in D1set:
            w2 = D1set[d1 - root]
            return (3, ('-', t1, (w2[0], w2[1], w2[2])))
        # root = d2 - d1
        if root + d1 <= L and (root + d1) in D1set:
            w2 = D1set[root + d1]
            return (3, ('-', (w2[0], w2[1], w2[2]), t1))
        # root = d1 * d2
        if d1 and root % d1 == 0 and (root // d1) in D1set:
            w2 = D1set[root // d1]
            return (3, ('*', t1, (w2[0], w2[1], w2[2])))
        # root = d1 / d2 -> d1 = root*d2
        if root <= L // d1:
            z = root * d1  # d1*d2=root => wait d1/d2=root -> d1=root*d2, so d2=d1/root not root*d1
        # handle division properly below outside loop
        if d1 % root == 0 and (d1 // root) in D1set:
            w2 = D1set[d1 // root]
            return (3, ('/', t1, (w2[0], w2[1], w2[2])))
        if root and d1 <= L // root:
            d2 = d1 * root
            if d2 in D1set:
                w2 = D1set[d2]
                return (3, ('/', (w2[0], w2[1], w2[2]), t1))
    return None

def eval_tree(t, Bset, L):
    if isinstance(t, int):
        assert t in Bset
        return t
    op, l, r = t
    a = eval_tree(l, Bset, L)
    b = eval_tree(r, Bset, L)
    v = apply_op(op, a, b, L)
    assert v is not None, (t, a, b)
    return v

def analyze(pid, label, prog):
    p = cases[pid]
    L = p['value_limit']
    starts = set(p['starting_values'])
    targets = set(p['targets'])
    regs = dict(enumerate(p['starting_values']))
    nodes = []
    for k, (op, i, j, d) in enumerate(prog):
        a, b = regs[i], regs[j]
        v = {'+': a + b, '-': a - b, '*': a * b, '/': a // b}[op]
        regs[d] = v
        nodes.append((v, op, a, b, k))
    v2n = {v: k for v, op, a, b, k in nodes}
    operands = {v: [a, b] for v, op, a, b, k in nodes}
    users = defaultdict(set)
    children = defaultdict(set)
    for v, op, a, b, k in nodes:
        users[a].add(v); users[b].add(v)
        children[a].add(v); children[b].add(v)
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
    allvals = set(starts) | set(v2n)
    hits = []
    for root in [v for v, op, a, b, k in nodes]:
        C = private_cone(root)
        if len(C) < 3:
            continue
        desc = descendants(root)
        B = sorted(allvals - C - desc)
        Bset = set(B)
        D1 = build_D1(B, L)
        e = find_le3(root, B, Bset, D1, L) if len(C) >= 4 else find_le2(root, B, Bset, D1, L)
        if e:
            cost, tree = e
            if cost < len(C):
                assert eval_tree(tree, Bset, L) == root
                hits.append((len(C) - cost, root, root in targets, len(C), cost, tree))
                print('HIT', pid, label, 'save', len(C) - cost, 'root', root,
                      'T' if root in targets else 'H', 'cone', len(C), 'cost', cost, 'tree', tree, flush=True)
    return hits

for pid in ['scored_0400', 'scored_0964']:
    for idx, prog in enumerate(pool[pid]):
        if len(prog) <= len(progs[pid]) + 1:
            analyze(pid, f'pool{idx}:{len(prog)}', prog)
print('scan done')
