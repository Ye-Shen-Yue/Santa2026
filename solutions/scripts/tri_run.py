"""triwalk standalone runner.

Usage: python -I build/tri_run.py <pid> <seconds> <seed> <out.jsonl> [extra args...]
Feeds the current best program to build/triwalk.exe, parses stderr for the
'pid old -> new' summary and stdout for R blocks, verifies any shorter program
with replay, and appends improvements to out.jsonl.
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay  # noqa: E402
from one_run import block  # noqa: E402


def main():
    pid, seconds, seed, out_csv = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
    extra = sys.argv[5:]
    cases = replay.puzzles()
    puzzle = cases[pid]
    best = replay.verify(ROOT / 'data' / 'best_verified.csv', cases)
    program = best[pid]
    cmd = [str(ROOT / 'build' / 'triwalk.exe'), '--time', seconds, '--seed', seed, '--verbose'] + extra
    t0 = time.time()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1)
    try:
        proc.stdin.write(block(pid, puzzle, program))
        proc.stdin.close()
        out_lines = []
        summary = ''
        for line in proc.stdout:
            out_lines.append(line.rstrip('\n'))
        stderr = proc.stderr.read()
        for line in stderr.splitlines():
            if line.strip().startswith(pid):
                summary = line.strip()
        print(f'{pid}: {summary or "no summary"} wall={time.time()-t0:.1f}s', flush=True)
        # collect R (shorter) and V (equal-length variant) blocks
        blocks = []
        i = 0
        while i < len(out_lines):
            if out_lines[i][:2] in ('R ', 'V '):
                n = int(out_lines[i].split()[3])
                blocks.append((out_lines[i][0], out_lines[i].split()[1], n, out_lines[i + 1:n + 1]))
                i += n + 1
            else:
                i += 1
        import json as J
        for kind, bpid, new_len, body in blocks:
            prog2 = [[ln.split()[0], *map(int, ln.split()[1:])] for ln in body]
            replay.replay(puzzle, prog2)
            assert len(prog2) == new_len
            if new_len < len(program):
                with Path(out_csv).open('a', encoding='utf8') as fh:
                    fh.write('{"pid":"%s","base_len":%d,"len":%d,"seed":"%s","engine":"triwalk","program":%s}\n' % (
                        pid, len(program), new_len, seed, J.dumps(prog2, separators=(',', ':'))))
                print('IMPROVED', pid, len(program), '->', new_len, flush=True)
            elif kind == 'V':
                vdir = ROOT / 'build' / 'variants'
                vdir.mkdir(exist_ok=True)
                vp = vdir / f'{pid}.{seed}.json'
                vp.write_text(J.dumps(prog2, separators=(',', ':')), encoding='utf8')
                print('VARIANT', vp, flush=True)
    finally:
        try:
            proc.kill()
        except Exception:
            pass


if __name__ == '__main__':
    main()
