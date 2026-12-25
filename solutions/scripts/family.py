"""Family analysis: factorization and cross-target relations.

For each target: small-prime factorization.
Cross relations: t_i = a*t_j + b (|a| <= 64, |b| <= 2^40), t_i = t_j +/- t_k,
t_i = t_j * s (s in starts/helpers of the current program).

Usage: python -I build/family.py <pid>
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import replay as R


def small_factors(x, primes):
    fs = {}
    for p in primes:
        while x % p == 0:
            fs[p] = fs.get(p, 0) + 1
            x //= p
    return fs, x


def analyze(pid):
    cases = R.puzzles()
    puzzle = cases[pid]
    targets = sorted(set(puzzle['targets']))
    starts = puzzle['starting_values']
    best = R.verify(ROOT / 'data' / 'best_verified.csv', cases)
    prog = best[pid]
    regs = starts + [None] * (48 - len(starts))
    helpers = set()
    for ins in prog:
        op, i, j, d = ins
        a, b = regs[i], regs[j]
        v = {'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b, '/': lambda: a // b}[op]()
        regs[d] = v
        helpers.add(v)
    helpers -= set(targets)

    primes = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97, 101, 103, 107, 109, 113]
    print(f'== {pid}: {len(targets)} targets, {len(helpers)} helper values')
    for t in targets:
        fs, cof = small_factors(t, primes)
        # relations to other targets
        rels = []
        for u in targets:
            if u == t:
                continue
            d = t - u
            if abs(d) < 10 ** 7:
                rels.append(f'{u:+d}')
            for a in range(2, 65):
                if (t - a * u) != 0 and abs(t - a * u) < 10 ** 6:
                    rels.append(f'{a}*{u}{t - a*u:+d}')
                if a * u - t != 0 and abs(a * u - t) < 10 ** 6 and a * u > t:
                    rels.append(f'{a}*{u}-{a*u-t}')
                if t % a == 0 and t // a == u:
                    rels.append(f'{u}*{a}')
        # relation via small helper s: t = s*x exact (x maybe helper/target)
        mult = []
        for s in sorted(helpers):
            if 1 < s < 10 ** 5 and t % s == 0:
                q = t // s
                if q in helpers or q in set(targets):
                    mult.append(f'{s} * {q}')
        print(f'{t:>20}  {" * ".join(f"{p}^{e}" for p, e in fs.items()) + (f" * {cof}" if cof > 1 else "") or "1"}'
              f'   rels: {rels[:6]}  mult: {mult[:4]}')


if __name__ == '__main__':
    analyze(sys.argv[1])
