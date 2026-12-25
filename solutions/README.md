# solve/b 按题优化记录：scored_0580 / scored_0442

基线：`data/best_verified.csv` = 123790（`python tools/replay.py data/best_verified.csv` 已确认）。

## 结论

**本轮没有得到严格更短的程序，两题均未达标。** `solutions/` 下没有生成 `<pid>.json`。

| 题号 | 当前长度 | published_min | 本轮结果 | published_min 来源 |
| --- | ---: | ---: | --- | --- |
| scored_0580 | 203 | 200 | 203（无变化） | pawekonrad（仅长度数据集，2026-12-12） |
| scored_0442 | 158 | 155 | 158（无变化） | yashashmathur01（仅长度数据集，2026-12-16） |

说明：三个"来源"数据集（pawekonrad / yashashmathur01 / liuzewen123）都只有 `id,length` 两列，
**不含程序**。能取到的公开程序里，这两题的最短合法长度就是 203 / 158，与基线相同。

## 本地搜索实测

驱动：`solutions/run_search.py`（把当前最优程序按 `tools/bench_rebuild.py` 的 block 格式喂给引擎，
每个候选都过 `replay.replay`，严格更短才写 `solutions/<pid>.json`）。引擎由
`python tools/build.py`、`python tools/build_dual.py` 编译。

| 引擎 | 题号 | 完成 block | 参数 | attempts 合计 | 最短长度 |
| --- | --- | --- | --- | ---: | ---: |
| rebuild.exe | scored_0580 | 5 × 300 s | effort=6 plateau=40 seed=101 起 | 217,964 | 203 |
| rebuild.exe | scored_0442 | 5 × 300 s | effort=6 plateau=40 seed=202 起 | 284,354 | 158 |
| dual.exe | scored_0580 | 5 × 300 s | effort=6 plateau=40 seed=301 起 | 73,680 | 203 |
| dual.exe | scored_0442 | 5 × 300 s | effort=6 plateau=40 seed=402 起 | 102,517 | 158 |

- 四组合计约 6,000 CPU 秒，严格改进 0 条，与 `docs/REPORT_gemini_v2.md` 里"单根重建在收敛前沿 0 改进"的结论一致。
- 每组原计划 6 个 block：第 6 个 block 的引擎进程两次都没能启动（stdout 立即 EOF、stderr 为空）。
  当时系统 commit charge 为 19.1 / 21.7 GB（主会话的 `search_data\rebuild.exe` 多进程搜索同时在跑）。
  对照实验 `--blocks 8 --seconds 3` 八个 block 全部正常，说明不是驱动脚本的确定性缺陷；根因未坐实。
  驱动现已加每 block 最多 3 次重试。
- 负载很重时 rebuild 的吞吐只有 135–203 att/s（每个 block 都是满 300 s）。
- 所有搜索都只从基线那一条程序出发，没有换过起点（见后续线索 1）。
- **未执行**：chain.exe 一轮、更长预算、公开引擎移植（原因见"停止说明"）。

复现命令：

```bash
python tools/build.py && python tools/build_dual.py
python solutions/run_search.py --exe build/rebuild.exe --pid scored_0580 --blocks 6 --seconds 300 --effort 6 --plateau 40 --seed 101
python solutions/run_search.py --exe build/dual.exe    --pid scored_0442 --blocks 6 --seconds 300 --effort 6 --plateau 40 --seed 402
```

## 公开来源扫描

工具：`solutions/scan_public.py`（递归扫描 CSV/JSON/JSONL，每个候选都用 `replay.replay` 校验后才计数）。

```bash
python -I solutions/scan_public.py --dir <下载目录> --pids scored_0580 scored_0442
```

各来源里这两题的最短合法长度（全部逐条 replay 过）：

| 来源 | scored_0580 | scored_0442 |
| --- | ---: | ---: |
| 基线 best_verified.csv | 203 | 158 |
| 2026-12-25 快照：alexchilton、ozertuu、evgendvorkin V107（123790）、ghazarosbarseghyan91、georgymamarin、ishankarnick、raunakdey07、sefacicek46 HYPERWALK（123790） | 203 | 158 |
| 2026-12-22 及更早的镜像：georgymamarin、goodpjw2008、raunakdey07、sefacicek46、zhurunda | 204（bank 205） | 158 |
| sefacicek46 public_baseline 125275 / 125276 / 125283 | 205 | 161 |
| rosswade | 207 | 166 |
| cakgwu pub_frontier / pub_live_merge | 212 | 170 |
| kmmmvs | 222 | 173 |
| konbu17 | 227 | 177 |
| sidhaarthshree | 241 | 186 |
| raunakdey07 elf_solver_programs | 264 | 215 |
| ghazarosbarseghyan91 pool.json（每题 24 条，全部合法） | 203–349 | 158–268 |

等长但不同的谱系（去重后、均 replay 通过）：

- scored_0580：长度 203 的不同程序共 **3** 条。
- scored_0442：长度 158 的不同程序共 **11** 条。

长度数据集（只有长度，无程序）：

- pawekonrad/santa-2026-pawekonrad-lengths：scored_0580=200，scored_0442=157
- yashashmathur01/santa-2026-lengths-124k：scored_0580=204，scored_0442=155
- liuzewen123/santa-2026-lengths-124053：scored_0580=203，scored_0442=158

取数方式（2026-12-25 实测可用；`kagglehub` 当时因 SSL 中断失败）：

```bash
curl -L -o ds.zip "https://api.kaggle.com/v1/datasets/download/<owner>/<slug>"   # 公开数据集可匿名下载
curl -L -o pub_frontier.csv "https://raw.githubusercontent.com/cakgwu/ElfCalculator/master/pub_frontier.csv"
```

链接：

- 讨论：<https://www.kaggle.com/competitions/santa-2026/discussion/766230>（页面为 JS 渲染，正文抓不到，只拿到搜索摘要）
- 方法综述：<https://qourat.com/research/santa-elf-calculator/index.html>
- 公开数据集镜像（GitHub，推送止于 2026-12-22）：<https://github.com/owen-49/Santa-2026---The-Elf-Calculator>
- HYPERWALK 引擎与 123790 程序集：<https://www.kaggle.com/datasets/sefacicek46/santa-2026-hyperwalk-programs-127988>
- 程序池：<https://www.kaggle.com/datasets/ghazarosbarseghyan91/santa-2026-program-pool>
- 每日 4 次更新的公开前沿：<https://www.kaggle.com/datasets/georgymamarin/santa-2026-two-program-lineages>

## 后续线索（均未验证）

1. **换起点**：0580 另有 2 条、0442 另有 10 条等长的不同程序（见上表来源）。rebuild / dual / chain
   都可以从这些谱系各自出发再跑，成本最低。
2. **HYPERWALK 公开引擎**（Apache-2.0，`hyperwalk.cpp` / `mega_lns.cpp` / `rb_wrs.cpp`）：输入就是仓库的
   block 格式，改进时输出 `R <pid> <old> <new>` 加程序。只读了头文件与 `main`（全是标准库，无系统/网络调用），
   没有编译，也没有运行。作者的按题配置：
   `--cap 2 --T 0.2 --rb 0.85 --deep 0.4` 与 `--pu0 0.035 --pu1 0.0001 --cycles 3 --rb 0.85 --deep 0.4`。
3. **谱系交叉**：hyperwalk 的 `--variants`（同题多条程序的 pfmt 文件）与 `--seed-sets`（mega_lns 输出的
   `V` 行值集合）。程序池里 0580/0442 各有 24 条谱系可当供体。
4. pawekonrad 的 200 / yashashmathur01 的 155 只是长度声明，未找到对应程序；不排除是私有解。

## 停止说明

本地搜索按协调方要求提前停止（机器卡顿）：本 worktree 启动的引擎进程已全部结束，没有残留。
