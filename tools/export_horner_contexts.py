"""T3-1: export 32 real Horner rebuild contexts from rebuild_opt.cpp into
performance_lab/horner_contexts.txt (target, L, leaves, sorted V, width).

Compiles an instrumented copy (dump hook in propose) and feeds several scored
puzzles from best_verified.csv with a small deterministic attempt budget.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / 'build'
sys.path.insert(0, str(ROOT / 'tools'))
import replay  # noqa: E402

spec = importlib.util.spec_from_file_location('bench', LAB / 'bench_rebuild.py')
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

HOOK_GLOBALS = r'''
static FILE* DUMPCTX = nullptr;
static int DUMPN = 0, DUMPLIMIT = 0, DUMPSEEN = 0, DUMPSKIP = 0;
'''

HOOK_PROPOSE = r'''
        if (DUMPCTX && (DUMPSEEN++ > DUMPSKIP) && DUMPN < DUMPLIMIT) {
            int w = (int)std::min<size_t>(leaves.size(), (size_t)effort);
            fprintf(DUMPCTX, "C %llu %llu %zu %d %d\n",
                    (unsigned long long)target, (unsigned long long)L, leaves.size(), w, nal);
            for (u64 v : leaves) fprintf(DUMPCTX, "%llu ", (unsigned long long)v);
            fprintf(DUMPCTX, "\n");
            vector<u64> vv(av, av + nal);
            sort(vv.begin(), vv.end());
            for (u64 v : vv) fprintf(DUMPCTX, "%llu ", (unsigned long long)v);
            fprintf(DUMPCTX, "\n");
            fflush(DUMPCTX);
            ++DUMPN;
        }
'''

HOOK_MAIN = r'''
    if (const char* dp = getenv("REBUILD_DUMP_CONTEXTS")) {
        DUMPCTX = fopen(dp, "w");
        const char* dl = getenv("REBUILD_DUMP_LIMIT");
        DUMPLIMIT = dl ? atoi(dl) : 32;
        const char* ds = getenv("REBUILD_DUMP_SKIP");
        DUMPSKIP = ds ? atoi(ds) : 0;
    }
'''


def make_source():
    src = (ROOT / 'src/rebuild.cpp').read_text(encoding='utf8')
    src = src.replace('#include <bit>\n#include <cstdlib>', '#include <bit>\n#include <cstdio>\n#include <cstdlib>', 1)
    src = src.replace('static long long MAX_ATTEMPTS = 0;', 'static long long MAX_ATTEMPTS = 0;\n' + HOOK_GLOBALS, 1)
    anchor = '        DivMagic dmTarget = makeMagic(target);\n'
    assert anchor in src
    src = src.replace(anchor, anchor + HOOK_PROPOSE, 1)
    anchor2 = '    if (const char* ma = getenv("REBUILD_MAX_ATTEMPTS")) MAX_ATTEMPTS = atoll(ma);\n'
    assert anchor2 in src
    src = src.replace(anchor2, anchor2 + HOOK_MAIN, 1)
    return bench.base_source() + src


def main():
    exe = LAB / 'export_contexts.exe'
    code = make_source()
    cmd = [r'E:\vscode\c\bin\g++.exe', '-x', 'c++', '-std=c++20', '-O2', '-march=znver4',
           '-Wl,--stack,33554432', '-static', '-o', str(exe), '-']
    subprocess.run(cmd, input=code.encode(), check=True)
    print('built', exe)
    cases = replay.puzzles()
    base = replay.verify(replay.BEST, cases)
    old = replay.verify(replay.BASE, cases)
    pids = ['scored_0541']
    blocks = ['8 4 20\n' + bench.block(pid, cases[pid], old[pid]) for pid in pids]
    out = ROOT / 'data/horner_contexts.txt'
    env = dict(os.environ, REBUILD_MAX_ATTEMPTS='400', REBUILD_DUMP_CONTEXTS=str(out), REBUILD_DUMP_LIMIT='256',
               REBUILD_DUMP_SKIP='0')
    p = subprocess.run([str(exe), '424242'], input=''.join(blocks), capture_output=True, text=True, env=env, timeout=300)
    if p.returncode != 0:
        print('exporter rc', p.returncode, p.stderr[:500])
        raise SystemExit(1)
    print(p.stdout[-1500:])
    n = sum(1 for line in out.read_text(encoding='utf8').splitlines() if line.startswith('C '))
    print('contexts written:', n, '->', out)


if __name__ == '__main__':
    main()
