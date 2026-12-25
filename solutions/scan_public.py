"""Scan public program files (CSV / JSON / JSONL) for strictly shorter valid programs.

Every candidate is replayed with tools/replay.py before it counts. A CSV row
may carry the program in any column; JSON files are walked for programs stored
under a puzzle id or next to an "id" field. Extra columns (source, length,
timestamps) are ignored. The shortest valid program per puzzle is reported.

Usage:
  python -I solutions/scan_public.py --dir <download dir> [--pids scored_0580 scored_0442]
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import replay


def is_program(value):
    return (type(value) is list and 0 < len(value) <= 4096
            and all(type(step) is list and len(step) == 4 for step in value[:16]))


def programs_in_row(row):
    """Yield (column, program) for every CSV cell that parses as a program."""
    for key, cell in row.items():
        cell = (cell or '').strip()
        if not cell.startswith('['):
            continue
        try:
            value = json.loads(cell)
        except ValueError:
            continue
        if is_program(value):
            yield key, value


def programs_in_json(node, pids, path='root'):
    """Yield (pid or None, location, program) for programs found in a JSON tree.

    A pid is None when the program sits at a node that names no puzzle; such
    programs are tried against every requested puzzle (replay rejects mismatches).
    """
    if isinstance(node, dict):
        for key, value in node.items():
            if key in pids:
                if is_program(value):
                    yield key, f'{path}.{key}', value
                elif isinstance(value, list):
                    for k, item in enumerate(value):
                        if is_program(item):
                            yield key, f'{path}.{key}[{k}]', item
                continue
            yield from programs_in_json(value, pids, f'{path}.{key}')
        pid = node.get('id')
        for key, value in node.items():
            if key == 'id':
                continue
            if is_program(value):
                yield pid, f'{path}.{key}', value
            elif isinstance(value, list):
                for k, item in enumerate(value):
                    if is_program(item):
                        yield pid, f'{path}.{key}[{k}]', item
    elif isinstance(node, list):
        for k, value in enumerate(node):
            yield from programs_in_json(value, pids, f'{path}[{k}]')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--pids', nargs='+', default=['scored_0580', 'scored_0442'])
    args = ap.parse_args()

    cases = replay.puzzles()
    base = replay.verify(replay.BEST, cases)
    pids = set(args.pids)
    best = {pid: (len(base[pid]), None, None) for pid in pids}
    sources = {}
    seen = set()

    def offer(pid, where, program):
        key = (pid, json.dumps(program, separators=(',', ':')))
        if key in seen:
            return
        seen.add(key)
        try:
            replay.replay(cases[pid], program)
        except ValueError:
            return
        length = len(program)
        sources.setdefault((pid, length), set()).add(where)
        if length < best[pid][0]:
            best[pid] = (length, program, where)

    root = Path(args.dir)
    files = sorted(p for p in root.rglob('*')
                   if p.is_file() and p.suffix.lower() in ('.csv', '.json', '.jsonl'))
    for path in files:
        name = str(path.relative_to(root))
        try:
            if path.suffix.lower() == '.csv':
                with path.open(encoding='utf-8', newline='') as stream:
                    for row in csv.DictReader(stream):
                        pid = row.get('id')
                        if pid in pids:
                            for key, program in programs_in_row(row):
                                offer(pid, f'{name}:{key}', program)
            else:
                text = path.read_text(encoding='utf8')
                lines = text.splitlines() if path.suffix.lower() == '.jsonl' else [text]
                for line in lines:
                    line = line.strip()
                    if not line.startswith(('{', '[')):
                        continue
                    try:
                        node = json.loads(line)
                    except ValueError:
                        continue
                    for pid, where, program in programs_in_json(node, pids):
                        for target in pids if pid is None or pid not in pids else [pid]:
                            offer(target, f'{name}:{where}', program)
        except Exception as exc:
            print(f'{name}: unreadable ({type(exc).__name__}: {str(exc)[:80]})', flush=True)

    print('valid programs found (pid, length, distinct sources):')
    for (pid, length), where in sorted(sources.items()):
        print(f'  {pid} len {length} x{len(where)}  e.g. {sorted(where)[0]}')
    print('\nsummary')
    for pid, (length, program, source) in sorted(best.items()):
        if program is None:
            print(f'  {pid}: nothing shorter than ours ({length})')
        else:
            print(f'  {pid}: {len(base[pid])} -> {length} from {source}')
            out = ROOT / 'solutions' / f'{pid}.public.json'
            out.write_text(json.dumps(program, separators=(',', ':')), encoding='utf8')
            print(f'  saved {out}')


if __name__ == '__main__':
    main()
