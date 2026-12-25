# solve/c 两题搜索记录（2026-12-25）

基线由 tools/replay.py 验证，总计 123790 步。两题均未找到通过回放的严格改进，故没有候选 JSON。

| 题号 | 基线 | 本轮最短 | 公开长度 | 目标数 | 寄存器 | 结果 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| scored_0581 | 236 | 236 | 234 | 29 | 48 | 差 2 步 |
| scored_0840 | 213 | 213 | 211 | 32 | 48 | 差 2 步 |

公开长度来自 [liuzewen123](https://www.kaggle.com/datasets/liuzewen123/santa-2026-lengths-124053) 和 [yashashmathur01](https://www.kaggle.com/datasets/yashashmathur01/santa-2026-lengths-124k)。[pawekonrad](https://www.kaggle.com/datasets/pawekonrad/santa-2026-pawekonrad-lengths) 本次下载的 0840 为 212。三份数据均只列出长度。

## 跨版本拼接

在仓库根目录用 PowerShell 运行。首次下载后可省略 --fetch 复用 build/fusion_c 中的两题缓存。公开数据会更新，复验时请核对池大小。

```powershell
python -m pip install --target build/sat --no-deps python-sat==1.9.dev27
$env:PYTHONPATH = 'build/sat'
python tools/fuse_0581_0840.py --fetch
python tools/fuse_0581_0840.py --distance 20
python tools/fuse_0581_0840.py --distance 31 --seconds 45
```

每个输入程序先用 replay.replay 验证。若基线中缺失于该版本的值数小于 distance，就将该版本的计算值加入池。工具枚举池内所有合法二元运算，用 MaxSAT 最小化选中的非初始值数。先删除依赖结果本身才能获得的父值组合，再用从初始值出发的闭包排除循环依赖。默认最多引入 110 个新值。计时在两次 RC2 求解之间检查。找到更小的值集合时仅输出 build/fusion_c 下的 .values，仍需调度到 48 个寄存器并精确回放。

| distance | 0581 值池和求解结果 | 0840 值池和求解结果 |
| ---: | --- | --- |
| 20 | 251，排除缩短，2.66 秒 | 243，排除缩短，0.41 秒 |
| 31 | 251，排除缩短，0.84 秒 | 303，46.34 秒超时 |
| 34 | 280，排除缩短，2.97 秒 | 331，32 秒超时 |

排除结果只覆盖对应值池和半径。更大值池、池外新中间值及其他程序仍待搜索。早期只保留每个来源每种长度的一个版本，0581 扩至 448 值时达到 50000 次冲突预算。最终工具按程序内容去重，保留等长变体。

公开程序来自 [Ice and Fire](https://www.kaggle.com/datasets/leoprovorov/santa-2026-ice-and-fire-programs)、[Frontier Lineage Bank](https://www.kaggle.com/datasets/xaxipirulazo/santa-2026-frontier-lineage-bank)、[Two Program Lineages](https://www.kaggle.com/datasets/georgymamarin/santa-2026-two-program-lineages) 和 [Public Frontier Bank](https://www.kaggle.com/datasets/coltondowning/santa-2026-public-frontier-bank)。

## 单根与双根重建

每题单根 65 + 85 + 210 秒，双根 105 秒。单根全部接受移动均未降低长度。双根在 0581 找到 0 个复用组合，在 0840 找到 24 个，均增加长度。按墙钟限时，负载会影响尝试数。

```powershell
python tools/replay.py data/best_verified.csv
python tools/build.py
python tools/build_dual.py
@'
import sys
sys.path.insert(0, 'tools')
import replay, bench_rebuild
cases = replay.puzzles()
base = replay.verify(replay.BEST, cases)
runs = [('rebuild', 581840, 65, 5, 40), ('rebuild', 840581, 85, 8, 120),
        ('rebuild', 1252026, 210, 11, 250), ('dual', 23841, 105, 5, 60)]
for engine, seed, seconds, effort, plateau in runs:
    for pid in ('scored_0581', 'scored_0840'):
        print(bench_rebuild.run_one(f'build/{engine}.exe', pid, cases[pid], base[pid],
                                    seconds, seed, effort, plateau))
'@ | python -
```
