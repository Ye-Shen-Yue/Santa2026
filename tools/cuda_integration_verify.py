"""Verify build/cuda_rebuild.dll against the CPU reference on all 256 contexts in
data/horner_contexts.txt (32 contexts per batch), validate every GPU witness with
Python exact big-integer arithmetic, and test repeated/dual-stream consistency.

Usage:
  python tools/cuda_integration_verify.py [--force-build] [--repeat 3]
"""
import argparse
import collections
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cuda_integration_common as C  # noqa: E402

CHUNK = 32


def write_chunk(ctxs, path):
    lines = []
    for c in ctxs:
        lines.append(f"C {c['T']} {c['L']} {c['m']} {c['width']} {len(c['vvals'])}")
        lines.append(' '.join(map(str, c['leaves'])))
        lines.append(' '.join(map(str, c['vvals'])))
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf8')


def run_cpu_ref(chunk_path, out_path):
    cmd = [str(C.CPU_REF_EXE), '--cpu-ref', '--contexts', str(chunk_path), '--out', str(out_path)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf8',
                       errors='replace', timeout=600)
    if p.returncode != 0:
        raise RuntimeError(f'cpu-ref failed: {p.stderr[:500]}')
    return C.parse_cpu_ref(out_path)


def sig3(rec):
    ctx, y, z, a, b, _pi, _pj = rec
    return (ctx, y, z, a, b)


def sig4(rec):
    ctx, y, z, s, a, b, c, _pi, _pj = rec
    return (ctx, y, z, s, a, b, c)


def validate_gpu_candidates(ctxs, h3, h4):
    invalid = 0
    checked3 = 0
    checked4 = 0
    examples = []
    for rec in h3:
        ci, y, z, a, b, pi, pj = rec
        c = ctxs[ci]
        ok = (0 <= a < c['width'] and 0 <= b < c['m']
              and 0 <= pi < c['m'] and 0 <= pj < c['m'] and pi >= pj
              and y not in c['vset'] and z not in c['vset']
              and 1 <= y <= c['L'] and 1 <= z <= c['L']
              and z in C.F(c['leaves'][pi], c['leaves'][pj], c['L'])
              and y in C.F(z, c['leaves'][b], c['L'])
              and c['T'] in C.F(y, c['leaves'][a], c['L']))
        checked3 += 1
        if not ok:
            invalid += 1
            if len(examples) < 5:
                examples.append(('H3', rec))
    for rec in h4:
        ci, y, z, s, a, b, cc, pi, pj = rec
        c = ctxs[ci]
        ok = (0 <= a < c['width'] and 0 <= b < c['m'] and 0 <= cc < c['m']
              and 0 <= pi < c['m'] and 0 <= pj < c['m'] and pi >= pj
              and y not in c['vset'] and z not in c['vset'] and s not in c['vset']
              and 1 <= y <= c['L'] and 1 <= z <= c['L'] and 1 <= s <= c['L']
              and s in C.F(c['leaves'][pi], c['leaves'][pj], c['L'])
              and z in C.F(s, c['leaves'][cc], c['L'])
              and y in C.F(z, c['leaves'][b], c['L'])
              and c['T'] in C.F(y, c['leaves'][a], c['L']))
        checked4 += 1
        if not ok:
            invalid += 1
            if len(examples) < 5:
                examples.append(('H4', rec))
    return checked3, checked4, invalid, examples


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force-build', action='store_true')
    ap.add_argument('--repeat', type=int, default=3)
    args = ap.parse_args()

    C.compile_dll(force=args.force_build)
    C.compile_cpu_ref(force=args.force_build)
    print(f'DLL: {C.DLL_PATH} ({C.DLL_PATH.stat().st_size} bytes)')

    ctxs = C.load_contexts(C.DATA / 'horner_contexts.txt')
    print(f'loaded contexts={len(ctxs)} m=[{min(c["m"] for c in ctxs)},{max(c["m"] for c in ctxs)}] '
          f'widths={sorted(set(c["width"] for c in ctxs))}')
    if len(ctxs) != 256:
        raise RuntimeError(f'expected 256 contexts, got {len(ctxs)}')

    dll = C.CudaRebuildDll()
    dll.init(max_batch=CHUNK, num_streams=2)

    tot_cpu3 = tot_cpu4 = tot_gpu3 = tot_gpu4 = 0
    tot_miss = tot_extra = tot_multidiff = 0
    checked3 = checked4 = invalid = 0
    max_kernel_ms = 0.0
    overflow_bad = 0
    chunk_refs = []
    examples = []

    try:
        for ci0 in range(0, len(ctxs), CHUNK):
            chunk = ctxs[ci0:ci0 + CHUNK]
            cpath = C.BUILD / 'cuda_integration_chunk.txt'
            write_chunk(chunk, cpath)
            cpu_h3, cpu_h4 = run_cpu_ref(cpath, C.BUILD / 'cuda_integration_cpu_ref_out.txt')
            gap = dll.run_batch(chunk, wait_ms=-1)
            if gap['ov3'] or gap['ov4'] or gap['yov']:
                overflow_bad += 1
            max_kernel_ms = max(max_kernel_ms, gap['kernel_ms'])
            g_h3, g_h4 = gap['h3'], gap['h4']

            cs3 = collections.Counter(map(sig3, cpu_h3))
            cs4 = collections.Counter(map(sig4, cpu_h4))
            gs3 = collections.Counter(map(sig3, g_h3))
            gs4 = collections.Counter(map(sig4, g_h4))
            s3m, s3e = set(cs3) - set(gs3), set(gs3) - set(cs3)
            s4m, s4e = set(cs4) - set(gs4), set(gs4) - set(cs4)
            tot_miss += len(s3m) + len(s4m)
            tot_extra += len(s3e) + len(s4e)
            md3 = sum((cs3 - gs3).values()) + sum((gs3 - cs3).values())
            md4 = sum((cs4 - gs4).values()) + sum((gs4 - cs4).values())
            tot_multidiff += md3 + md4
            if (s3m or s3e or s4m or s4e) and len(examples) < 5:
                for tag, s in [('miss3', s3m), ('extra3', s3e), ('miss4', s4m), ('extra4', s4e)]:
                    if s and len(examples) < 5:
                        examples.append((f'chunk{ci0}:{tag}', list(s)[:2]))
            if md3 or md4:
                print(f'chunk {ci0}: multiset diff H3={md3} H4={md4}')

            c3, c4, bad, ex = validate_gpu_candidates(chunk, g_h3, g_h4)
            checked3 += c3
            checked4 += c4
            invalid += bad
            if ex and len(examples) < 5:
                examples.extend(ex[:5 - len(examples)])
            tot_cpu3 += len(cpu_h3); tot_cpu4 += len(cpu_h4)
            tot_gpu3 += len(g_h3); tot_gpu4 += len(g_h4)
            chunk_refs.append((cs3, cs4))
            print(f'chunk {ci0:3d}: CPU H3={len(cpu_h3):4d} H4={len(cpu_h4):4d} | '
                  f'GPU H3={len(g_h3):4d} H4={len(g_h4):4d} | miss={len(s3m)+len(s4m)} '
                  f'extra={len(s3e)+len(s4e)} inv={bad} kernel={gap["kernel_ms"]:.3f}ms')

        # Repeated-run consistency on chunk 0 (witness may race, value multiset must not).
        ref3, ref4 = chunk_refs[0]
        repeat_ok = True
        for r in range(args.repeat):
            gap = dll.run_batch(ctxs[:CHUNK], wait_ms=-1)
            gs3 = collections.Counter(map(sig3, gap['h3']))
            gs4 = collections.Counter(map(sig4, gap['h4']))
            if gs3 != ref3 or gs4 != ref4:
                repeat_ok = False
                print(f'repeat {r}: MISMATCH vs CPU ref')
                break
            c3, c4, bad, _ = validate_gpu_candidates(ctxs[:CHUNK], gap['h3'], gap['h4'])
            if bad:
                repeat_ok = False
                invalid += bad

        # Two batches in flight on two streams (chunk0 + chunk1), then poll both.
        dual_ok = True
        b0 = dll.submit(ctxs[:CHUNK])
        b1 = dll.submit(ctxs[CHUNK:2 * CHUNK])
        r0 = dll.poll(b0, -1)
        r1 = dll.poll(b1, -1)
        dll.release(b0)
        dll.release(b1)
        for r, idx in [(r0, 0), (r1, 1)]:
            if collections.Counter(map(sig3, r['h3'])) != chunk_refs[idx][0] or \
               collections.Counter(map(sig4, r['h4'])) != chunk_refs[idx][1]:
                dual_ok = False
                print(f'dual-stream chunk {idx}: MISMATCH')
        if not (r0['ov3'] == r0['ov4'] == r0['yov'] == 0 and r1['ov3'] == r1['ov4'] == r1['yov'] == 0):
            dual_ok = False

        # Concurrent Python submitters (host mutex + 2 streams).
        thread_errs = []
        thread_results = {}

        def worker(ti, chunk_idx):
            try:
                for _ in range(2):
                    g = dll.run_batch(ctxs[chunk_idx * CHUNK:(chunk_idx + 1) * CHUNK], wait_ms=-1)
                    thread_results.setdefault(ti, []).append(
                        (collections.Counter(map(sig3, g['h3'])),
                         collections.Counter(map(sig4, g['h4']))))
            except Exception as e:  # noqa: BLE001
                thread_errs.append(repr(e))

        threads = [threading.Thread(target=worker, args=(0, 0)),
                   threading.Thread(target=worker, args=(1, 1))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        thread_ok = not thread_errs
        for ti, lst in thread_results.items():
            for c3, c4 in lst:
                if c3 != chunk_refs[ti][0] or c4 != chunk_refs[ti][1]:
                    thread_ok = False
        if thread_errs:
            print('thread errors:', thread_errs[:3])
    finally:
        dll.shutdown()

    print(f'CPU ref total: H3={tot_cpu3} H4={tot_cpu4} | GPU total: H3={tot_gpu3} H4={tot_gpu4}')
    print(f'missing_on_gpu={tot_miss} extra_on_gpu={tot_extra} multiset_diff={tot_multidiff}')
    print(f'arithmetic_verified H3={checked3} H4={checked4} invalid={invalid}')
    print(f'overflow_batches={overflow_bad} max_kernel_ms={max_kernel_ms:.3f}')
    print(f'repeat_consistency={repeat_ok} dual_stream_in_flight={dual_ok} thread_test={thread_ok}')
    if examples:
        print('examples:', examples[:5])
    ok = (tot_miss == 0 and tot_extra == 0 and tot_multidiff == 0 and invalid == 0
          and overflow_bad == 0 and max_kernel_ms < 150.0 and repeat_ok and dual_ok and thread_ok)
    print('RESULT:', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
