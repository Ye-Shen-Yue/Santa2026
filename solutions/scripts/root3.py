import sys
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

def one_fixed(b, r, L):
    """Return list of (op,l,r2,other) where r = l op r2 and one of l,r2 equals b,
    other is the other operand."""
    res = []
    # r = x + b or b + x
    x = r - b
    if 1 <= x <= L:
        res.append(('+', x, b, x))
        res.append(('+', b, x, x))
    # r = x - b
    x = r + b
    if x <= L:
        res.append(('-', x, b, x))
    # r = b - x
    if b > r:
        res.append(('-', b, b - r, b - r))
    # r = x * b or b * x
    if r % b == 0:
        x = r // b
        if x >= 1:
            res.append(('*', x, b, x))
            res.append(('*', b, x, x))
    # r = x / b  -> x = r*b
    if r <= L // b:
        res.append(('/', r * b, b, r * b))
    # r = b / x -> x = b/r if divisible
    if b % r == 0:
        x = b // r
        if x >= 1:
            res.append(('/', b, x, x))
    return res

for pid in ['scored_0400', 'scored_0964']:
    p = cases[pid]
    prog = progs[pid]
    L = p['value_limit']
    starts = set(p['starting_values'])
    targets = set(p['targets'])
    regs = dict(enumerate(p['starting_values']))
    nodes = []
    v2n = {}
    for k, (op, i, j, d) in enumerate(prog):
        a, b = regs[i], regs[j]
        v = {'+': a + b, '-': a - b, '*': a * b, '/': a // b}[op]
        regs[d] = v
        nodes.append((v, op, a, b, k))
        v2n[v] = k
    operands = {}
    users = defaultdict(set)
    children = defaultdict(set)
    for v, op, a, b, k in nodes:
        operands[v] = [a, b]
        users[a].add(v)
        users[b].add(v)
        children[a].add(v)
        children[b].add(v)

    def descendants(v):
        seen = set()
        st = [v]
        while st:
            x = st.pop()
            for y in children[x]:
                if y not in seen:
                    seen.add(y)
                    st.append(y)
        return seen

    def private_cone(root):
        C = {root}
        while True:
            add = set()
            for x in C:
                for o in operands.get(x, []):
                    if o in v2n and o not in C and users[o] <= C:
                        add.add(o)
            if not add:
                break
            C |= add
        return C

    allvals = set(starts) | set(v2n)

    def build_D1(B):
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

    def find_cost_le_2(root, B, Bset, D1):
        """Return (cost, tree) with cost<=2 or None. tree is int leaf or (op,l,r)."""
        if root in Bset:
            return (0, root)
        # 1-op or 2-op: root = x op b, x in B or D1
        for b in B:
            for op, l, r, other in one_fixed(b, root, L):
                if other in Bset:
                    return (1, (op, l, r))
                if other in D1:
                    w = D1[other]
                    tree = (op, w[0], w[1], w[2]) if False else None
                    otree = (w[0], w[1], w[2])
                    left = otree if l == other else b
                    right = otree if r == other else b
                    return (2, (op, left, right))
        return None

    def find_cost_le_3(root, B, Bset, D1):
        res = find_cost_le_2(root, B, Bset, D1)
        if res:
            return res
        for b in B:
            for op, l, r, other in one_fixed(b, root, L):
                # if other==b (both sides b), cost is 1 op already checked
                if other == b:
                    continue
                h = find_cost_le_2(other, B, Bset, D1)
                if h:
                    otree = h[1]
                    left = otree if l == other else b
                    right = otree if r == other else b
                    return (1 + h[0], (op, left, right))
        return None

    def eval_tree(t, Bset):
        if isinstance(t, int):
            assert t in Bset
            return t
        op, l, r = t
        a = eval_tree(l, Bset)
        b = eval_tree(r, Bset)
        v = apply_op(op, a, b, L)
        assert v is not None, (t, a, b)
        return v

    for root in [v for v, op, a, b, k in nodes]:
        C = private_cone(root)
        if len(C) < 4:
            continue
        desc = descendants(root)
        B = sorted(allvals - C - desc)
        Bset = set(B)
        D1 = build_D1(B)
        e = find_cost_le_3(root, B, Bset, D1)
        if e:
            cost, tree = e
            assert eval_tree(tree, Bset) == root
            print('HIT3', pid, 'save', len(C) - cost, 'root', root,
                  'target' if root in targets else 'helper', 'cone', len(C),
                  'cost', cost, 'tree', tree, flush=True)
        # else print progress? no
    print('====', pid, 'done', flush=True)
