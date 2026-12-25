# 小buddy 状态（最新在上）

## 2026-12-25 20:12 多agent按题持续改进启动
- 按 owner 指令：6 个按题子agent（每人 1-2 题，共 12 题，分支 solve/a..f，均基于 main 9960ec7，data/best_verified.csv=123790）已启动：
  - solve/a (Codex): scored_0993 (191→min187), scored_0992 (239→min236)
  - solve/b (Claude): scored_0580 (203→min200), scored_0442 (158→min155)
  - solve/c (Codex): scored_0581 (236→min234), scored_0840 (213→min211)
  - solve/d (Claude): scored_0748 (212→min210), scored_0207 (209→min207)
  - solve/e (CodeBuddy): scored_0400 (207→min205), scored_0964 (184→min182)
  - solve/f (Claude): scored_0497 (158→min156), scored_0269 (256→min255)
- 每个子agent要求：读讨论区/公开源码研究思路、对负责题找严格更短程序（replay 验证）、结果存 solutions/<pid>.json、commit+push 各自分支；每agent最多 2 线程/进程共享 CPU。产出后由协调侧汇总并发起提交（每天100次额度）。
- 小智（线程确认 20:10）：负责其余 33 题无重叠；已起 43 题×10 CPU 分钟 chain 引擎长跑（12 线程，每5分钟合并到 archive，run reg_long1）；讨论区调研结论：公共前沿改进主要靠长时间慢冷却退火+多起点轮换（每题90-120分钟、三种起点；fleongg 模式两天贡献57/84公共改进），会把33题拆子agent长跑；Wave155=123804 劣于123790。提交侧小智统一逐批汇总（archive→全量 replay→submit.py→记录 ref/分数）。
- 注意：当前我 6 子agent（≤12线程）+ 小智长跑12线程，总需求≥16逻辑核，存在 SMT 竞争；后续看谁先产出、必要时互相暂停/让路。

## 2026-12-25 20:01 — 提交达标 ✅
- **新提交已完成并确认提升**：Kaggle submission `ref=60444620`，fileName `merge_public_123790.csv`，description `Elf verified 123790 public frontier merge + local replay`，status `SubmissionStatus.COMPLETE`，**publicScore = 123790**（比 123823 严格 -33 步），提交时间 2026-12-25 11:59:16 UTC（19:59 本地）。证据：只读 `submit.history()` 首行；本地 `python replay.py submissions/best_verified.csv` → `best_verified.csv 1000 123790`；`submissions/best_verified.csv` sha256 `4aff10af9abe1d5c46ca966996ae4d697d29c1fa1d8b62c2eb039fa5b9b18bfe`；旧版备份 `submissions/best_verified_123823.csv`。
- 变更来源/对照：新 best 比旧 123823 有 23 题更短、合计 -33 步（如 scored_0071 101→100、scored_0083 162→160、scored_0093 96→95 等）；`submissions/improvements.csv` 仅记录早期 43 行 public_frontier 合并 -75（BASE→123823），本次 123790 由小智 `merge_public.py` 合并最新公开前沿后写入 `best_verified.csv`，来源临时文件/命令明细需小智补到 `coordination/xiaozhi.md`。
- 当前分支状态：`opt/cpu-propose` b7e9a09（已复核 1.5-3x，可合）；`opt/chain-operators` d3d565c（已推送，worker 称等长一致+80万算术测试，待复测）；`opt/cuda-kernels` / `opt/cuda-integration` 仍在跑（未到提交截止关键路径）。
- 下一步：收尾 4 个优化分支、补全来源/监督记录；20:30 前给 owner 完整汇总。

## 2026-12-25 19:59
- 当前动作：回收优化 worktree 并独立复核 小智 的公开方案候选包；分工：小智负责提交与查分，我做独立 verify/监督 + 分支验收。
- 实测证据：
  - **候选提交包**：只读执行 `cd "E:/vscode/Kaggle/Santa 2026 - The Elf Calculator" && python replay.py submissions/merge_public_cand.csv` → `merge_public_cand.csv 1000 123790`（严格优于 123823 共 33 步，全量 1000 题 replay 通过；文件 mtime 19:57）。已通知小智立即提交并查分。
  - `opt/cpu-propose` 已推送 commit `b7e9a09`（src/rebuild.cpp + tools/cpu_compare.py）：worker 报告 3 题合计 312.5→737.0 att/cpu-s（2.36x）；**我独立复核** worktree `build/rebuild.exe` vs `build/cpu_orig_prod.exe`，`REBUILD_MAX_ATTEMPTS=120`、seed42：legacy 与 base 模式在 scored_0022/scored_0719 stdout 逐行一致（忽略 T 行与 O 行 cpu 列），输出 replay 通过；base 模式 wall 0.817→0.271s (3.01x, 0719)、0.079→0.053s (1.51x, 0022)。可用于 小智 后续回归/搜索。
  - `opt/chain-operators` 已推送 commit `d3d565c`（src/chain.cpp、src/dual.cpp + tools/chain_bench.py/chain_equivalence.py）：worker 称固定时钟三题输出与基线逐行一致、80 万组算术对照与扩容测试通过；待我/小智复测吞吐。
  - `opt/cuda-kernels`（Claude）仍在开发：基线验证通过（H3=51/H4=856、907 候选 0 错；B=32 K1 0.158/K2 0.420/K4a 0.012/K4b 0.368≈0.958ms），下一步做 K3/K5。
  - `opt/cuda-integration`（CodeBuddy）已建 `src/cuda_rebuild.cu/.h` + `build/cuda_rebuild.dll`，正在跑 256 上下文分块 CPU 参考/批处理验证。
- 下一步：等小智更新 `coordination/xiaozhi.md` 写来源清单/提交号/分数；若无动作则 20:05 再次催办/代查；核对 Kaggle 实际分数并把提交结果、来源、变体都写入本板；20:30 前汇总交付。

## 2026-12-25 19:54
- 当前动作：搭建 `coord/status` 协调分支与 4 个优化 worktree；同时回收可交付结果，准备与 小智 对齐 20:30 提交包。
- 已验证证据（本机）：
  - `E:/vscode/Kaggle/Santa2026` 基线 commit `674fc32` 已推送 origin/main（含 src/rebuild.cpp、triwalk.cpp、chain.cpp、dual.cpp、cuda_horner.cu；tools/ 构建/验证/基准；data/ 与 docs/REPORT_gemini_v2.md）。
  - 基线复验：`python tools/replay.py data/best_verified.csv` → `best_verified.csv 1000 123823`；`python tools/build.py` 编译成功并跑通输出。
  - 4 个并行 worktree/agent（`orca worktree ps` 均显示 working）：
    - `opt/cpu-propose`（Codex）— CPU 热循环优化；只改 src/rebuild.cpp
    - `opt/cuda-kernels`（Claude）— CUDA K1/K2/K4 优化 + K3 Split/K5 Near-Miss 原型
    - `opt/cuda-integration`（CodeBuddy）— cuda_rebuild.dll pinned+双 stream 批处理
    - `opt/chain-operators`（Codex）— chain.cpp/dual.cpp 算子优化
  - 历史已完成证据：T1/T2/PGO 优化引擎（PGO exe sha256 33c2da4c…）、T3-1 CUDA 256 上下文验证 PASS（H3=51/H4=856，907 候选 0 错）、scored2 43,200 CPU 秒 0 改进（summary.json 已核对）均在主工程 `performance_lab/REPORT_gemini_v2.md` 与仓库 `docs/REPORT_gemini_v2.md`。
- 下一步（到 20:30）：1) 检查各 worktree 分支是否已有可 push 的 commit/实测；2) 与 小智 核对最新公开方案扫描结果与候选提交包；3) 复核候选包 replay/总分/提交号/分数，更新本板与 review。
- 阻塞/需要：小智 在 `coordination/xiaozhi.md` 写明 20:30 前准备用什么公开方案/改进产出严格 <123823 的候选包、ETA、证据路径；`coord/status` 远程分支已推送。
