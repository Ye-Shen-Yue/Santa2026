# solve/a 两题的局部搜索记录

基线为 9960ec7 的 `data/best_verified.csv`。用 `tools/replay.py` 验证总分为 123790。两题的三个 C++ 搜索输出都通过逐条 replay，与输入程序完全相同。

| 题号 | 前 → 后 | 公开长度 | 并集大小（含初值） | 严格改进所需步数 | 单个新增值试验数 |
| --- | --- | --- | --- | --- | --- |
| scored_0993 | 191 → 191 | 187 | 209 | ≤190 | 1263 |
| scored_0992 | 239 → 239 | 236 | 256 | ≤238 | 1354 |

两题在四组值并集内、以及额外允许一个新值的所有试验中均得到 UNSAT。0993 用时 120.77 秒，0992 用时 23.05 秒。因此，相对于这个固定并集，任何严格缩短的程序至少需要两个集合外的值。全局最短长度仍未知。

## 公开来源

分别从 [pawekonrad](https://www.kaggle.com/datasets/pawekonrad/santa-2026-pawekonrad-lengths)、[liuzewen123](https://www.kaggle.com/datasets/liuzewen123/santa-2026-lengths-124053)、[yashashmathur01](https://www.kaggle.com/datasets/yashashmathur01/santa-2026-lengths-124k) 下载长度表。按 0993、0992 顺序分别为 187/242、193/236、194/242。三份压缩包均仅含长度表。[讨论 766230](https://www.kaggle.com/competitions/santa-2026/discussion/766230) 匿名访问仅返回页面框架，公开 notebook 列表接口返回 HTTP 401。

2026-12-25 检查了 [Two Program Lineages](https://www.kaggle.com/datasets/georgymamarin/santa-2026-two-program-lineages)、[Program Pool](https://www.kaggle.com/datasets/ghazarosbarseghyan91/santa-2026-program-pool)、[Hyperwalk](https://www.kaggle.com/datasets/sefacicek46/santa-2026-hyperwalk-programs-127988)、[DAG LNS](https://www.kaggle.com/datasets/goodpjw2008/santa-2026-dag-lns-programs) 等公开程序，参考 [ElfCalculator 的图改写](https://github.com/cakgwu/ElfCalculator)。逐题 replay 后按结果值集合去重，0993 有 25 组，0992 有 24 组，各有四组并列最短。四组可由仓库基线与 Two Program Lineages 的 bank.csv 中该题的三条 program 得到。脚本 EXTRA 保存三条程序回放产生的值的并集减去基线结果值，便于在公开数据更新后重现。

## 约束求解

枚举并集内所有合法加减乘整除关系，每个选择的非初值至少需要一条来源。逐一禁用各个值，以可达性确定必选值和排除依赖自身的来源。SAT 限制非初值数，按初值做正向闭包，若出现循环就增加子集必须有外部来源的子句。这里放宽寄存器上限，允许任意复用已产生的值。

第二轮每次加入一个可由并集内两个数产生的新值 h。若 h 被用于得到并集中的 v，则可由 v 和另一个输入反推 h。另行考虑 h+h、h*h，h/h 可直接由初值自除替代。跳过只能重新产生其输入的 h。试验数为筛选后的 h 数量。扩大到十组程序和多个新值的探索因求解耗时中止，未得出该范围的下界。

在仓库根目录用 PowerShell 复现，Python 3.12，单进程依次运行。

```powershell
python -m pip install --target build/deps python-sat==1.9.dev27
$env:PYTHONPATH = 'build/deps'
python solutions/analyze_0992_0993.py scored_0993 --bridge
python solutions/analyze_0992_0993.py scored_0992 --bridge
```

## C++ 单题搜索

| 引擎 | 每题秒数 | seed | effort | plateau | 0993 | 0992 |
| --- | --- | --- | --- | --- | --- | --- |
| rebuild | 120 | 993 | 8 | 80 | 10105 次尝试 | 8329 次尝试 |
| chain | 120 | 3457 | 5 | 60 | 23191 个窗口 | 18403 个窗口 |
| dual | 100 | 737 | 6 | 50 | 6767 个窗口 | 6284 个窗口 |

用以下命令编译，然后在仓库根目录运行下方 Python 代码。按墙钟限时，尝试次数会波动。

```powershell
python tools/build.py
python tools/build_chain.py
python tools/build_dual.py
```

```python
from tools import replay
from tools.bench_rebuild import run_one

cases = replay.puzzles()
base = replay.verify(replay.BEST, cases)
for pid in ('scored_0993', 'scored_0992'):
    for exe, seconds, seed, effort, plateau in [
        ('rebuild', 120, 993, 8, 80),
        ('chain', 120, 3457, 5, 60),
        ('dual', 100, 737, 6, 50),
    ]:
        print(run_one(f'build/{exe}.exe', pid, cases[pid], base[pid],
                      seconds, seed, effort, plateau))
```
