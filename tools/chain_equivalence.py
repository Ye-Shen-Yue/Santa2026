"""Compare search statistics and programs with a deterministic test clock."""
import argparse
import subprocess

import build
import replay
from bench_rebuild import LAB, ROOT, block


# Replace the steady clock in test binaries only. Each read advances one tick.
CLOCK = '''
static double now() {
    static unsigned long long tick = 0;
    return ++tick / 65536.0;
}
'''

CHECK = r'''
static void checkOperators() {
    ValueSet values;
    values.reset(16384);
    values.reset(1);
    for (u64 i = 0; i < 12000; ++i) assert(values.insert(i));
    for (u64 i = 0; i < 12000; ++i) {
        assert(values.has(i));
        assert(!values.insert(i));
    }
    assert(!values.has(12000));

    Rng random{12345};
    auto check = [](u64 x, u64 a, u64 limit) {
        vector<u64> expected, actual;
        if (x != a) expected.push_back(x > a ? x - a : a - x);
        if (Wide(x) + a <= limit) expected.push_back(x + a);
        if (x > 1 && a > 1 && Wide(x) * a <= limit) expected.push_back(x * a);
        if (x > a && a > 1 && x % a == 0) expected.push_back(x / a);
        if (a > x && x > 1 && a % x == 0) expected.push_back(a / x);
        auto save = [&](u64 v) { actual.push_back(v); };
        Operand(a, limit).apply(x, Divisor(x), limit, save);
        assert(actual == expected);
        actual.clear();
        ops(x, a, limit, save);
        assert(actual == expected);
    };
    for (u64 limit : {1ULL, 2ULL, 1000000000000000000ULL, ~0ULL}) {
        for (int i = 0; i < 50000; ++i) {
            u64 a = 1 + random(limit), x = 1 + random(limit);
            check(x, a, limit);
            u64 factor = 1 + random(min(limit, 65536ULL));
            u64 multiple = factor * (1 + random(limit / factor));
            check(multiple, factor, limit);
            check(factor, multiple, limit);
            check(limit / factor, factor, limit);
        }
    }
}
'''


def compile_test(engine, revision):
    path = f'src/{engine}.cpp'
    if revision:
        body = subprocess.check_output(['git', 'show', f'{revision}:{path}'], encoding='utf8')
    else:
        body = (ROOT / path).read_text(encoding='utf8')
        main = 'int main(int argc, char** argv) {'
        if main not in body:
            raise ValueError('missing test entry point')
        body = body.replace(main, CHECK + main + '\n    checkOperators();')
    prefix = build.source
    source = prefix[:prefix.index('static double now()')] + CLOCK + prefix[prefix.index('struct Rng'):] + body
    exe = LAB / f"{engine}_clock_{'base' if revision else 'new'}.exe"
    flags = ['-x', 'c++', '-std=c++20', '-O2', '-march=znver4', '-Wl,--stack,33554432', '-static']
    subprocess.run([build.CXX, *flags, '-o', str(exe), '-'], input=source.encode(), check=True)
    return exe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='674fc32')
    args = parser.parse_args()
    LAB.mkdir(exist_ok=True)
    cases = replay.puzzles()
    programs = replay.verify(replay.BEST, cases)
    for engine, ticks in [('chain', 4096), ('dual', 128)]:
        binaries = [compile_test(engine, rev) for rev in (args.base, None)]
        for pid in ['scored_0831', 'scored_0120', 'scored_0719']:
            request = f'{ticks / 65536} 4 20\n' + block(pid, cases[pid], programs[pid])
            outputs = [subprocess.check_output([str(exe), '42'], input=request, text=True,
                                               timeout=30) for exe in binaries]
            if outputs[0] != outputs[1]:
                raise ValueError(f'{engine} {pid} output mismatch')
            lines = outputs[1].splitlines()
            program = [[op, *map(int, args)] for op, *args in map(str.split, lines[lines.index('E') + 1:])]
            replay.replay(cases[pid], program)
            print(engine, pid, 'matched', lines[7], flush=True)


if __name__ == '__main__':
    main()
