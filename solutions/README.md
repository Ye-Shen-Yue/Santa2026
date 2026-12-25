# Per-puzzle improvement ledger (solve/d)

Scope: scored_0748 and scored_0207 only. Baseline: `data/best_verified.csv`
(total 123790, commit 9960ec7). Published per-puzzle minimums: 210 / 207.

Outcome: **no strict improvement found** for either puzzle.

| puzzle | before | after | published min | met | solution file |
| ------ | -----: | ----: | ------------: | :-: | ------------- |
| scored_0748 | 212 | 212 | 210 | no | none |
| scored_0207 | 209 | 209 | 207 | no | none |

No program was written to `solutions/<pid>.json`: every candidate that the
engines returned was equal in length to the seed, so nothing met the
acceptance rule (`replay.replay` passes and `len(candidate) < len(current)`).

## Attempt log

All runs are single-threaded, at most two engine processes at a time, seeded
from the current program in `data/best_verified.csv`.

| # | puzzle | engine | parameters | result |
| - | ------ | ------ | ---------- | ------ |
| 1 | scored_0748 | rebuild.exe | seed 777, 1500 s, effort 4, plateau 20 | 212 (NOGAIN); 229230 attempts: none 228974, Horner3 1, Horner4 226, split21 29 |
| 1 | scored_0207 | rebuild.exe | seed 888, 1500 s, effort 4, plateau 20 | 209 (NOGAIN); 265870 attempts: none 264702, Horner3 420, Horner4 597, split21 151 |
| 2 | scored_0748 | triwalk.exe | seed 101, 1500 s, pu0 0.03, pu1 1e-5, cycles 3, rb 0.1 | 212 (NOGAIN) |
| 2 | scored_0207 | triwalk.exe | seed 202, 1500 s, pu0 0.03, pu1 1e-5, cycles 3, rb 0.1 | 209 (NOGAIN) |
| s | scored_0748 | chain.exe | seed 5, 30 s | 212; 8236 windows, 8216 full coverages, 0 moves |
| s | scored_0207 | dual.exe | seed 5, 30 s | 209; 1531 windows, 0 net-short outcomes |
| s | scored_0748 | triwalk.exe | seeds 5 and 9, 45 s and 30 s, pu0 0.03, rb 0.1 | 212; about 20k proposals/s, 1.7k swaps/s |

Engine time spent: 6135 CPU-seconds (about 1.7 CPU-hours) over 8 runs.

Stopped before completing (host asked for the CPU to be released): chain.exe
on both puzzles, seeds 300/301, 600 s slots, started and killed with no
output. Not started: dual.exe, rebuild.exe with effort 8 and plateau 50, and
triwalk.exe with pu0 0.08 and cap 3 on both puzzles (`tools/rounds.py`).

The engine counters explain the misses: in rebuild.exe more than 99.8% of
attempts find no feasible rebuild shape, and the shapes that are found only
reproduce equal-length programs. This matches the scored2 result in
`docs/REPORT_gemini_v2.md`.

## Static analysis

| scan | scored_0748 | scored_0207 | meaning |
| ---- | ----------: | ----------: | ------- |
| `tools/rewrite_scan.py` dead steps | 0 | 0 | no instruction can simply be deleted |
| `tools/rewrite_scan.py` duplicate values | 0 | 0 | no equal-value step to merge |
| `tools/horner2_scan.py` | 0 | 0 | no value with an exclusive helper chain is a direct pair of surviving values |
| two-root direct pair (inline script) | 0 | 0 | same test for two roots at once |

Exclusive helper chains do exist (0748: 71 values with a chain of at least one
helper, longest 5; 0207: 77 values, longest 5), but none of them can be
re-derived more cheaply by a direct operand pair.

`rebuild.cpp` names a Horner2 shape but never offers it: the rebuild of a root
always adds two or more new values, and a proposal with no new value is
skipped. The direct-pair class is therefore outside the engine's search, and
the scan above was written to test it separately. It is empty on both puzzles.

## Leads not pursued

- Slow cooling. The public `zikuanqi/Santa-2026-The-Elf-Calculator` README
  reports that runs of 12 to 60 seconds per puzzle gave 0 improvements and that
  the slow-cooling engine produced most public improvements in mid-December,
  with 1800 to 5400 seconds per puzzle. Its configuration is
  `nm deep=1 h=1 M=200 shi=1 slo=0.01 shr=0.03` with rebuild share 0.5 and one
  cooling cycle per run. The copy of it in that repository cannot be built:
  the sources include `walk.h`, `sched2.h` and `simd.h`, and those three files
  are absent from the repository. The complete engine is in the Kaggle
  dataset `fleongg/santa-2026-slow-cooling-engine-and-programs` (Apache-2.0).
- Lineage restarts. The `sefacicek46/santa-2026-verified-excess0-lineages-pool`
  dataset reports about a 4.2% first-run win rate when value-set annealing is
  restarted from a different equal-length program. `tools/triwalk_run.py
  --save-variant` stores the equal-length program that triwalk returns, so a
  later run can start from it.
- No public program was found for either puzzle. Searches for pawekonrad,
  liuzewen123 and yashashmathur01 returned nothing, and the lowest published
  merge found was 124450, above the 123790 baseline.

Sources:
- https://github.com/zikuanqi/Santa-2026-The-Elf-Calculator
- https://www.kaggle.com/datasets/sefacicek46/santa-2026-verified-excess0-lineages-pool
- https://www.kaggle.com/datasets/fleongg/santa-2026-slow-cooling-engine-and-programs
- https://www.kaggle.com/competitions/santa-2026/discussion/766230

## Reproduction

```bash
python tools/build.py
python tools/build_chain.py
python tools/build_dual.py
python tools/build_triwalk.py

python tools/rewrite_scan.py scored_0748
python tools/rewrite_scan.py scored_0207
python tools/horner2_scan.py scored_0748
python tools/horner2_scan.py scored_0207

python tools/single_run.py scored_0748 --exe build/rebuild.exe --seed 777 --seconds 1500 --effort 4 --plateau 20
python tools/single_run.py scored_0207 --exe build/rebuild.exe --seed 888 --seconds 1500 --effort 4 --plateau 20
python tools/triwalk_run.py scored_0748 --seed 101 --time 1500 --pu0 0.03 --pu1 1e-5 --cycles 3 --rb 0.1
python tools/triwalk_run.py scored_0207 --seed 202 --time 1500 --pu0 0.03 --pu1 1e-5 --cycles 3 --rb 0.1
```

The runners exit with code 1 for a run without improvement, 0 when a shorter
program is verified and saved, and 2 on an error.
