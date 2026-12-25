# Per-puzzle search record — solve/f (scored_0497, scored_0269)

Scope: only `scored_0497` and `scored_0269`. Baseline = `data/best_verified.csv`
(total 123790, replay-verified 2026-12-25). Published minima come from length lists;
neither source publishes programs (see "Public sources").

## Result

| puzzle | before | after | published min | reached |
| --- | ---: | ---: | ---: | --- |
| scored_0497 | 158 | 158 (unchanged) | 156 (pawekonrad) | no |
| scored_0269 | 256 | 256 (unchanged) | 255 (liuzewen123) | no |

No strictly shorter program was found, so no `solutions/<pid>.json` was written and
`data/` is untouched. Local search was stopped on request before the last runs ended.

## What the programs look like

- On both puzzles the program length equals the number of distinct non-start values
  (158 and 256): every instruction computes a new value, nothing is recomputed.
  Shortening therefore needs a different value set, not a better register schedule.
- `fusion.py` (can a multi-step subtree be replaced by one op on values available before
  the subtree starts) and `slack.py` (same for two ops): no candidate with positive
  savings on either puzzle. The only hits were chain heads whose intermediates are used
  elsewhere, so they save nothing.
- `scored_0269` is an independent family: 32 targets near 1.3e17..9.7e17 with no
  relations to each other, 224 helpers. `scored_0497` is mixed: 30 targets with a few
  linear relations (e.g. 620512010 = 5*124102443 - 205, 4095378215 = 33*124102443 - 2404).

## Runs (wall time, single-threaded engines)

"no verdict" means the run was stopped before the engine printed its final line;
it is not evidence either way. `one_run.py` records an improvement only at completion.

| engine | puzzle | seed / parameters | time | outcome |
| --- | --- | --- | ---: | --- |
| rebuild.exe | scored_0497 | 420001, effort 4, plateau 20 | 30 min | no verdict (background time limit) |
| rebuild.exe | scored_0269 | 420002, effort 4, plateau 20 | 30 min | no verdict (background time limit) |
| rebuild.exe | scored_0497 | 777001, effort 4, plateau 20 | 8 min | no verdict (stopped to free the slot) |
| rebuild.exe | scored_0269 | 777002, effort 4, plateau 20 | 8 min | no verdict (stopped to free the slot) |
| triwalk.exe | scored_0497 | 555001, defaults (no `--rb`, no `--deep`) | 39.5 min | no verdict (stopped, see note) |
| triwalk.exe | scored_0497 | 999, defaults, 20 s smoke test | 20 s | 158 -> 158 |
| dual.exe | scored_0269 | 555002 | 40 min (cpu 2400.2 s) | 256 -> 256, no improvement; weak evidence, see below |
| triwalk.exe | scored_0497 | 31337, `--rb 0.15 --deep 0.2`, 60 s smoke test | 60 s | 158 -> 158; rb 33587 tried / 1034 hit / 45 net-shorter, deep 623 / 51 hit |
| triwalk.exe | scored_0497 | 666001, `--rb 0.15 --deep 0.2 --cycles 2` | 8.7 min | no verdict (stopped on request) |
| triwalk.exe | scored_0269 | 666002, `--rb 0.15 --deep 0.2 --cycles 2` | 44 s | no verdict (slot given to chain.exe) |
| chain.exe | scored_0269 | 666003 | 7.9 min | no verdict (stopped on request) |

Engine time in total: about 2 h 53 min. Not run at all: chain.exe and dual.exe on
scored_0497.

Note on triwalk defaults: the command line sets `--rb 0` and `--deep 0` unless given,
so a plain `triwalk.exe` run never executes `rebuildMove()` (the move that re-derives a
removed value from one or two new values, plus the product near-miss deep search).
The 39.5 min default run on scored_0497 was plain swap annealing for that reason.

Note on the dual.exe run: it reported `reproduced=0`, i.e. it could not schedule the
seed value set into 48 registers at equal length within its own budget, and its
counter sum was 88798 (windows + net-short combos + plateau moves + closure failures).
Its negative result should not be read as coverage of the dual-root neighbourhood.

## Public pass pipeline and public sources

- `aspan_pass.py` runs the eight passes of the public `elf_tools` from the
  asteriospanoras dataset (resynth <=3, deep4 meet-in-the-middle, dag4, cone move,
  jointcut, suffix replan, position sweep with depth 5, dag5), each accepted only when
  the whole program replays shorter: scored_0497 170 s, scored_0269 636 s, no change.
- pawekonrad publishes lengths only (`pawekonrad_lengths.csv`, total 124305):
  scored_0497 = 156 confirmed, scored_0269 = 258 (worse than ours).
- liuzewen123: no public notebook, dataset, discussion or repository found.
- Per-puzzle programs downloaded and replay-verified: asteriospanoras (162 / 258),
  konbu17 (171 / 276), suyongan (162 / 259) for scored_0497 / scored_0269. None is shorter.
- Not scanned: the Acceleratorer repository publishes summaries only (frontier 124111 on
  2026-12-22, no per-puzzle CSV), and the rosswade, b05204047elias and prvsiyan datasets
  (totals 128k-138k).

## Process budget

Two engine slots were kept, with one exception: the analyzer and pass-pipeline runs were
a third process of this worktree on top of the two engines for roughly 15-20 minutes in
aggregate. That exceeds the agreed limit of two processes.

## Scripts

All in `solutions/scripts/`, run from the repository root. They need the engines built
under `build/` (`python tools/build.py`, `python tools/build_dual.py`,
`python tools/build_chain.py`; triwalk: `tools/build.py` flags on `src/triwalk.cpp`).

```bash
python -I solutions/scripts/one_run.py scored_0269 2400 <seed> 4 20 build/runs_0269.jsonl build/dual.exe
python -I solutions/scripts/tri_run.py scored_0497 2400 <seed> build/runs_0497.jsonl --rb 0.15 --deep 0.2 --cycles 2
python -I solutions/scripts/fusion.py scored_0497      # one-op subtree replacement candidates
python -I solutions/scripts/slack.py scored_0269       # two-op candidates
python -I solutions/scripts/family.py scored_0497      # factorization and cross-target relations
python -I solutions/scripts/aspan_pass.py scored_0497  # needs elf_tools extracted under build/web/aspan_tools/
```

`one_run.py` and `tri_run.py` verify any shorter output with `replay.replay` before
appending it to the jsonl file; `tri_run.py` also saves equal-length variants under
`build/variants/`.

## Open points

- scored_0497: the only move that produced shorter value sets at all was the triwalk
  rebuild move (45 in 60 s), none of which settled into a 48-register-feasible program.
  A full `--rb 0.15 --deep 0.2` run never completed. chain.exe and dual.exe are untried.
- scored_0269: no run completed with usable coverage. dual.exe ran 40 min without a
  feasible schedule of its own; triwalk with rebuild moves and chain.exe were merely
  started.
- Untried everywhere: the annealed up-move schedule (`--pu0` / `--pu1` with `--cycles`),
  other temperatures (`--T`) and `--cap` values.

## Sources

- pawekonrad lengths: https://www.kaggle.com/datasets/pawekonrad/santa-2026-pawekonrad-lengths
- asteriospanoras programs and elf_tools: https://www.kaggle.com/datasets/asteriospanoras/santa-2026-elf-programs-and-experiments
- konbu17 programs: https://www.kaggle.com/datasets/konbu17/santa-2026-elf-calculator-programs
- suyongan programs: https://www.kaggle.com/datasets/suyongan/santa-2026-elf-calculator-125303-programs
- Acceleratorer frontier audit: https://github.com/Acceleratorer/santa-2026-elf-calculator
