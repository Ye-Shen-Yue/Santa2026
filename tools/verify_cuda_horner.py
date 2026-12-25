"""T3-1 verification: compare cuda_horner GPU candidates with host CPU reference
on 32 real exported rebuild contexts, and validate every GPU candidate's
arithmetic recipe exactly with Python big integers.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / 'build'
EXE = LAB / 'cuda_horner.exe'
CTX = ROOT / 'data/horner_contexts.txt'
CPU_OUT = LAB / 'cpu_ref_out.txt'
GPU_OUT = LAB / 'cuda_horner_out.txt'


def load_contexts(path):
    toks = Path(path).read_text(encoding='utf8').split()
    ctxs = []
    i = 0
    while i < len(toks):
        if toks[i] != 'C':
            i += 1
            continue
        T = int(toks[i + 1]); L = int(toks[i + 2]); m = int(toks[i + 3]); width = int(toks[i + 4]); vcnt = int(toks[i + 5])
        i += 6
        leaves = list(map(int, toks[i:i + m])); i += m
        vvals = sorted(map(int, toks[i:i + vcnt])); i += vcnt
        ctxs.append(dict(T=T, L=L, m=m, width=width, leaves=leaves, vset=set(vvals)))
    return ctxs


def F(u, v, L):
    out = []
    if u != v:
        out.append(abs(u - v))
    s = u + v
    if s <= L:
        out.append(s)
    if u > 1 and v > 1 and u * v <= L:
        out.append(u * v)
    if u > v and v > 1 and u % v == 0:
        out.append(u // v)
    if v > u and u > 1 and v % u == 0:
        out.append(v // u)
    return out


def parse_lines(path):
    h3, h4 = set(), set()
    counts = {}
    for line in Path(path).read_text(encoding='utf8').splitlines():
        if not line.strip():
            continue
        f = line.split()
        if f[0] == 'H3':
            vals = tuple(map(int, f[1:]))
            h3.add(vals)
            counts['H3:' + f[1]] = counts.get('H3:' + f[1], 0) + 1
        elif f[0] == 'H4':
            vals = tuple(map(int, f[1:]))
            h4.add(vals)
            counts['H4:' + f[1]] = counts.get('H4:' + f[1], 0) + 1
    return h3, h4


def main():
    ctxs = load_contexts(CTX)
    print('contexts:', len(ctxs), 'widths:', sorted(set(c['width'] for c in ctxs)), 'm range:', min(c['m'] for c in ctxs), max(c['m'] for c in ctxs))
    CH = 32
    tot_c3 = tot_c4 = tot_g3 = tot_g4 = 0
    tot_miss = tot_extra = bad = checked3 = checked4 = 0
    # read raw context records to split chunks preserving original text
    raw = Path(CTX).read_text(encoding='utf8').splitlines()
    recs = [raw[i] + '\n' + raw[i + 1] + '\n' + raw[i + 2] + '\n' for i in range(0, len(raw), 3) if raw[i].startswith('C ')]
    for ci0 in range(0, len(recs), CH):
        chunk = recs[ci0:ci0 + CH]
        cpath = LAB / 'horner_contexts_chunk.txt'
        cpath.write_text(''.join(chunk), encoding='utf8')
        cctxs = ctxs[ci0:ci0 + CH]
        p = subprocess.run([str(EXE), '--cpu-ref', '--contexts', str(cpath), '--out', str(CPU_OUT)], capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            print('cpu-ref failed', p.stderr[:300]); sys.exit(1)
        p = subprocess.run([str(EXE), '--contexts', str(cpath), '--out', str(GPU_OUT), '--iters', '1'], capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            print('gpu failed', p.stderr[:300]); sys.exit(1)
        c3, c4 = parse_lines(CPU_OUT)
        g3, g4 = parse_lines(GPU_OUT)
        def sig3(s): return set(x[:5] for x in s)
        def sig4(s): return set(x[:7] for x in s)
        miss3, extra3 = sig3(c3) - sig3(g3), sig3(g3) - sig3(c3)
        miss4, extra4 = sig4(c4) - sig4(g4), sig4(g4) - sig4(c4)
        tot_miss += len(miss3) + len(miss4); tot_extra += len(extra3) + len(extra4)
        tot_c3 += len(c3); tot_c4 += len(c4); tot_g3 += len(g3); tot_g4 += len(g4)
        for tag, s in [('miss3', miss3), ('extra3', extra3), ('miss4', miss4), ('extra4', extra4)]:
            if s and (len(s) + len(extra4)) < 50:
                print('  chunk', ci0, tag, 'sample', list(s)[:2])
        for rec in g3:
            ci, y, z, a, b, pi, pj = rec
            C = cctxs[ci]
            ok = (0 <= a < C['width'] and 0 <= b < C['m'] and 0 <= pi < C['m'] and 0 <= pj < C['m']
                  and pi >= pj and y not in C['vset'] and z not in C['vset'] and 1 <= y <= C['L'] and 1 <= z <= C['L']
                  and z in F(C['leaves'][pi], C['leaves'][pj], C['L'])
                  and y in F(z, C['leaves'][b], C['L'])
                  and C['T'] in F(y, C['leaves'][a], C['L']))
            checked3 += 1
            if not ok:
                bad += 1
                if bad <= 5: print('BAD H3', rec)
        for rec in g4:
            ci, y, z, s, a, b, c, pi, pj = rec
            C = cctxs[ci]
            ok = (0 <= a < C['width'] and 0 <= b < C['m'] and 0 <= c < C['m'] and 0 <= pi < C['m'] and 0 <= pj < C['m']
                  and pi >= pj and y not in C['vset'] and z not in C['vset'] and s not in C['vset']
                  and 1 <= y <= C['L'] and 1 <= z <= C['L'] and 1 <= s <= C['L']
                  and s in F(C['leaves'][pi], C['leaves'][pj], C['L'])
                  and z in F(s, C['leaves'][c], C['L'])
                  and y in F(z, C['leaves'][b], C['L'])
                  and C['T'] in F(y, C['leaves'][a], C['L']))
            checked4 += 1
            if not ok:
                bad += 1
                if bad <= 5: print('BAD H4', rec)
    print(f'CPU ref total: H3={tot_c3} H4={tot_c4} | GPU total: H3={tot_g3} H4={tot_g4}')
    print(f'missing_on_gpu={tot_miss} extra_on_gpu={tot_extra}')
    print(f'arithmetic_verified GPU H3={checked3} H4={checked4} invalid={bad}')
    ok = (tot_miss == 0 and tot_extra == 0 and bad == 0)
    print('RESULT:', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
