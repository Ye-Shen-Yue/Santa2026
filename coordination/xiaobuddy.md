# 小buddy 状态（最新在上）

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
