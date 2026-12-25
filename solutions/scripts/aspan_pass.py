"""Driver: run the public elf_tools pass pipeline on our two puzzles.

Puzzle spec is adapted from tools/replay.py format to the elf_tools dict format.
Every accepted program is re-verified with tools/replay.replay before saving.

Usage: python -I build/aspan_pass.py <pid>
"""
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / 'build' / 'web' / 'aspan_tools' / 'elf_tools'
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT / 'tools'))
import replay as R  # noqa: E402
import resynth, jointcut, dagpass, suffix  # noqa: E402


def spec(pid):
    raw = R.puzzles()[pid]
    return dict(start=raw['starting_values'], targets=raw['targets'],
                limit=raw['value_limit'], regs=raw['registers'])


def main():
    pid = sys.argv[1]
    p = spec(pid)
    best = R.verify(ROOT / 'data' / 'best_verified.csv')
    prog = best[pid]
    raw = R.puzzles()[pid]
    base_len = len(prog)
    print(f'{pid}: start len {base_len}', flush=True)
    passes = [
        ('resynth3', lambda q: resynth.improve(p, q, 3)),
        ('deep4', lambda q: resynth.improve_deep(p, q)),
        ('dag4', lambda q: dagpass.improve_dag(p, q)),
        ('move', lambda q: (lambda f: f)(resynth.improve_all(p, q))),
        ('joint', lambda q: jointcut.improve_joint(p, q)),
        ('suffix', lambda q: suffix.improve_suffix(p, q)),
        ('pos5', lambda q: dagpass.improve_pos(p, q)),
        ('dag5', lambda q: dagpass.improve_dag5(p, q)),
    ]
    for name, fn in passes:
        t0 = time.time()
        try:
            new = fn(prog)
        except Exception as exc:
            print(f'  pass {name}: EXC {type(exc).__name__}: {exc}', flush=True)
            continue
        if new is None or len(new) >= len(prog):
            print(f'  pass {name}: no change ({time.time()-t0:.1f}s)', flush=True)
            continue
        # accept only what exact replay confirms
        R.replay(raw, new)
        assert len(new) < len(prog)
        print(f'  pass {name}: {len(prog)} -> {len(new)}  ({time.time()-t0:.1f}s) VERIFIED', flush=True)
        prog = new
    out_dir = ROOT / 'solutions'
    out_dir.mkdir(exist_ok=True)
    if len(prog) < base_len:
        out = out_dir / f'{pid}.json'
        out.write_text(json.dumps(prog, separators=(',', ':')), encoding='utf8')
        print(f'{pid}: IMPROVED {base_len} -> {len(prog)}, saved {out}', flush=True)
    else:
        print(f'{pid}: no improvement found by pass pipeline (len {base_len})', flush=True)


if __name__ == '__main__':
    main()
