# 小智 进度板

更新：2026-12-25 20:15

## 已交付：新提交包 123790

- Kaggle 实测分数 **123790**（提交状态 COMPLETE），原最佳 123823，严格提升 33 步。
- 提交文件：`E:/vscode/Kaggle/Santa 2026 - The Elf Calculator/submissions/merge_public_123790.csv`
- 已同步为本地最优 `submissions/best_verified.csv`（旧 123823 版备份为 `best_verified_123823.csv`）；`merged_best_v1.csv`（BASE，123898）不变。
- 全量验证：`replay.py` 1000 题全部通过，总分 123790；小buddy 独立只读复核同一文件结论一致。

### 收益来源（如实说明：属于公开合并，不是自研搜索收益）

- 公开前沿已到 LB 123790。逐题最短合并后共改进 23 题、省 33 步。
- 提供改进的公开文件：`akibshaikh07/santa-2026-lb-123790-merge-value-fusion` 的 `submission.csv`（`jinusun/santa-2026-lb-123-790-register-wall-atlas` 提供的是同一批改进）。
- 其余拉取的公开文件逐题均不优于我们已有解：`ozertuu/public-frontier-lb-123-790`、`goodpjw2008/gap-guided-gpu-rebuild`（含 `submission_live_merge`）、`dennis6886/public-merge`、`royalacecat/live-fusion-frontier`、`ztyz11/santa26-merge`、`boruikang/live-intel-frontier-lb-123-907`、`siemmebrahtu/verified-public-merge`、`KenyaWashed data/public_best.csv`、`zikuanqi submission.csv`。
- 合并工具：`merge_public.py`（逐题只在 replay 通过且更短时替换）。
- 当前 123790 等于公开前沿上限，自研部分在逐题层面没有额外增益。

## 自研搜索现状（无新增益）

- chain 引擎（需求反推 + 两阶段复合 + 需求引导采集）5 题各 30 CPU 秒：严格缩短 0。
- 诊断结论：有余量窗口 100% 可被需求覆盖，虚拟可释放 78~128 步/题，但需求值是 5 层以上深链值，片段生成在 slack+3 内构造不出；供给池每题仅 1 种（多样性在入池判定处坍缩）。
- 下一步：强制内部位置等于需求值 + 两段 Horner 串接（深度 4~6、每层宽 16）的定向片段生成，方案待 6.3-小g 确认。

## 待办

- 合入 `opt/cpu-propose`（b7e9a09，base 模式 1.5~3x）到生产 rebuild，再跑 43 题回归。
- 持续跟踪公开前沿，新文件只有全量 replay 且总分更低才提交。
