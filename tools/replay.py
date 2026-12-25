import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
SUB = ROOT / 'data'
BASE = SUB / 'merged_best_v1.csv'
BEST = SUB / 'best_verified.csv'


def puzzles(practice=False):
    file = DATA / ('practice_puzzles.csv' if practice else 'puzzles.csv')
    result = {}
    with file.open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            for key in ('starting_values', 'targets', 'value_limit', 'registers'):
                row[key] = json.loads(row[key])
            result[row['id']] = row
    prefix, count = ('practice', 200) if practice else ('scored', 1000)
    if set(result) != {f'{prefix}_{i:04d}' for i in range(1, count + 1)}:
        raise ValueError('puzzle IDs')
    return result


def encode(program):
    return json.dumps(program, separators=(',', ':'))


def replay(puzzle, program):
    if type(program) is not list or len(program) > 4096:
        raise ValueError('invalid program length or type')
    start = puzzle['starting_values']
    regs = start + [None] * (48 - len(start))
    missing = set(puzzle['targets']).difference(start)
    dag = []
    for step, ins in enumerate(program, 1):
        if type(ins) is not list or len(ins) != 4:
            raise ValueError(f'invalid instruction at {step}')
        op, i, j, d = ins
        if any(type(r) is not int or not 0 <= r < 48 for r in (i, j, d)):
            raise ValueError(f'bad register at {step}')
        a, b = regs[i], regs[j]
        if a is None or b is None:
            raise ValueError(f'undefined source at {step}')
        if op == '+':
            v = a + b
        elif op == '-' and a > b:
            v = a - b
        elif op == '*':
            v = a * b
        elif op == '/' and a % b == 0:
            v = a // b
        else:
            raise ValueError(f'illegal arithmetic at {step}')
        if not 1 <= v <= puzzle['value_limit']:
            raise ValueError(f'out of bounds at {step}')
        regs[d] = v
        missing.discard(v)
        dag.append((v, op, a, b))
    if missing:
        raise ValueError(f'missing targets {sorted(missing)}')
    return dag


def verify(path, cases=None):
    cases = puzzles() if cases is None else cases
    result = {}
    with Path(path).open(encoding='utf-8', newline='') as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows) != ['id', 'program']:
            raise ValueError('invalid header')
        for pid, cell in rows:
            if pid not in cases or pid in result or len(cell.encode()) > 131072:
                raise ValueError(f'invalid row {pid}')
            try:
                program = json.loads(cell)
                replay(cases[pid], program)
            except ValueError as exc:
                raise ValueError(f'{pid}: {exc}') from exc
            result[pid] = program
    if result.keys() != cases.keys():
        raise ValueError(f'missing rows {cases.keys() - result.keys()}')
    return result


def score(programs):
    return sum(map(len, programs.values()))


if __name__ == '__main__':
    checks = [(Path(sys.argv[1]), None)] if len(sys.argv) > 1 else [(DATA / 'sample_submission.csv', 1490379), (BASE, 123898)]
    for path, expected in checks:
        rows = verify(path)
        total = score(rows)
        print(path.name, len(rows), total, flush=True)
        if expected is not None and total != expected:
            raise SystemExit(f'expected {expected}')
