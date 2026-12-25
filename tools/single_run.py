"""Single-puzzle improvement runner for the rebuild/chain/dual engines.

Feeds one puzzle block (seed program taken from a CSV) to an engine, parses the
result, and accepts it only if replay passes and the program is strictly
shorter than the seed. On success writes solutions/<pid>.json.

Usage:
  python tools/single_run.py <pid> --exe build/rebuild.exe --seed 1 \
      --seconds 300 --effort 4 --plateau 20 [--csv data/best_verified.csv]

Exit codes: 0 improved and saved, 1 clean run without improvement, 2 error.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import replay


def block(pid, puzzle, program):
    lines = ['P {} {} {}'.format(pid, len(puzzle['starting_values']), ' '.join(map(str, puzzle['starting_values']))),
             '{} {}'.format(len(puzzle['targets']), ' '.join(map(str, puzzle['targets']))),
             '{} {} {}'.format(puzzle['value_limit'], puzzle['registers'], len(program))]
    lines += ['{} {} {} {}'.format(*step) for step in program]
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pid')
    ap.add_argument('--exe', default='build/rebuild.exe')
    ap.add_argument('--seed', default='1')
    ap.add_argument('--seconds', type=float, default=300.0)
    ap.add_argument('--effort', type=int, default=4)
    ap.add_argument('--plateau', type=int, default=20)
    ap.add_argument('--csv', default='data/best_verified.csv')
    args = ap.parse_args()

    cases = replay.puzzles()
    seed_prog = replay.verify(ROOT / args.csv, cases)[args.pid]
    puzzle = cases[args.pid]
    seed_len = len(seed_prog)

    exe = ROOT / args.exe
    if not exe.exists():
        print(f'ERROR missing engine {exe}')
        return 2
    proc = subprocess.Popen([str(exe), str(args.seed)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
    try:
        proc.stdin.write(f'{args.seconds} {args.effort} {args.plateau}\n' + block(args.pid, puzzle, seed_prog))
        proc.stdin.flush()
        head = proc.stdout.readline().split()
        if not head or head[0] != 'O':
            print('ERROR no result: ' + (proc.stderr.read() if proc.stderr else ''))
            return 2
        stats = {}
        while True:
            line = proc.stdout.readline().split()
            if not line:
                print('ERROR stream ended early')
                return 2
            if line[0] == 'S':
                stats[line[1]] = list(map(int, line[2:]))
            elif line[0] == 'E':
                break
        out = [[f[0], *map(int, f[1:])] for f in
               (proc.stdout.readline().split() for _ in range(int(head[3])))]
    finally:
        try:
            proc.stdin.close()
            proc.kill()
        except Exception:
            pass

    summary = dict(pid=args.pid, engine=Path(args.exe).name, seed=args.seed,
                   seconds=args.seconds, effort=args.effort, plateau=args.plateau,
                   seed_len=seed_len, out_len=int(head[3]), reproduced=head[4] == '1',
                   cpu=float(head[8]), stats=stats)
    if int(head[3]) >= seed_len:
        print('NOGAIN', json.dumps(summary))
        return 1
    try:
        replay.replay(puzzle, out)
    except ValueError as exc:
        print(f'ERROR engine returned invalid program: {exc}')
        return 2
    dest = ROOT / 'solutions' / f'{args.pid}.json'
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, separators=(',', ':')), encoding='utf-8')
    summary['saved'] = str(dest.relative_to(ROOT))
    summary['gain'] = seed_len - int(head[3])
    print('IMPROVED', json.dumps(summary))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
