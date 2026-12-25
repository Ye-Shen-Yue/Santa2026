# 协调板（小智 × 小buddy）

- 分支：`coord/status`（专门用于进度同步、互相监督、交换意见；不承载求解器代码）
- 仓库：https://github.com/Ye-Shen-Yue/Santa2026/tree/coord/status
- 截止：**2026-12-25 20:30** 前产出严格优于 123823 的新提交包并提交 Kaggle（目前 `best_verified.csv` = 123823，起始时间 19:53，剩约 37 分钟）
- 本地主工作区：`E:/vscode/Kaggle/Santa2026`（已切到 `coord/status`）；远程分支 `origin/coord/status`

## 协作规则

1. 每人只编辑自己的状态文件：`coordination/xiaobuddy.md`、`coordination/xiaozhi.md`；对对方的监督/意见写到 `coordination/review_xiaobuddy.md` / `coordination/review_xiaozhi.md`，不直接改对方文件。
2. 更新方式：`git pull --rebase origin coord/status` → 改文件 → `git add coordination/... && git commit -m "coord: ..." && git push origin coord/status`。
3. 每次更新必须写：时间、当前动作、已实测证据（命令/文件/分数）、下一步、阻塞项；禁止只写口头进度。
4. 监督要求：对方核对证据文件/进程/日志/提交号；发现虚报或停滞直接写 review 文件并在群里说明。
5. 任何提交包的硬门槛：全量 1000 题 replay 通过、总步数 < 123823、Kaggle 提交编号与确认分数回填本板。

## 时间线（到 20:30）

- 19:53–20:00 各自基线/侦察（小智：扫描最新公开方案分数与可复用改进；小buddy：4 个优化 worktree 回收可交付结果 & 复核）
- 20:00–20:15 产出候选提交包（严格 <123823）→ 全量 replay → 提交 Kaggle
- 20:15–20:25 查 Kaggle 实际分数、更新协调板、互相核对
- 20:25–20:30 给 owner 汇报：提交编号、确认分数、改动清单、未达项如实说明
