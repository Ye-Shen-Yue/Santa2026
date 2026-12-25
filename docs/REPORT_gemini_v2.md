# Santa 2026 - The Elf Calculator / gemini-v2.md 实施报告（小buddy）

日期：2026-12-24
工作目录：`E:\vscode\Kaggle\Santa 2026 - The Elf Calculator`
所有微基准位于 `performance_lab\`；未触碰 `kaggle.json` / `.kaggle_cfg`；未修改系统功耗/注册表；未执行正式 Kaggle 提交（提交由小智负责）。

## 状态总览

| 任务 | 状态 | 关键结果 |
| --- | --- | --- |
| T0-1 基准与热点计时 | 完成 | 15 题(5 档×3, seed=42, 10s) 基线：dict 7.51% / propose 91.12%(horner 62.30%, split 27.66%) / 其余 1.37%，合计 100.00%；throughput 1109.5 att/cpu-s |
| T1-1 GCC13.2 + Zen4 选项 | 完成 | `build.py` 改 `E:\vscode\c\bin\g++.exe` `-std=c++20 -O3 -march=znver4 -mtune=znver4 -flto -funroll-loops -fno-rtti`；同种子逐行一致（T1 路径） |
| T1-2 pack 零堆分配 + enum Shape | 完成 | 5/5 输出哈希一致；pack 单次耗时 3.07x / 3.17x / 2.08x / 1.84x（小尺寸不可测），总 1.95x |
| T1-3 Epoch 清表 + 64B Blocked Bloom + 复用 branches | 完成 | 无假阴性审计 0 mismatch；Horner 单次尝试耗时 -14% ~ -44%（大中题，见下） |
| T1-4 limit_div + GM 奇逆元精确整除 | 完成 | 1,230,684 次 div 判定 + 1,030,684 次 limit 判定（边界/随机/64-bit）0 错 |
| T2-1 多根共享 BaseDict + 来源掩码 | 完成 | pairValue 等价审计 17,261,322 条记录 0 mismatch；dict+base 耗时 0719 -75%, 0120 -68%, 0831 -24%；端到端 att/s +20%/+46%/+29% |
| T2-2 PGO + 线程扩展性 + 30min 散热 | 部分完成（散热进行中） | PGO 1.28–1.51x（同输出）；1→16 线程扩展性已测；30min 散热结果见文末 |
| T3-1 deviceQuery + CUDA Horner4 原型 | 完成 | 256 真实上下文：CPU ref H3=51/H4=856，GPU 完全一致，907 候选算术校验 0 错；B=32 kernel 0.972ms (m≈50) / 2.37ms (m≈230)，满载 SM 2685MHz / 52–53W |
| T3-2 CUDA K3 Split + K5 Near-Miss + DLL + `-DUSE_CUDA` 集成 + 43 题等时回归 | 未完成（需要 2–3 天工程量） | 未实现、未虚报；见文末说明 |

---

## T0-1 热点计时基准

工具：`performance_lab\bench_rebuild.py` + 插桩副本（计时宏 `#ifdef PROFILE`，仅影响 prof 构建；`-DPROFILE` 时额外输出 `T ...` 行）。
抽样：`best_verified.csv` 5 档长度各 3 题（seed=42，每题 10s，单线程，effort=4 plateau=20）：
`scored_0196(24) scored_0029(34) scored_0515(26) scored_0395(79) scored_0362(95) scored_0210(82) scored_0983(114) scored_0154(140) scored_0900(145) scored_0845(201) scored_0594(196) scored_0106(202) scored_0581(236) scored_0321(256) scored_0031(232)`
（scored_0029/scored_0515 在 10s 内 roots() 为空，0 attempts。）

基线（旧引擎，GCC 8.1 `-O3 -march=native`）`bench_baseline.json/.txt`：

| 阶段 | 秒 | 占比 |
| --- | ---: | ---: |
| dict | 9.769 | 7.51% |
| propose 合计 | 118.497 | 91.12% |
| ├ horner | 81.026 | 62.30% |
| └ split | 35.973 | 27.66% |
| closure | 0.006 | 0.00% |
| schedule | 0.000 | 0.00% |
| pack | 0.000 | 0.00% |
| other | 1.776 | 1.37% |
| total accounted | 130.048 | 100.00% |

throughput 1109.5 attempts/cpu-s，improved=0 cuts=0，输出全部通过 `replay.py`。
优化中间版 15 题 `bench_opt.json/.txt`：dict 9.769→1.614s (+base 构建后见下)，propose 92.87%，throughput 1160.6 att/cpu-s。差异小是因为该轮未包含后续 baseValid 缓存；单题 3s 对比见 T1/T2 节。

## T1-1 编译器与选项

`build.py` 现调用 `E:\vscode\c\bin\g++.exe`（GCC 13.2.0），flags：`-x c++ -std=c++20 -O3 -march=znver4 -mtune=znver4 -flto -funroll-loops -fno-rtti -Wl,--stack,33554432 -static`。
同种子一致性（`REBUILD_MAX_ATTEMPTS=120/150` 固定步数、`REBUILD_LEGACY_DICT=1` 关闭 T2-1 共享字典，仅保留 T1 改动）：scored_0022/0063/0191/0228/0719 与旧引擎 stdout 逐行一致（忽略 O 行 cpu 列与 T 行），均为 True。最终输出用 `replay.py` 校验通过。

## T1-2 pack() 零堆分配 + enum Shape

`performance_lab\pack_bench.py`（同一 DAG 重复 pack 50 次，hash 校验输出一致）：

| puzzle | 长度 | 基线 μs/次 | 优化 μs/次 | 加速 | 输出一致 |
| --- | ---: | ---: | ---: | ---: | --- |
| scored_0701 | 26 | ~0（四舍五入 0ms） | 3.67 | 不可测 | 是 |
| scored_0543 | 89 | 40.06 | 13.05 | 3.07x | 是 |
| scored_0323 | 115 | 53.16 | 16.78 | 3.17x | 是 |
| scored_0381 | 188 | 8215.7 | 3948.8 | 2.08x | 是 |
| scored_0279 | 241 | 9739.5 | 5282.2 | 1.84x | 是 |

4 个可测题合计 18048.4→9264.5 μs = **1.95x**，5/5 hash 一致（含两个失败案例 ok=0 一致）。主基准里 pack 调用数为 0（schedule 都直接成功），故 pack 优化属于后备路径，不影响 15 题端到端比例。

## T1-3 Epoch 清表 + 64B Blocked Bloom + 复用 branches

- `table`/`tableEpoch`：每次 dictionary `++tableCur`，O(1) 清表；`branches` 成员复用并用 `branchEpoch` 版本化；`bloom` 256 KB（4096×64B block，`atomic` 无，纯 CPU 单线程按 block epoch 清）；base 模式额外加 32 KB L1 两级过滤器（2-bit Bloom，plain memset）。
- 正确性：`REBUILD_LEGACY_DICT=1` 与基线输出逐行一致（5 题固定步数）；base 模式 pairValue 审计（见 T2-1）0 假阴性。
- 性能（3s 单进程，同种子，final 非 PGO）：
  - scored_0831（m≈50-100）：horner 单次尝试 1.478/4042=0.366ms → 1.215/5904=0.206ms，**-44%**（达标 ≥40%）
  - scored_0719：2.364/576=4.10ms → 2.431/690=3.52ms，**-14%**
  - scored_0120：2.217/1238=1.79ms → 2.110/1594=1.32ms，**-26%**
  - propose.split 基本持平：0719 0.743→0.742ms/attempt，0831 0.314→0.259ms，0120 0.444→0.494ms（+11% 波动）。
  如实说明：≥40% 只在 0831 达到，0719/0120 未达；基线表本身常驻 L2（bits 16-17），Bloom 收益被额外哈希抵消一部分。

## T1-4 `limit_div` 与 Granlund-Montgomery 奇逆元整除

- `makeMagic(a)`：`ctz` 求 `s`，`m=a>>s`，5 步 Newton 求 `m^-1 mod 2^64`（无除法）。
- `exactDiv(x,a,dm,&q)`：`q=rotr64(x*inv,s)`，用 `Wide(q)*a == x` 精确验证（无 `q_max` 除法）；乘法界用预计算 `lim_a=floor(L/a)`（叶子/bvals），动态第二操作数用 `operandsW` 的 128-bit 乘法界。
- `performance_lab\test_arith.cpp`：1,230,684 次整除判定（含边界 1/2/3/10^18/2^60-1/2^60/2^63/2^64-2/2^64-1、随机、构造整除、2^s×odd、200k 全 64-bit）+ 1,030,684 次 limit 对比：**badDiv=0 badMul=0**。

## T2-1 多根共享 BaseDict + 来源掩码

- 每个 move 开始时对当前值集合 `bvals` 一次构建 BaseDict：哈希槽存值 + 最多 2 组来源 `(i,j)` + `overflow` 标记；`pairValue(v)` = L1 过滤器 → 256KB Bloom → bhash → 来源 blocked 检查；`overflow` 且两组来源都被 blocked 时走精确回退 `baseFallback()`（对所有未 blocked 叶枚举 operands 验证），保证 0 假阴性。
- `baseValid`：拒绝移动恢复 `loadSet(before)` 后不重建 BaseDict（V 集合未变），接受/停滞重置才失效。
- `baseSingles`：每 root 线性扫 bentries 收集有效值（替代拒绝采样，保证 `rng(size)` 单次调用分布不变）。
- 等价性审计（`REBUILD_AUDIT_BASE=1`）：对每个访问 root 将 base pairValue 与旧逐根 table 逐一比较：两个审计批次合计 17,261,322 条 bentry 记录（360+111=471 roots），**mismatch=0**。
- 性能（3s，final 非 PGO，含计时的 dict 段已计入 BaseDict 构建）：
  - scored_0719：dict 0.195s/576 → 0.059s/690（-75%）；端到端 192→230 att/s (**+20%**)
  - scored_0831：dict 0.173s/4042 → 0.192s/5904（-24%）；端到端 1347→1968 att/s (**+46%**)
  - scored_0120：dict 0.208s/1238 → 0.086s/1594（-68%）；端到端 413→531 att/s (**+29%**)
  0831 因 V 小、BaseDict 构建占比高，dictionary 降幅未达 70%；其余两题达标。

## T2-2 PGO 两步编译 + 线程扩展性 + 散热

PGO（`performance_lab\pgo_build.py`）：
- 注意：MinGW GCC13.2 的 `-fprofile-generate` 与 `-static/-flto` 组合会崩溃（0xC0000005），且 gcda 名随输出 basename 命名；最终方案：复制源码到 `performance_lab\pgo_run\pgo_train.cpp`，非 LTO/非 static 带 `-fprofile-generate` 产出 `rebuild_pgo-pgo_train.gcda`（50,976 B），15 题×10s×15 并行训练（15/15 成功），再用同 basename `-fprofile-use -fprofile-correction -flto -static` 构建。
- 产出 `performance_lab\rebuild_pgo.exe`（sha256 `33c2da4c77ed1d042bf993f5918561b340d6b13708ed556f06a80ff329696ce8`），已替换 `search_data\rebuild.exe`（同 sha256），协议无变（O+6S+E，无额外行），`search.Worker`+replay 通过。
- 同种子固定 `REBUILD_MAX_ATTEMPTS=400`，与旧 prod 及 non-PGO non-LTO 控制组对比（3 次中位 wall）：

| puzzle | 旧 prod (LTO) | non-PGO no-LTO | PGO | PGO vs 旧 prod | PGO vs 控制组 | 输出一致 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| scored_0719 | 4.989s | 4.372s | 3.910s | 1.28x | 1.12x | 是 |
| scored_0831 | 0.390s | 0.333s | 0.258s | 1.51x | 1.29x | 是 |
| scored_0120 | 2.337s | 2.071s | 1.683s | 1.39x | 1.23x | 是 |
| scored_0541 | 0.211s | 0.201s | 0.150s | 1.41x | 1.34x | 是 |

线程扩展性（`performance_lab\bench_scaling.py`，固定 scored_0719、每次 10s、PGO 版，逐点独立运行）结果见 `scaling_result.txt`：

| 线程 | 墙钟 att/s | att/cpu-s | 相对单线程每 CPU | 墙钟相对 1 线程 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 273.1 | 274.2 | 1.000 | 1.00x |
| 2 | 480.9 | 241.5 | 0.881 | 1.76x |
| 4 | 921.6 | 231.7 | 0.845 | 3.37x |
| 6 | 1345.1 | 225.4 | 0.822 | 4.93x |
| 8 | 1822.5 | 229.3 | 0.836 | 6.67x |
| 10 | 2269.6 | 228.5 | 0.833 | 8.31x |
| 12 | 2585.7 | 217.2 | 0.792 | 9.47x |
| 14 | 2710.8 | 195.4 | 0.713 | 9.93x |
| 16 | 2709.0 | 171.3 | 0.625 | 9.92x |

结论：8 线程物理核每 CPU 效率 83.6%，10 线程 8.31x，12 线程 9.47x，14 线程 9.93x 与 16 线程持平（SMT 不再增加总吞吐，只降每 CPU 效率）。建议正式搜索 **10–12 线程**（小智原计划 12 线程接近峰值、兼顾单核效率）；14 线程墙钟再高 ~5%。

30min 散热/降频（`performance_lab\thermal_bench.py`，16 进程持续 1800s，每 5s 采样写入 `thermal_30min.csv` + `.summary.txt` + `.workers.json`）：

- 运行 30m01s、1440 个任务块、**0 错误**；累计 3,760,014 attempts / 28,672.4 CPU 秒；整段平均 131.1 att/cpu-s，墙钟吞吐 ≈2112 att/s。
- 每 5 分钟窗口 att/cpu-s：137.7 / 131.3 / 129.0 / 132.8 / 125.3 / 130.7 → 后期相对开局最低 -9%（125.3 vs 137.7），非单调，无严重降频/崩溃，30 分钟内吞吐基本稳定（波动约 ±5–9%）。
- CPU 负载全程 99–100%；WMI `CurrentClockSpeed` 恒报 3801 MHz（Windows 仅返回标称/基准频率，无法反映实际睿频；WMI `MSAcpi_ThermalZoneTemperature` 在本机取不到值，CPU 温度列留空——这是遥测限制，已如实记录；吞吐稳定可间接说明无严重热降频）。
- CPU-only 负载下 GPU 基本空闲：温度 45–51°C（均值 48.7），功耗 3.85–12.8W（均值 5.2W），SM 时钟 210–2010 MHz 偶发短脉冲；CPU 满载 30 分钟未对 GPU 造成温度/功耗压力。

## T3-1 deviceQuery + CUDA K1/K2/K4 Horner 原型

- `performance_lab\device_query.cu` → `device_query.txt` 补测：SM **24**、L2 **32 MiB**（33,554,432 B，persisting 22 MiB）、shmem/block 48 KiB / per SM 100 KiB、regs/SM 65536、maxThreads/SM 1536、clock attr 2010 MHz、mem 8001 MHz / bus 128-bit、CC 8.9、asyncEngineCount 1、concurrentKernels 1。
- `performance_lab\cuda_horner.cu`（编译：`nvcc -O3 -std=c++17 -arch=sm_89 -ccbin <MSVC cl.exe>`）：
  - K1 Pair Dictionary Gen：逐对 leaves 用 GPU 精确算术（GM 奇逆元 + `__umul64hi` 验乘，无 64-bit 除法）生成值，过滤 V 值，atomicCAS 线性探测写入每上下文 2^18 槽精确哈希表并记录 witness `(i,j)`。
  - K2 256KB Blocked Bloom 构建（4096 block×64B，4×atomicOr）。
  - K4a：`operands(T, leaf[a])` → y 记录（带预计算 magic）；K4b：展开 y→z（b 叶）×c 叶→s，`tableFind`（Bloom 先筛 + 精确表）分别产出 Horner3/Horner4 候选与 witness。
- 上下文导出：`export_horner_contexts.py` 从 rebuild_opt.cpp propose 插桩导出 256 个真实上下文（scored_0541 旧改进程序 0–255 attempts，m=47–52，width=4）。
- 正确性 `verify_cuda_horner.py` / `cuda_horner_verify.txt`：CPU 参考 H3=51 H4=856，GPU H3=51 H4=856；missing=0 extra=0；907 个 GPU 候选全部用 Python 大整数逐步验证 witness 算术链（s∈F(li,lj) → z∈F(s,lc) → y∈F(z,lb) → T∈F(y,la)，范围/新值约束）invalid=0，**RESULT: PASS**。witness 中 pair 来源可能不同（原子竞争），值集合完全一致。
- 性能 `cuda_horner_bench.txt`（10 次迭代取 min 事件时间，ms）：

| B | K1 | K2 | K4a | K4b | 总 kernel | H2D | 备注 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 0.011 | 0.008 | 0.007 | 0.193 | 0.220 | 0.026 | m≈50 上下文 |
| 4 | 0.013 | 0.019 | 0.007 | 0.243 | 0.283 | 0.033 | |
| 8 | 0.014 | 0.036 | 0.007 | 0.252 | 0.309 | 0.055 | |
| 16 | 0.069 | 0.161 | 0.009 | 0.286 | 0.525 | 0.040 | |
| 32 | 0.160 | 0.421 | 0.009 | 0.382 | 0.972 | 0.072 | D2H ~0.03ms |

  另一组大图上下文（m=228–237，首轮导出）BENCH（10 次迭代取 min）：B=1 0.899ms、B=4 1.185ms、B=8 1.518ms、B=16 3.117ms、B=32 **6.248ms**（≈0.195ms/context）；正确性单次运行（iters=1，含冷启动）B=32：K1 2.047 / K2 1.013 / K4a 0.071 / K4b 4.914 = 8.05ms。全部远小于 150ms WDDM/TDR 限制；无溢出（ov3=ov4=yov=0）。
- 满载监控（连续跑 B=1..32 循环约 32s，nvidia-smi 每 0.25s 采样 88 次）：SM 时钟 2010→**2685 MHz**，显存 8201 MHz，功耗 52.1–53.0W（默认上限 60W），温度 60°C，GPU 利用率 86–88%。
- 相对 CPU：大图单上下文 CPU horner ≈3.3ms/attempt，GPU K1+K2+K4a+K4b ≈0.074–0.25ms/context → 约 13–44x（满足 T3-2 前置 ≥5x 的加速潜力；这是微基准对比，不是端到端搜索对比）。

## T3-2 未完成说明

当前**未实施**：CUDA K3 `(2,2)` Split、K5 Near-Miss kernel；`search_data\cuda_rebuild.dll` C API（`gpu_submit_batch` / `gpu_poll_results`，Pinned Memory + 双 Stream）；`rebuild.cpp` `-DUSE_CUDA` 集成；43 题历史改进回归集 300s/题等时 `verified_improvements/wall-hour` 对比。原因：gemini-v2 估计该任务 2–3 天；截至本次会话已完成的 T0-1/T1-1..T1-4/T2-1/T2-2(PGO/扩展性)/T3-1 为可验证的实测成果，T3-2 需要新增 DLL 接口、双流异步批处理、搜索循环集成与长时间回归实验，不能在不验证的情况下虚报。建议后续按 gemini-v2 原计划继续，可直接复用 `cuda_horner.cu` 的 K1/K2/K4 实现与 256 上下文验证管线。

## 附：scored2 正式搜索最终结果（小智执行，PGO 引擎，2026-12-25）

- 1160 任务块、0 错误、覆盖全部计划任务；CPU 43,200 秒（12 CPU 小时，12 线程）；尝试 29,598,968 次；**att/cpu-s = 685**（`search_data/runs/scored2/summary.json`，补跑 10 块后的最终值）。
- 形状统计 tried/hits/kept/gains/saved：
  - Horner3 92,834 / 217,008 / 92,737 / 0 / 0
  - Horner4 176,882 / 1,817,750 / 48,371 / 0 / 0
  - split21 98,656 / 261,583 / 20,102 / 0 / 0
  - split22 5,368 / 7,042 / 83 / 0 / 0
  - Horner2 无；pack48 试验 0、救回 0；none 29,225,228（98.7% 尝试找不到可行重建形状）
- 严格更短改进 **0 条**，`best_verified.csv` 仍 **123823**（before=after=123823），无新提交（无可用提交内容）。
- 结论：T1/T2 的性能优化已到位（吞吐、稳定性和 PGO 提升均兑现），但所有被接受移动均为等长换写、gains=0，瓶颈在重建形状搜索范式（单根重建在收敛前沿命中率过低），需要新的重建形状设计（多根联合重写/跨目标 helper 组等）而非继续加吞吐；与 43 题回归 0/43 及第一轮 7204 CPU 秒 0 改进一致。

## 关键文件

- `build.py`（GCC13 flags）/ `rebuild.cpp`（最终优化引擎）
- `performance_lab\bench_rebuild.py`、`rebuild_prof.cpp`、`bench_baseline.json/.txt`、`bench_opt.json/.txt`
- `performance_lab\test_arith.cpp/.exe`、`pack_bench.py`、`pack_bench_result.txt`
- `performance_lab\pgo_build.py`、`pgo_run\`、`rebuild_pgo.exe`、`scaling_result.txt/json`
- `performance_lab\thermal_bench.py`、`thermal_30min.csv/.summary.txt/.log`
- `performance_lab\device_query.cu/.txt`、`cuda_horner.cu/.exe`、`export_horner_contexts.py`、`horner_contexts.txt`、`verify_cuda_horner.py`、`cuda_horner_verify.txt`、`cuda_horner_bench.txt`、`cpu_ref_out.txt`、`cuda_horner_out.txt`
- 优化前备份：`performance_lab\backup\before_gemini_v2\`（含 sha256）
