"""T1-2 microbenchmark: pack() baseline vs zero-allocation/ready-pool version.

Builds a tiny harness around each rebuild source (baseline rebuild_prof.cpp without
-DPROFILE, optimized rebuild_opt.cpp) that loads one best_verified puzzle, builds
the schedule state once, then times repeated pack() calls on the same DAG.
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / 'build'
sys.path.insert(0, str(ROOT / 'tools'))
import replay  # noqa: E402

spec = importlib.util.spec_from_file_location('bench', LAB / 'bench_rebuild.py')
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

HARNESS = r'''
int main() {
    ios::sync_with_stdio(false);
    Puzzle p;
    double seconds; int effort, plateau;
    if (!(cin >> seconds >> effort >> plateau) || !readPuzzle(cin, p)) return 2;
    auto e = make_unique<Search>(p);
    vector<u64> regs(48);
    copy(p.start.begin(), p.start.end(), regs.begin());
    set<u64> seen(p.start.begin(), p.start.end());
    for (auto step : p.prog) {
        u64 a = regs[step[1]], b = regs[step[2]];
        Wide value = 0;
        switch (step[0]) {
            case '+': value = a + b; break;
            case '-': if (a > b) value = a - b; break;
            case '*': value = Wide(a) * b; break;
            case '/': if (b && a % b == 0) value = a / b; break;
        }
        regs[step[3]] = u64(value);
        if (seen.insert(u64(value)).second) e->bestSet.push_back(u64(value));
    }
    e->loadSet(e->bestSet);
    if (!e->closureOK(-1)) return 3;
    if (!e->initSchedule()) return 4;
    Engine::Sch saved = e->sc;
    int ov = e->overflow(e->P.regs);
    const int REPS = 50;
    double t0 = now();
    int okc = 0; unsigned long long h = 1469598103934665603ULL;
    Program out;
    for (int r = 0; r < REPS; ++r) {
        e->sc = saved;
        out.clear();
        if (e->pack(out)) {
            ++okc;
            for (auto& s : out) for (int k = 0; k < 4; ++k) { h ^= (unsigned long long)(k == 0 ? s[k] : (s[k] + 100)); h *= 1099511628211ULL; }
        }
    }
    double el = now() - t0;
    cout << "PACK reps=" << REPS << " ok=" << okc << " ov=" << ov << " n=" << (int)saved.seq.size()
         << " total_ms=" << el * 1000.0 << " us_per_call=" << el * 1e6 / REPS
         << " hash=" << hex << h << dec << "\n";
    cout.flush();
    return 0;
}
'''


def build_variant(src_path, out_exe, cxx, flags):
    code = bench.base_source() + '#define main rebuild_old_main\n' + Path(src_path).read_text(encoding='utf8') + '\n#undef main\n' + HARNESS
    cmd = [cxx, '-x', 'c++'] + list(flags) + ['-Wl,--stack,33554432', '-static', '-o', str(out_exe), '-']
    import subprocess
    subprocess.run(cmd, input=code.encode(), check=True)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--reps', type=int, default=1)
    args = ap.parse_args()
    if args.build:
        build_variant(LAB / 'rebuild_prof.cpp', LAB / 'pack_base.exe', 'g++',
                      ['-std=c++17', '-O3', '-march=native'])
        build_variant(LAB / 'rebuild_opt.cpp', LAB / 'pack_opt.exe', r'E:\vscode\c\bin\g++.exe',
                      ['-std=c++20', '-O3', '-march=znver4', '-mtune=znver4', '-flto', '-funroll-loops', '-fno-rtti'])
        print('built pack_base.exe / pack_opt.exe')
        return
    import subprocess
    cases = replay.puzzles()
    base = replay.verify(replay.BEST, cases)
    buckets = [(0, 60), (60, 100), (100, 160), (160, 220), (220, 10 ** 9)]
    pids = []
    for lo, hi in buckets:
        xs = [pid for ll, pid in sorted((len(p), pid) for pid, p in base.items()) if lo <= ll < hi]
        pids.append(xs[len(xs) // 2])
    results = []
    for pid in pids:
        inp = '0 4 20\n' + bench.block(pid, cases[pid], base[pid])
        row = {'pid': pid, 'n': len(base[pid])}
        for tag, exe in [('base', LAB / 'pack_base.exe'), ('opt', LAB / 'pack_opt.exe')]:
            p = subprocess.run([str(exe)], input=inp, capture_output=True, text=True, timeout=120)
            if p.returncode != 0:
                row[tag] = {'rc': p.returncode, 'err': p.stderr[:200]}
                continue
            f = dict(kv.split('=') for kv in p.stdout.split()[1:])
            def conv(k, v):
                if k == 'hash':
                    return v
                try:
                    return int(v)
                except ValueError:
                    return float(v)
            row[tag] = {k: conv(k, v) for k, v in f.items()}
        if 'base' in row and 'opt' in row and 'us_per_call' in row['base'] and 'us_per_call' in row['opt']:
            row['same'] = row['base']['hash'] == row['opt']['hash']
            row['speedup'] = row['base']['us_per_call'] / row['opt']['us_per_call']
        results.append(row)
        print(json.dumps(row, ensure_ascii=False))
    ok = [r for r in results if r.get('same')]
    if ok:
        tb = sum(r['base']['us_per_call'] for r in ok)
        to = sum(r['opt']['us_per_call'] for r in ok)
        print(f'same_outputs={len(ok)}/{len(results)}  base_total_us={tb:.1f}  opt_total_us={to:.1f}  speedup={tb / to:.2f}x')


if __name__ == '__main__':
    main()
