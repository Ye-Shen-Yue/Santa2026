# solve/e — scored_0400 / scored_0964 尝试记录（无严格改进）

日期：2026-12-25。范围仅此 2 题；未改 `data/`，未提交 Kaggle，未触碰凭据。

| pid | 当前长度 | 目标 published_min | 结果 | 严格改进 |
| --- | ---: | ---: | --- | --- |
| scored_0400 | 207 | 205（pawekonrad） | 未找到更短合法程序 | 无（仍 207） |
| scored_0964 | 184 | 182（pawekonrad / yashashmathur01） | 未找到更短合法程序 | 无（仍 184） |

注：公开 pawekonrad 长度文件（`pawekonrad/santa-2026-pawekonrad-lengths`，12-12）给出 scored_0400=205、scored_0964=183；基线 `data/best_verified.csv` 仍 207/184，`python tools/replay.py data/best_verified.csv` 复现 1000 题 total=123790。

## 题目与当前程序

- `scored_0400`: starts=[19,932,1094,1184,1856]（5），targets=31，value_limit=3352609059460811，registers=48，当前 len=207（unique values=207，无重复/死指令）。
- `scored_0964`: starts=[6,13,24]（3），targets=32，value_limit=3705571316475187，registers=48，当前 len=184（unique values=184，无重复/死指令）。
- 31/32 个 target 共享大量 base/helpers；两题均高密度 value-set（所有指令值唯一），长度=值集合大小，需删去/重写至少 1 个值节点。

## 已做搜索与实测结果（均未找到严格更短可 replay 程序）

1. **仓库 CPU rebuild 引擎**（`python tools/build.py`；`solutions/scripts/run_solver.py`）
   - `REBUILD_MAX_ATTEMPTS` 未限时模式，effort=4 plateau=20 seed=4242，各 300s：
     - scored_0400: 40,755 attempts，Horner3/4 + split21 hits 但 gains=0，207->207。
     - scored_0964: 49,565 attempts，gains=0，184->184。
   - 30s seed=1001 on 0400: 4,528 attempts，207->207。
2. **公开 sid0sid 引擎**（`sid0sid/santa-2026-elf-frontier-solver`，Apache-2.0，g++13.2 编译）：
   - `hyperwalk`（--time 120，cap=3 T=.22 rb=.60 pair=.25 deep=.60）：400 207->207（prop=1,240,299, rb 58,289/2,507/105）；964 184->184（prop=2,033,070, rb 91,288/3,931/120）。
   - `alg_refactor`（--time 120，两题）：207->207（minSet=207）；184->184（minSet=184）。
   - `mega_lns`（24 trials, width16）：两题 best_delta=+0，仅产出等长 V 变体（6/8 条）。
   - `window_superopt` 60s：400/964 均保持不变（orig=207/184, best=207/184）。
   - `rb_wrs`（--time 180 --maxk 10 --beam 32）：400 delta=0 tries=524；964 delta=0 tries=771，仅等长 V 变体。
   - `lns_v3`（120s, seed3）：400 it=39,280 gain=0；964 it=53,434 gain=0（60s seed1 时 it=22,880 gain=0）。
   - `div_macro_search`：400 wins=0 elapsed=6.74s；964 wins=0 elapsed=2.48s。
   - `cascade_horner3`：400 cones=10 wins=0；964 cones=12 wins=0。
   - `window_exact`（--time 20 --max-window 6）：400 windows=1020 checks=214 l=-1 -> 207；964 windows=905 checks=292 -> 184。
   - `mitm_cone7`（120s 全量）：实现只处理 own-target 私有锥且 csz>=6 的叶子 target；0400 仅 376236630074949 满足（cone=6）仍无 win；0964 无 csz>=6 叶子 target，全部跳过。按 helper 增广 targets 也会因 own mask 含后代 target bit 被过滤；单独 `--only-target` 逐根 45s 均无 win。
   - `mulshape_div_resynth`：本机 MinGW 编译（O3/O2+大栈）启动即 0xC0000005 段错误，未获结果。
3. **自写精确局部/多根代数检查**（脚本在 `solutions/scripts/`）：
   - `root3.py` / `scan_variants.py`：对所有非 start 节点（含 helper 与 target）求最大私有锥 MFFC，构造银行 B=allvals\C\desc，精确检查 ≤2 op 与 ≤3 op 表达（≤3 含不平衡 (0,2)/(2,0) 与平衡 (1,1) 的 D1×D1 全部形状）。当前程序及 pool 等长变体全部 0 hit。
   - `share1.py`：搜索新值 s（1 op 来自全局值集合）被两个以上不重叠私有锥 root 各用 1 op 生成的共享合成减步；无满足子集。
   - `helper_elim.py`：检查 fanout>=2 的 helper，所有直接消费者能否各用 1 op 从去掉该 helper 及后代的银行重构（删 helper 得 -1）；两题均无。
4. **公开程序库/数据集扫描**（下载到本地 build/dl，未入库）：
   - `viktorbarbarich/*`、`goodpjw2008/*`、`sid0sid/*`、`ghazarosbarseghyan91/santa-2026-program-pool`（含 24 条/题变体）、`raunakdey07/santa-2026-solver`、`xaxipirulazo/frontier-lineage-bank`、`lucifer19/elf-calculator-x-ray-programs`（v51 长度序列最低 207/184）、`sefacicek46/*` 等：有效程序最低均为 scored_0400=207、scored_0964=184；没有公开严格更短程序。
   - 全量扫描：21 个去重有效公开变体（除当前程序外，400 等长变体若干、964 6 条等长 184 变体）。
5. **从零构造尝试**：
   - `co_beam`（width16）：0400 得 258（31.7s），0964 得 240（52.2s），远高于当前。
   - `elf_shared_synthesis`（10 5 54 2 0 0.18）：0400 得 303（2s），无竞争力。
   - atakan 系列（goodpjw2008 数据集）：MinGW 直编 -O3/-O2 版本多数运行时段错误；-O1 编译 `elf_interface_relay` 30s/15s 参数运行 400 输出 207 未改进；后续 O1 批量编译与其它引擎因收到“停止本地重搜索”指令已终止，未完成。

## 线索与后续建议

- 公开 frontier 上所有本地单根/窗口/共享合成/LNS 引擎均 0 改进；结合 pawekonrad 讨论（“为每题不断生成公开血统之外的新 base programs”），205/183 很可能来自**从零生成新 base program + 抛光**，不是当前值集合上的局部改步。
- 继续方向应有：更强从零构造函数（联合多 target 共享 hub/线性代数提取、gap-guided 搜索）或允许**改变共享 helper 数值并重推其所有下游**的大邻域多根联合重写；或继续运行 atakan O1 版 / sid 引擎更长时间与变体池交叉。
- 本次未产生 `solutions/<pid>.json`；无 commit 的改进程序。所有尝试脚本保存在 `solutions/scripts/` 供复现。
