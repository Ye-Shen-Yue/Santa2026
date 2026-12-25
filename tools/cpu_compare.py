"""Compare two PROFILE builds on Windows, running each puzzle in a fresh process."""
import argparse
import ctypes
import os
import statistics
import subprocess
from ctypes import wintypes

import bench_rebuild as bench
import replay


def cpu_seconds(process):
    times = [ctypes.c_ulonglong() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(
            wintypes.HANDLE(int(process._handle)), *(ctypes.byref(t) for t in times)):
        raise ctypes.WinError()
    return (times[2].value + times[3].value) / 1e7


def run(exe, pid, puzzle, program, budget, mode):
    env = dict(os.environ, REBUILD_MAX_ATTEMPTS=str(budget))
    for key in ('REBUILD_LEGACY_DICT', 'REBUILD_AUDIT_BASE'):
        env.pop(key, None)
    if mode:
        env[mode] = '1'
    with subprocess.Popen([exe, '42'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, env=env) as proc:
        raw, _ = proc.communicate('10 4 20\n' + bench.block(pid, puzzle, program), timeout=180)
        if proc.returncode:
            raise RuntimeError((exe, pid, proc.returncode))
        cpu = cpu_seconds(proc)
    lines = raw.splitlines()
    if mode == 'REBUILD_AUDIT_BASE':
        audit = [line for line in lines if line.startswith('AUDIT ')]
        print(pid, audit[-1])
        if not audit[-1].endswith(' totalMismatch=0'):
            raise ValueError('pairValue mismatch')
        lines = lines[len(audit):]
    lines[0] = lines[0].rsplit(' ', 1)[0]
    timing = dict(item.split('=') for item in lines.pop(1).split()[1:])
    # tried[0] counts every attempt and counts failed attempts a second time.
    attempts = sum(int(line.split()[2]) for line in lines if line.startswith('S ')) // 2
    steps = [line.split() for line in lines[lines.index('E') + 1:]]
    replay.replay(puzzle, [[op, *map(int, args)] for op, *args in steps])
    return lines, (attempts, cpu, float(timing['horner']), float(timing['split']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executables', nargs='+')
    parser.add_argument('--budget', type=int, default=200)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    puzzles = replay.puzzles()
    programs = replay.verify(replay.BEST, puzzles)
    for pid in ('scored_0719', 'scored_0831', 'scored_0120'):
        case = pid, puzzles[pid], programs[pid], args.budget
        if args.check:
            legacy = [run(exe, *case, 'REBUILD_LEGACY_DICT')[0] for exe in args.executables]
            if any(lines != legacy[0] for lines in legacy):
                raise ValueError(f'{pid} legacy stdout differs')
            audited, _ = run(args.executables[-1], *case, 'REBUILD_AUDIT_BASE')
        reference = None
        samples = {exe: [] for exe in args.executables}
        for i in range(args.repeat):
            for exe in args.executables[::(-1 if i % 2 else 1)]:
                lines, values = run(exe, *case, None)
                if reference is None:
                    reference = lines
                if lines != reference or (args.check and lines != audited):
                    raise ValueError(f'{pid} base stdout differs')
                samples[exe].append(values)
        for exe, rows in samples.items():
            attempts, cpu, horner, split = map(statistics.median, zip(*rows))
            print(pid, exe, f'{attempts=} {cpu=:.5f} att/cpu-s={attempts/cpu:.2f}',
                  f'{horner=:.6f} {split=:.6f}', flush=True)


if __name__ == '__main__':
    main()
