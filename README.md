# Santa2026

Santa 2026 - The Elf Calculator 算子优化仓库（多分支 / 多 Agent 协作基线）。

## 目录结构

- `src/rebuild.cpp` — 单根重建/退火/PGO 引擎（最终优化基线，含 `#ifdef PROFILE` 计时）
- `src/triwalk.cpp` — 公开 triwalk 值集合引擎（`build.py` 截断前半段作为库）
- `src/chain.cpp` / `src/dual.cpp` — 整链束搜 / 双根联合重建引擎（可选算子实验）
- `src/cuda_horner.cu` — CUDA K1 PairGen / K2 256KB Blocked Bloom / K4 Horner3/4 原型 + CPU 参考实现
- `tools/replay.py` — 精确整数验证器（校准：sample 1490379 / merged_best_v1 123898 / best_verified 123823）
- `tools/build.py` — 编译 `src/rebuild.cpp` → `build/rebuild.exe`（GCC 13.2 + znver4 + LTO）
- `tools/bench_rebuild.py` — T0-1 15 题分段热点计时基准（`-DPROFILE`，`REBUILD_MAX_ATTEMPTS` 可做确定性对比）
- `tools/pack_bench.py` — `pack()` 零堆分配微基准
- `tools/test_arith.cpp` — GM 奇逆元整除 / limit_div 正确性测试（123 万+ 次）
- `tools/verify_cuda_horner.py` + `tools/export_horner_contexts.py` — CUDA 候选集 vs CPU 参考精确验证
- `data/` — `puzzles.csv`、`practice_puzzles.csv`、`practice_seed.csv`、`best_verified.csv`（123823）、`merged_best_v1.csv`（123898）、`horner_contexts.txt`（256 个真实上下文）
- `docs/REPORT_gemini_v2.md` — 已完成性能优化实测报告（T0-1~T3-1、T2-2、scored2 最终数据）

严禁提交/复制凭据（`kaggle.json`、`.kaggle_cfg`）；不执行正式 Kaggle 提交。

## 快速验证

```bash
# 验证器与基线分数（tools/replay.py 以 repo 根为 ROOT）
python tools/replay.py data/best_verified.csv      # 期望 total 123823
python tools/replay.py data/merged_best_v1.csv     # 期望 total 123898

# 编译 CPU 引擎（Windows, GCC 13.2; 可用 CXX 覆盖）
python tools/build.py

# T0-1 基准（先 --build 编译 prof 版，再运行；15 题 x 10s）
python tools/bench_rebuild.py --build
python tools/bench_rebuild.py --exe build/rebuild_prof.exe --seconds 10 --out build/bench.json

# pack() 微基准
python tools/pack_bench.py --build
python tools/pack_bench.py

# T1-4 算术正确性
g++ -O3 -march=znver4 -std=c++20 tools/test_arith.cpp -o build/test_arith.exe
build/test_arith.exe

# CUDA 原型编译（nvcc 12.4 + MSVC cl.exe host）
nvcc -O3 -std=c++17 -arch=sm_89 -ccbin "<VS2022 BuildTools cl.exe>" src/cuda_horner.cu -o build/cuda_horner.exe
python tools/verify_cuda_horner.py
```

## 多分支 / 多 Agent 任务划分（约定文件所有权，避免冲突）

- `opt/cpu-propose` — **CPU 算子优化**：`src/rebuild.cpp` 的 propose 热循环、字典/Bloom/奇逆元/调度 `pack()`；用 `tools/bench_rebuild.py`（T0-1 pipeline，`REBUILD_MAX_ATTEMPTS` 确定性对比）与 `tools/pack_bench.py`/`tools/test_arith.cpp` 验收；基线输出必须 replay 通过、同种子 legacy 模式逐行一致。
- `opt/cuda-kernels` — **CUDA 算子优化**：`src/cuda_horner.cu` 的 K1/K2/K4（共享内存、合并访问、Warp 压缩、L2 驻留、<150ms WDDM 限制）及新算子 K3 `(2,2)` Split / K5 Near-Miss 的 kernel 原型与 CPU 参考对照；用 `tools/verify_cuda_horner.py` 验证（候选集 100% 一致 + Python 精确算术校验）。
- `opt/cuda-integration` — **GPU 集成**：在 `src/cuda_rebuild.cu`（新建，独立文件）实现 pinned memory + 双 CUDA stream 批处理 DLL 接口（`gpu_submit_batch` / `gpu_poll_results`）与 CPU/GPU 流水线测试；不与 `src/cuda_horner.cu`、`src/rebuild.cpp` 冲突（需要接口变更走 PR/说明）。
- `opt/chain-operators` — **整链/多根算子**：`src/chain.cpp`、`src/dual.cpp` 的算子/调度优化与自测，独立于 `src/rebuild.cpp`。

通用约束：
- 所有编译产物、profile 数据、实验输出放 `build/`（已 gitignore），不入库。
- 不触碰凭据文件；不执行 Kaggle 提交；不修改 `data/best_verified.csv`。
- 每个分支提交前：基线 replay 通过 + 本分支验收指标实测（写明命令、数据、加速比）；不得虚报。
- 多 Agent 并行时各自只在所属 worktree/分支修改自己所有权的文件；合并由主线统一评审。
