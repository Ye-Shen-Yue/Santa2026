"""Benchmark build/cuda_rebuild.dll: B=1/4/8/16/32, single-stream vs dual-stream,
H2D/D2H/kernel event timings and end-to-end batch throughput on 256 real contexts.

Usage:
  python tools/cuda_integration_bench.py [--force-build] [--contexts 1024]
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cuda_integration_common as C  # noqa: E402

CONTEXT_BYTES = 9024  # sizeof(Context) in src/cuda_rebuild.cu (static ABI internal)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force-build', action='store_true')
    ap.add_argument('--contexts', type=int, default=1024,
                    help='total contexts processed per (streams,B) configuration')
    args = ap.parse_args()

    if args.force_build:
        C.compile_dll(force=True)
    else:
        C.compile_dll()
    ctxs = C.load_contexts(C.DATA / 'horner_contexts.txt')
    if len(ctxs) != 256:
        raise RuntimeError(f'expected 256 contexts, got {len(ctxs)}')

    results = []
    Bs = [1, 4, 8, 16, 32]
    for mode in (1, 2):
        dll = C.CudaRebuildDll()
        dll.init(max_batch=max(Bs), num_streams=mode)
        try:
            # Warm up GPU clocks / CUDA context with a B=32 batch.
            dll.run_batch(ctxs[:32])
            for B in Bs:
                n_batches = max(1, args.contexts // B)
                batches = []
                for bi in range(n_batches):
                    start = (bi * B) % len(ctxs)
                    batch = [ctxs[(start + k) % len(ctxs)] for k in range(B)]
                    batches.append(batch)

                max_warm = dll.run_batch(batches[0])
                t0 = time.perf_counter()
                ids = [dll.submit(b) for b in batches]
                t_submit = time.perf_counter()
                agg = dict(memset_ms=0.0, h2d_ms=0.0, kernel_ms=0.0, d2h_ms=0.0,
                           total_gpu_ms=0.0, e2e_ms=0.0)
                max_kernel = max_warm['kernel_ms']
                edges = 0
                for bid in ids:
                    r = dll.poll(bid, -1)
                    while r is None:
                        r = dll.poll(bid, -1)
                    dll.release(bid)
                    for k in agg:
                        agg[k] += r[k]
                    max_kernel = max(max_kernel, r['kernel_ms'])
                    edges += r['ov3'] + r['ov4'] + r['yov']
                t_end = time.perf_counter()
                wall = t_end - t0
                submit_wall = t_submit - t0
                nctx = n_batches * B
                row = dict(
                    streams=mode, B=B, batches=n_batches, contexts=nctx,
                    wall_ms=wall * 1000.0,
                    submit_ms=submit_wall * 1000.0,
                    contexts_per_s=nctx / wall,
                    batches_per_s=n_batches / wall,
                    ms_per_batch=wall * 1000.0 / n_batches,
                    avg_memset_ms=agg['memset_ms'] / n_batches,
                    avg_h2d_ms=agg['h2d_ms'] / n_batches,
                    avg_kernel_ms=agg['kernel_ms'] / n_batches,
                    avg_d2h_ms=agg['d2h_ms'] / n_batches,
                    avg_total_gpu_ms=agg['total_gpu_ms'] / n_batches,
                    avg_e2e_ms=agg['e2e_ms'] / n_batches,
                    max_kernel_ms=max_kernel,
                    h2d_gbs=(CONTEXT_BYTES * B / 1e9) / max(agg['h2d_ms'] / n_batches / 1000.0, 1e-12),
                    overflow_events=edges,
                )
                results.append(row)
                print(f"streams={mode} B={B:2d} batches={n_batches:4d} wall={row['wall_ms']:8.2f}ms "
                      f"ctx/s={row['contexts_per_s']:9.1f} ms/batch={row['ms_per_batch']:6.3f} "
                      f"memset={row['avg_memset_ms']:.3f} h2d={row['avg_h2d_ms']:.3f} "
                      f"kernel={row['avg_kernel_ms']:.3f} d2h={row['avg_d2h_ms']:.3f} "
                      f"gpu={row['avg_total_gpu_ms']:.3f} maxk={row['max_kernel_ms']:.3f} "
                      f"ov={edges}")
        finally:
            dll.shutdown()

    # Dual vs single speedup summary per B.
    print('\nDual-stream vs single-stream end-to-end (contexts/s):')
    speedups = {}
    for B in Bs:
        r1 = next(r for r in results if r['streams'] == 1 and r['B'] == B)
        r2 = next(r for r in results if r['streams'] == 2 and r['B'] == B)
        sp = r2['contexts_per_s'] / r1['contexts_per_s']
        speedups[str(B)] = sp
        print(f"  B={B:2d}: single={r1['contexts_per_s']:9.1f} dual={r2['contexts_per_s']:9.1f} "
              f"speedup={sp:.2f}x")

    max_k = max(r['max_kernel_ms'] for r in results)
    edge_tot = sum(r['overflow_events'] for r in results)
    ok = max_k < 150.0 and edge_tot == 0
    out = dict(results=results, dual_speedups=speedups, max_kernel_ms=max_k,
               overflow_events=edge_tot, kernel_under_150ms=(max_k < 150.0))
    outpath = C.BUILD / 'cuda_integration_bench.json'
    outpath.write_text(json.dumps(out, indent=2), encoding='utf8')
    print(f"\nmax_kernel_ms={max_k:.3f} (<150ms: {max_k < 150.0}) overflow_events={edge_tot}")
    print('saved:', outpath)
    print('RESULT:', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
