"""Find shorter arithmetic DAGs by combining replayed 0581/0840 programs."""
import argparse
import csv
import hashlib
import io
import json
import time
import zipfile
from itertools import combinations_with_replacement
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError

from pysat.card import ITotalizer
from pysat.formula import IDPool, WCNF
from pysat.examples.rc2 import RC2

import replay

IDS = ('scored_0581', 'scored_0840')
SOURCES = (
    'leoprovorov/santa-2026-ice-and-fire-programs',
    'xaxipirulazo/santa-2026-frontier-lineage-bank',
    'georgymamarin/santa-2026-two-program-lineages',
    'coltondowning/santa-2026-public-frontier-bank',
)


def fetch(directory, cases):
    for source in SOURCES:
        print('Reading', source, flush=True)
        for host in ('www.kaggle.com/api', 'api.kaggle.com', 'www.kaggle.com/api'):
            try:
                url = f'https://{host}/v1/datasets/download/{source}'
                with urlopen(url, timeout=60) as response:
                    archive = zipfile.ZipFile(io.BytesIO(response.read()))
                break
            except (URLError, TimeoutError, zipfile.BadZipFile) as error:
                print(source, type(error).__name__, flush=True)
        else:
            raise RuntimeError(f'Could not download {source}')
        for name in archive.namelist():
            if not name.endswith('.csv'):
                continue
            with archive.open(name) as stream:
                rows = (line.decode() for line in stream if any(pid.encode() in line for pid in IDS))
                for row in csv.reader(rows):
                    for pid in IDS:
                        if pid not in row:
                            continue
                        for cell in row:
                            if not cell.startswith('[['):
                                continue
                            try:
                                program = json.loads(cell)
                                replay.replay(cases[pid], program)
                            except ValueError:
                                continue
                            encoded = replay.encode(program)
                            tag = hashlib.sha256(encoded.encode()).hexdigest()[:16]
                            path = directory / f'{pid}_{len(program)}_{tag}.json'
                            path.write_text(encoded)


def derivations(pool, start):
    edges = {v: set() for v in pool}
    for b, a in combinations_with_replacement(sorted(pool | start), 2):
        for value in (a + b, a - b, a * b, a // b if a % b == 0 else 0):
            if value in pool and value not in (a, b):
                edges[value].add((a, b))
    return edges


def closure(start, allowed, edges):
    reached = set(start)
    order = []
    while True:
        size = len(reached)
        for v in allowed - reached:
            if any(a in reached and b in reached for a, b in edges[v]):
                reached.add(v)
                order.append(v)
        if len(reached) == size:
            return reached, order


def encode_graph(solver, ids, start, targets, pool, edges):
    for v in targets | start:
        solver.append([ids.id(v)])
    for v in sorted(pool):
        # A parent must be reachable before v. This also detects mandatory values.
        reached, _ = closure(start, pool - {v}, edges)
        if not targets <= reached:
            solver.append([ids.id(v)])
        choices = []
        for a, b in sorted(edges[v]):
            if a not in reached or b not in reached:
                continue
            edge = ids.id((v, a, b))
            choices.append(edge)
            for parent in {a, b}:
                solver.append([-edge, ids.id(parent)])
                if parent in pool:
                    # Opposite dependencies cannot both hold.
                    before = ids.id(tuple(sorted((parent, v))))
                    solver.append([-edge, before if parent < v else -before])
        solver.append([-ids.id(v), *choices])


def solve(start, targets, original, pool, limit, radius, seconds):
    edges = derivations(pool, start)
    ids = IDPool()
    formula = WCNF()
    encode_graph(formula, ids, start, targets, pool, edges)
    for v in pool:
        formula.append([-ids.id(v)], weight=1)
    extra = [ids.id(v) for v in sorted(pool - original)]
    if len(extra) > radius:
        with ITotalizer(lits=extra, ubound=radius, top_id=ids.top) as counter:
            for clause in counter.cnf.clauses:
                formula.append(clause)
            formula.append([-counter.rhs[radius]])
    deadline = time.monotonic() + seconds
    with RC2(formula, solver='g4', adapt=True) as solver:
        while time.monotonic() < deadline:
            result = solver.compute()
            if result is None or solver.cost > limit:
                print('No shorter DAG in this pool and radius')
                return
            model = set(result)
            chosen = {v for v in pool if ids.id(v) in model}
            reached, order = closure(start, chosen, edges)
            if targets <= reached:
                return order
            # Any derivation entering the unreachable set needs an outside parent
            # absent from this model. At least one target is unreachable.
            missing = chosen - reached
            outside = {x for v in missing for pair in edges[v] if missing.isdisjoint(pair)
                       for x in pair if x not in reached}
            solver.add_clause([ids.id(x) for x in outside])
        print('Time budget exhausted')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=replay.ROOT / 'build' / 'fusion_c')
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--radius', type=int, default=110)
    parser.add_argument('--distance', type=int, default=34)
    parser.add_argument('--seconds', type=int, default=30)
    args = parser.parse_args()
    args.directory.mkdir(exist_ok=True, parents=True)
    cases = replay.puzzles()
    base = replay.verify(replay.BEST, cases)
    if args.fetch:
        fetch(args.directory, cases)
    for pid in IDS:
        puzzle = cases[pid]
        start = set(puzzle['starting_values'])
        targets = set(puzzle['targets'])
        original = {v for v, *_ in replay.replay(puzzle, base[pid])} - start
        pool = set(original)
        for path in sorted(args.directory.glob(pid + '_*.json')):
            program = json.loads(path.read_text())
            values = {v for v, *_ in replay.replay(puzzle, program)} - start
            if len(original - values) < args.distance:
                pool.update(values)
        if pool == original:
            print(pid, 'No additional values. Check --directory or run with --fetch.')
        print(pid, 'pool', len(pool), 'radius', args.radius, flush=True)
        begin = time.monotonic()
        order = solve(start, targets, original, pool, len(base[pid]) - 1, args.radius, args.seconds)
        if order is not None:
            path = args.directory / (pid + '.values')
            path.write_text(json.dumps(order))
            print('Unscheduled DAG', len(order), path)
        print('Elapsed', round(time.monotonic() - begin, 2), flush=True)


if __name__ == '__main__':
    main()
