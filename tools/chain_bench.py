"""Save build/{chain,dual}_base.exe before rebuilding to compare versions."""
import argparse
import statistics
import subprocess
import time

import replay
from bench_rebuild import LAB, block


def measure(engine, suffix, pid, puzzle, program, seconds):
    exe = LAB / f'{engine}{suffix}.exe'
    request = f'{seconds} 4 20\n' + block(pid, puzzle, program)
    start = time.perf_counter()
    proc = subprocess.run([str(exe), '42'], input=request, text=True,
                          stdout=subprocess.PIPE, check=True, timeout=10 + 3 * seconds)
    elapsed = time.perf_counter() - start
    lines = iter(proc.stdout.splitlines())
    head = next(lines).split()
    if head[:3] != ['O', pid, str(len(program))]:
        raise ValueError(head)
    stats = {}
    for line in lines:
        if line == 'E':
            break
        tag, name, *counts = line.split()
        if tag != 'S':
            raise ValueError(line)
        stats[name] = list(map(int, counts))
    else:
        raise ValueError('missing E')
    result = [[op, *map(int, args)] for op, *args in map(str.split, lines)]
    if len(result) != int(head[3]):
        raise ValueError('program length mismatch')
    replay.replay(puzzle, result)
    if engine == 'chain':
        windows, valid = stats['windows'][:2]
        candidates = stats['beams'][0]
    else:
        windows, valid, candidates = stats['dual'][:3]
    print(exe.name, pid, f'{elapsed:.3f}s', windows, valid, candidates,
          f'{len(program)}->{len(result)}', flush=True)
    return windows / elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=1)
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--mode', choices=['base', 'new', 'both'], default='both')
    parser.add_argument('ids', nargs='*', default=['scored_0831', 'scored_0120', 'scored_0719'])
    args = parser.parse_args()
    cases = replay.puzzles()
    programs = replay.verify(replay.BEST, cases)
    suffixes = {'base': ['_base'], 'new': [''], 'both': ['_base', '']}[args.mode]
    print('exe puzzle wall windows valid fragments_or_A length')
    for engine in ['chain', 'dual']:
        for pid in args.ids:
            rates = {suffix: [] for suffix in suffixes}
            for trial in range(args.repeat):
                for suffix in (reversed(suffixes) if trial % 2 else suffixes):
                    rates[suffix].append(measure(engine, suffix, pid, cases[pid], programs[pid], args.seconds))
            medians = [statistics.median(samples) for samples in rates.values()]
            print(engine, pid, 'median windows/s', *(round(rate, 2) for rate in medians))


if __name__ == '__main__':
    main()
