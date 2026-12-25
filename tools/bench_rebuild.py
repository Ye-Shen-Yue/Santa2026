"""T0-1: P0 hotspot timing + 7-group regression benchmark for rebuild.cpp.

Builds an instrumented copy (performance_lab/rebuild_prof.cpp + triwalk.cpp
prefix, same transforms as build.py) and runs 5 length buckets x 3 puzzles
from submissions/best_verified.csv with fixed seed=42 and fixed per-puzzle
wall time, printing stage time shares and throughput.

Usage:
  python performance_lab/bench_rebuild.py --build
  python performance_lab/bench_rebuild.py --exe performance_lab/rebuild_prof.exe --seconds 10
"""
import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import replay  # noqa: E402

LAB = ROOT / 'build'
BUCKETS = [('<60', 0, 60), ('60-100', 60, 100), ('100-160', 100, 160),
           ('160-220', 160, 220), ('>220', 220, 10 ** 9)]
STAGES = ['dict', 'propose', 'closure', 'schedule', 'pack']


def base_source():
    source = (ROOT / 'src/triwalk.cpp').read_text(encoding='utf8')
    source = source[:source.index('    int mark[MV]')] + '};' + chr(10)
    headers = 'algorithm array cassert chrono cmath cstdint cstring iostream memory queue set stdexcept string vector'
    source = source.replace('#include <bits/stdc++.h>', chr(10).join(f'#include <{h}>' for h in headers.split()))
    start = source.index('static bool CPU_CLOCK')
    stop = source.index('struct Rng')
    source = source[:start] + '''static double now() {
    return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count();
}
''' + source[stop:]
    source = source.replace('MV = 512', 'MV = 1024').replace('MT = 1 << 14', 'MT = 1 << 15')
    source = source.replace('rebuildPairs(); zeroed.clear();', 'zeroed.clear();')
    source = source.replace('void delFull(int s) { pairs<false>(val[s]); delLight(s); }', 'void delFull(int s) { delLight(s); }')
    source = source.replace('pairs<false>(val[s]); delLight(s);', 'delLight(s);')
    return source


def build(src_path, out_path, cxx=None, flags=None):
    code = base_source() + Path(src_path).read_text(encoding='utf8')
    cmd = [cxx or 'g++', '-x', 'c++'] + list(flags or ['-std=c++17', '-O3', '-march=native']) + [
        '-Wl,--stack,33554432', '-static', '-o', str(out_path), '-']
    t0 = time.time()
    subprocess.run(cmd, input=code.encode(), check=True)
    return time.time() - t0


def pick_puzzles(cases, base, per_bucket=3, seed=42):
    rng = random.Random(seed)
    chosen = []
    for name, lo, hi in BUCKETS:
        pool = sorted((pid, len(p)) for pid, p in base.items() if lo <= len(p) < hi)
        pick = rng.sample(pool, min(per_bucket, len(pool)))
        chosen += [(name, pid, length) for pid, length in pick]
    return chosen


def block(pid, puzzle, program):
    lines = ['P {} {} {}'.format(pid, len(puzzle['starting_values']), ' '.join(map(str, puzzle['starting_values']))),
             '{} {}'.format(len(puzzle['targets']), ' '.join(map(str, puzzle['targets']))),
             '{} {} {}'.format(puzzle['value_limit'], puzzle['registers'], len(program))]
    lines += ['{} {} {} {}'.format(*step) for step in program]
    return '\n'.join(lines) + '\n'


def run_one(exe, pid, puzzle, program, seconds, seed=42, effort=4, plateau=20):
    proc = subprocess.Popen([str(exe), str(seed)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1)
    try:
        proc.stdin.write(f'{seconds} {effort} {plateau}\n' + block(pid, puzzle, program))
        proc.stdin.flush()
        head = proc.stdout.readline().split()
        if not head or head[0] != 'O':
            raise RuntimeError('no result: ' + (proc.stderr.read() if proc.stderr else ''))
        stats, times = {}, {}
        while True:
            line = proc.stdout.readline().split()
            if not line:
                raise RuntimeError('bad format')
            if line[0] == 'S':
                stats[line[1]] = list(map(int, line[2:]))
            elif line[0] == 'T':
                times = {k: float(v) for k, v in (item.split('=') for item in line[1:])}
            elif line[0] == 'E':
                break
            else:
                raise RuntimeError('bad format: ' + ' '.join(line))
        out = [[f[0], *map(int, f[1:])] for f in (proc.stdout.readline().split() for _ in range(int(head[3])))]
        replay.replay(puzzle, out)
        return dict(pid=pid, seed_len=int(head[2]), length=int(head[3]), reproduced=head[4] == '1',
                    initial_len=int(head[5]), packs=int(head[6]), rescues=int(head[7]),
                    cpu=float(head[8]), attempts=sum(s[0] for s in stats.values()),
                    stats=stats, times=times)
    finally:
        try:
            proc.stdin.close()
            proc.kill()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--src', default=str(LAB / 'rebuild_prof.cpp'))
    ap.add_argument('--exe', default=str(LAB / 'rebuild_prof.exe'))
    ap.add_argument('--cxx', default='g++')
    ap.add_argument('--flags', default='')
    ap.add_argument('--seconds', type=float, default=10.0)
    ap.add_argument('--threads', type=int, default=1)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--effort', type=int, default=4)
    ap.add_argument('--plateau', type=int, default=20)
    ap.add_argument('--out', default='')
    args = ap.parse_args()

    if args.build:
        flags = args.flags.split() if args.flags else ['-std=c++17', '-O3', '-march=native']
        dt = build(args.src, args.exe, args.cxx, flags)
        print(f'built {args.exe} in {dt:.1f}s')

    cases = replay.puzzles()
    base = replay.verify(replay.BEST, cases)
    chosen = pick_puzzles(cases, base)
    print('bench puzzles (seed=%d, seconds=%.1f, effort=%d, plateau=%d):' % (args.seed, args.seconds, args.effort, args.plateau))
    for b, pid, ln in chosen:
        print(f'  {b:8s} {pid} len={ln}')

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
        results = list(ex.map(lambda item: run_one(args.exe, item[1], cases[item[1]], base[item[1]],
                                                   args.seconds, args.seed, args.effort, args.plateau), chosen))
    wall = time.time() - t0
    for (b, pid, ln), r in zip(chosen, results):
        r['bucket'] = b
        r['base_len'] = ln

    print('\n%-8s %-14s %5s %5s %7s %7s %8s %8s' % ('bucket', 'pid', 'base', 'best', 'repro', 'cpu_s', 'attempts', 'att/s'))
    for r in results:
        att = r['attempts'] / max(1e-9, r['cpu'])
        print('%-8s %-14s %5d %5d %7s %7.2f %8d %8.0f' % (
            r['bucket'], r['pid'], r['base_len'], r['length'], r['reproduced'], r['cpu'], r['attempts'], att))

    sumt = {k: sum(r['times'].get(k, 0.0) for r in results) for k in
            ('dict', 'propose', 'horner', 'split', 'closure', 'schedule', 'pack', 'total')}
    other = max(0.0, sumt['total'] - sum(sumt[k] for k in STAGES))
    total = sumt['total'] or 1e-9
    print('\nStage time shares (all 15 puzzles, sum of per-puzzle total = %.2fs, bench wall = %.1fs):' % (total, wall))
    print('%-22s %10s %8s' % ('stage', 'seconds', 'share'))
    for k in ('dict', 'propose', 'closure', 'schedule', 'pack'):
        print('%-22s %10.3f %7.2f%%' % (k, sumt[k], 100 * sumt[k] / total))
    print('%-22s %10.3f %7.2f%%' % ('  - propose.horner', sumt['horner'], 100 * sumt['horner'] / total))
    print('%-22s %10.3f %7.2f%%' % ('  - propose.split', sumt['split'], 100 * sumt['split'] / total))
    print('%-22s %10.3f %7.2f%%' % ('other (load/sched/..)', other, 100 * other / total))
    check = 100 * (sumt['dict'] + sumt['propose'] + sumt['closure'] + sumt['schedule'] + sumt['pack'] + other) / total
    print('%-22s %10.3f %7.2f%%  (sum check ~100%%)' % ('total accounted', total, check))
    attempts = sum(r['attempts'] for r in results)
    cpus = sum(r['cpu'] for r in results)
    print('\nthroughput: attempts=%d cpu=%.2fs attempts/cpu_s=%.1f improved=%d cuts=%d' % (
        attempts, cpus, attempts / max(1e-9, cpus), sum(r['length'] < r['base_len'] for r in results), sum(r['base_len'] - r['length'] for r in results)))
    if args.out:
        Path(args.out).write_text(json.dumps(dict(args=vars(args), results=results, stage=sumt, other=other), indent=1), encoding='utf8')
        print('wrote', args.out)


if __name__ == '__main__':
    main()
