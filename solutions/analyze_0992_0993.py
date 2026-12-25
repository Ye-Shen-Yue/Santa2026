"""Search the four shortest public lineages, optionally adding one new value."""

import argparse
import itertools
import sys
from collections import defaultdict
from math import isqrt
from pathlib import Path
from time import monotonic

from pysat.card import CardEnc, EncType, IDPool
from pysat.solvers import Solver

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import replay


# Union of the three bank.csv lineages minus the 9960ec7 baseline values.
# Source and extraction details in README.md. No register assignments assumed.
EXTRA = {
    'scored_0992': [
        928587601, 165528739812, 88488330502527528, 238815890032588466,
        266745507417176882, 275045667313580288, 422133127846537376,
        621253801849744193, 695709908001008685, 773313941786654957,
        818654363995820195, 920042877735553148,
    ],
    'scored_0993': [
        5975, 141655, 3291102, 2810069079, 18894791620, 139773428018,
        225283843147, 131526478881028, 197038895587547052, 197038914481529566,
        227969951618803955, 337161130023499984, 368778532754560872,
        368778532755870417, 513614706144832329, 809809310186632165,
    ],
}


def results(a, b):
    yield a + b
    yield a - b
    yield a * b
    if a % b == 0:
        yield a // b


def enumerate_recipes(values, starts, limit):
    recipes = {v: set() for v in values}
    outside = defaultdict(set)
    for a, b in itertools.combinations_with_replacement(sorted(values, reverse=True), 2):
        for v in results(a, b):
            if v <= 0 or v > limit or v in starts or v in (a, b):
                continue
            if v in values:
                recipes[v].add((a, b))
            else:
                outside[v].add((a, b))
    return recipes, outside


def bridges(values, outside):
    # Each use h op a = b implies h is obtainable from a,b by an inverse
    # operation. Account separately for h+h, h*h and h/h.
    special = defaultdict(set)
    for v in values:
        if v % 2 == 0:
            special[v // 2].add(v)
        if isqrt(v) ** 2 == v:
            special[isqrt(v)].add(v)
    for h, sources in outside.items():
        if len(sources) == 1 and h not in special:
            continue
        uses = {(v, h) for v in special[h]}
        # h/h is redundant since any starting value divided by itself gives 1.
        for a, b in sources:
            uses.update(((a, b), (b, a)))
        # A useful helper must produce some value distinct from both inputs.
        if any(v != 1 and v not in pair for v, _ in uses for pair in sources):
            yield h, sources, uses


def closure(values, starts, recipes):
    reached = starts.copy()
    pending = values - reached
    while pending:
        ready = {v for v in pending if any(a in reached and b in reached
                                          for a, b in recipes[v])}
        if not ready:
            break
        reached.update(ready)
        pending -= ready
    return reached


def reachability(values, starts, recipes):
    # Bit i marks values reachable when deleting the i-th value. Propagate
    # every single deletion together until all masks reach a fixed point.
    bit = {v: 1 << i for i, v in enumerate(values)}
    masks = {v: (1 << len(values)) - 1 if v in starts else 0 for v in values}
    changed = True
    while changed:
        changed = False
        for v, pairs in recipes.items():
            mask = masks[v]
            for a, b in pairs:
                mask |= masks[a] & masks[b]
            mask &= ~bit[v]
            if mask != masks[v]:
                masks[v] = mask
                changed = True
    return bit, masks


def search(values, starts, targets, recipes, goal):
    required = starts | targets
    edges = defaultdict(list)
    ids = IDPool()
    selected = {v: ids.id() for v in values}
    bit, masks = reachability(values, starts, recipes)
    redundant = (1 << len(values)) - 1
    for target in targets:
        redundant &= masks[target]
    with Solver(name='cadical195') as solver:
        for v in values - starts:
            # Inputs depending on v cannot participate in its first derivation.
            if not redundant & bit[v]:
                required.add(v)
            for a, b in recipes[v]:
                if masks[a] & masks[b] & bit[v]:
                    edge = ids.id()
                    edges[v].append((a, b, edge))
                    for w in {a, b, v}:
                        solver.add_clause([-edge, selected[w]])
            solver.add_clause([-selected[v]] + [e for _, _, e in edges[v]])
        for v in required:
            solver.add_clause([selected[v]])
        remaining = goal - len(required - starts)
        if remaining < 0:
            return None
        optional = [selected[v] for v in values - required]
        solver.append_formula(CardEnc.atmost(optional, remaining, vpool=ids,
                                             encoding=EncType.totalizer))
        while solver.solve():
            model = set(solver.get_model())
            chosen = {v for v in values if selected[v] in model}
            blocked = chosen - closure(chosen, starts, recipes)
            if not blocked:
                return chosen - starts
            # Whichever blocked value is produced first needs both inputs
            # outside this subset. This cuts cyclic assignments only.
            for v in blocked:
                group = {v}
                pending = [v]
                while pending:
                    for a, b, _ in edges[pending.pop()]:
                        if a in chosen and b in chosen:
                            for w in ({a, b} & blocked) - group:
                                group.add(w)
                                pending.append(w)
                entering = [e for w in group for a, b, e in edges[w]
                            if a not in group and b not in group]
                solver.add_clause([-selected[v]] + entering)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pid', choices=EXTRA)
    parser.add_argument('--bridge', action='store_true')
    args = parser.parse_args()
    start = monotonic()
    cases = replay.puzzles()
    puzzle = cases[args.pid]
    program = replay.verify(replay.BEST, cases)[args.pid]
    starts = set(puzzle['starting_values'])
    targets = set(puzzle['targets'])
    values = starts.union(EXTRA[args.pid], (v for v, *_ in replay.replay(puzzle, program)))
    recipes, outside = enumerate_recipes(values, starts, puzzle['value_limit'])
    goal = len(program) - 1
    print(args.pid, len(values), 'values including starts, goal', goal, flush=True)
    hit = search(values, starts, targets, recipes, goal)
    print('union', 'SAT' if hit else 'UNSAT', flush=True)
    if args.bridge and not hit:
        trials = 0
        for h, sources, uses in bridges(values, outside):
            trials += 1
            extended = recipes.copy()
            extended[h] = sources
            for v, b in uses:
                extended[v] = extended[v] | {(h, b)}
            # The union alone was exhausted, so any improvement must use h.
            hit = search(values | {h}, starts, targets | {h}, extended, goal)
            if hit:
                break
        print('bridge trials', trials, 'SAT' if hit else 'UNSAT')
    if hit:
        print('Needs register scheduling and replay', sorted(hit))
    print('elapsed', round(monotonic() - start, 2))


if __name__ == '__main__':
    main()
