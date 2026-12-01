# 项目现状

更新于 2026-12-02。代码从提交 `3abdc30`（2026-10-30）之后没有改动，之后只改了文档。

开始工作前先读本文和 [`plan.md`](plan.md)。运行环境与必须遵守的约束写在 `AGENTS.md`。本文只说明现在有什么、到哪里看细节；推导和完整数据在所指的文档里。

## 1. 已有的功能

| 功能 | 完成时间 | 代码 | 详细说明 |
|---|---|---|---|
| 基本流程：由 `.geo` 和 meta 文件生成 GDS、网格，调用 Palace 求电容矩阵，再算出比特参数 | 08-26（v4.0） | `build.py` 及各模块 | `docs/architecture.md`、`docs/SPEC.md` |
| 用 template 拼版图：`*.layout.yaml` 里放置 template、连接 port，也可以插入手写的 `.geo` | 09-12 | `layout.py`、`examples/lib/` | `docs/grammar.md` §4、`docs/design/component-library.md` |
| 共面波导自动布线（template `cpw_route`）：在给定区域内连接两个 port，可指定总长度 | 09-18，10-01 补充 | `route.py` | `docs/design/auto-route.md` |
| target 核对（`targets:`）和网格收敛检查（`converge()`） | 09-24 | `build.py` | `docs/SPEC.md` §4.2、§4.5 |
| 读出电路：读出腔、feedlineport 进入电路模型，给出 g、χ、κ、Purcell 寿命；比特能级改用数值对角化的精确值 | 10-04，10-14 补充 | `circuit_model.py` | `docs/physics.md` §8.1 |
| 按 target 自动调整版图（`tune:`），每轮做一次电磁仿真 | 10-04 | `tune.py` | physics §8.1、grammar §3.5 |
| 静态 ZZ 耦合，可作为 target | 10-28 | `circuit_model.py` | physics §8.2 |
| 门仿真：单比特 DRAG X 门、两比特 CR 门的门误差（需安装可选依赖 `.[gates]`） | 10-28 | `gates.py` | physics §15、grammar §3.6 |
| Palace AMR（`solver.amr`） | 10-29 | `palace.py` | physics §6、§14 |

`tools/` 目录下还有几个单独运行的脚本，不属于上面的流程：

| 脚本 | 用途 | 说明 |
|---|---|---|
| `gambetta2011.py` | 逐图复现 Gambetta 等 2011 的 DRAG 论文 | physics §15.1 |
| `crosstalk_1q.py` | 有 spectator qubit 时的单比特门误差 | physics §15.2 |
| `eigen_check.py` | 用 Palace eigenmode 求解核对静电方法算出的频率 | physics §8.3 |
| `route_gallery.py` | 批量画出自动布线 的各种情形，调试用 | — |
| `micrograph_to_geo.py` | 从显微照片描出版图 | `docs/report/Aug27/04` |
| `palace_remote.sh` | 让 `PALACE_BIN` 指向远程机器上的 Palace | — |

## 2. 例子与验证结果

| 例子 | 结果 | 详细说明 |
|---|---|---|
| `two_pads`（两个焊盘，回归测试用） | 电容矩阵与参考值 `[[24.5324,-1.9472],[-1.9472,24.5353]]` fF 相差小于 2%；求解 123 秒，重复运行结果逐位相同 | physics §7 |
| `sung_2021_device`（Sung 等 2021 的器件，几何经过调整） | 总电容是论文值的 0.940–0.969 倍，在 ±8% 容差内；比特与耦合器的 β 偏大 8%，在 ±20% 容差内 | physics §12 |
| `sung_2021_xmon`（同一器件，按照片量出的真实版图，没有调整参数） | 三个总电容是论文值的 0.874、0.701、0.873 倍，β 偏大 12–17%，与论文不符。这个例子不设通过条件 | `docs/report/Aug27/04` §8 |
| `chen_2025_cross`（Chen 等 2025，中心比特加四周各一个比特，19 个导体） | flip-chip 间隙 d = 10 µm 时，中心比特的非谐性算出 −193.0 MHz，实测 −192.4 ± 5.9 MHz，由此反推 d = 9.9 ± 0.7 µm。比特与耦合器的耦合 85–97 MHz（设计值 90），比特之间 7.6 MHz（设计值 5） | physics §13.2 |
| Chen 的「比特—耦合器—比特」单个 block | 论文补充材料里的电容表，相当于我们的几何在 d 为 15–20 µm 时的结果，与上一行的 d ≈ 10 µm 不一致，所以这张表只能做量级上的比较 | physics §13.2 |
| `chen_2025_3x3`（3×3 阵列，42 个导体）。注意这一行还是旧几何的数字，没有重算 | 角、边、中心比特的 E_C 为 218.1、216.3、214.5 MHz；相邻比特耦合 3.7 MHz，对角方向 0.03–0.05 MHz | physics §13.1 |
| `xmon_readout_tune`、`xmon_feedline_tune`、`xmon_pair_tune`（自动调整版图） | 分别有 4、5、11 个 knob，用了 4、6、7 次电磁仿真达到全部 target；第一个用时 51 秒，第三个 422 秒 | physics §8.1 |
| `xmon_pair` 的门仿真 | 原始版图：X 门误差约 1e-8，240 ns 的 CR 门误差 8.3e-7，但静态 ZZ 高达 13.1 MHz。调整后的版图：CR 门误差 7.7e-5，ZZ 为 2.7 MHz | physics §15 |
| 复现 Gambetta 等 2011 | 第 III 节高斯脉冲的误差算出 0.1979、0.01596、0.003041，论文为 0.198、0.0160、0.0030；图 2–5、7–9 逐图复现 | physics §15.1 |
| SQuADDS 数据库里的 WM1 芯片（在仓库之外做的，2026-10） | 用公开版图预测 6 个比特的参数并与实测比较，数字见结题报告 4.2 节和图 4 | `.agents/personal/compare/squadds/` |

## 3. 做设计决定时需要知道的结论

**门误差不反映 ZZ 耦合。** 门误差很低的版图，ZZ 可能很大（见上表 `xmon_pair`）。因此已经决定：自动调整版图时不以门误差为 target；选耦合强度时要把 ZZ 也列为 target。`xmon_pair_tune` 结果里 2.67 MHz 的 ZZ 主要来自频率安排：|11⟩ 和 |02⟩ 两个能级只差 48 MHz。同样的原因使得有相邻比特时，单比特门误差停在 1e-2 降不下去。所以安排比特频率时要检查一个比特的 f01 与相邻比特的 f12 是否太近（physics §15.2）。

**重新划分网格会让结果波动。** 在演示用的较粗网格（最大尺寸 200 µm、导体边缘 20 µm）上，把几何平移很小的距离重新求解，κ 的波动约 5%，χ 约 3%，总电容约 0.3%。自动调整版图时，允许偏差 `tol` 至少要取波动的 2 倍，否则不收敛（physics §8.1）。

**已知的系统偏差。**

- two_pads 的参考值本身比网格无限细时的结果大约 1.6%（physics §6）。
- 由静电结果算出的非谐性，绝对值比 eigenmode 求解的结果大约 5%，原因是没有计入结以外的几何电感（physics §8.3）。
- 近似公式 α = −E_C 在 E_J/E_C = 50 时偏差 15%。需要准确值时用结果里带 `_exact` 的字段。

**Chen 2025 器件。**

- 最初的几何是从低分辨率图片量的，而且比例尺读错了，整体偏小约 22%。2026-10-14 已按 arXiv 原图重新测量，template 和三个例子都改过了（`docs/design/paper-chen2025-geometry.md` §3.3）。
- 按 block 求解时，block 内比特伸向 block 外耦合器的 coupling claw 会被去掉，带多只 claw 的比特因此少算电容：三只 coupling claw 约 5.7 fF，readout claw 约 2.6 fF。
- 读出焊盘、四分之一波长的 meander 读出腔、另一片芯片上的走线都没有画。

**四分之一波长读出腔与 feedline 的耦合。** 实际器件里这种耦合多发生在腔的短路端附近，以电感耦合为主，静电仿真算不出来。template `feed_tap` 只适用于半波长腔，或四分之一波长腔的开路端。

**两个容易出错的地方。**

- OpenBLAS 多线程会让 24 维以上的矩阵指数计算慢约 500 倍。代码里已经用 `threadpool_limits(1, "blas")` 限制为单线程。
- 教科书里的 ZZ 公式假定 λ² = 2，而 transmon 实际约为 1.90，直接套用会偏 4%。

## 4. 怎么运行

**测试。**

```bash
~/miniconda3/envs/qdsl313/bin/python -m pytest tests/ -q
```

共 103 条，98 条通过，5 条跳过，约 5 分钟。跳过的 5 条需要 Palace。

**Chen 例子在本机的耗时。** 读入版图 0.7 秒，生成 GDS 1 秒，单个 block 的网格 22 秒。只求解一个 block 时写 `build(m, out, solve=True, blocks=["H01"])`，8 个进程约 10 分钟。不写 `blocks=` 会先生成整个芯片的网格，约 900 万个四面体。

**在云服务器上求解。** 用的机器是 c24a1（64 核，128 GB 内存），上面装了 Palace 0.16，没有 gmsh。步骤：

1. 本机运行 `build(..., solve=False)`，得到网格文件和 Palace 配置。
2. 用 `rr -p` 把文件传到服务器。
3. 在服务器上运行 `palace -np N <配置文件>`。以 root 运行时要设 `OMPI_ALLOW_RUN_AS_ROOT=1`。
4. 用 `rr -f` 把 `postpro/` 目录取回本机。
5. 本机调用 `parse_capacitance` 和 `solve_circuit_model` 算出电路参数。

内存需求大约是每一百万个未知量 8.5–10 GB。十字例子（网格最大尺寸 100 µm、导体边缘 4 µm）有 334 万个未知量，用时 19 分钟，内存 28 GB。3×3 整片有 812 万个未知量，内存 65 GB（physics §14）。

**sung 的求解测试。** 内存峰值 154 GB，128 GB 的机器会内存不足，要用 384 GB 的机器：

```bash
QDSL_RUN_PALACE_SUNG=1 PALACE_BIN=tools/palace_remote.sh QDSL_REMOTE_HOST=<主机> QDSL_PALACE_NP=32 \
  ~/miniconda3/envs/qdsl313/bin/python -m pytest tests/test_live.py -k sung -q
```

## 5. 等用户决定的事

详见 [`plan.md`](plan.md) 第一节，共六项：ZZ 的上限和频率安排规则、Chen 3×3 是否按新几何重算、是否废弃 template `cpw_meander`、相邻比特是否写进 `gates:`、自动布线 连接两个焊盘时导体怎么命名、Chen 的读出焊盘是否画进版图。

## 6. 文档在哪

- `docs/README.md`：全部文档的目录。
- `docs/physics.md`：计算方法与依据的索引，正文在 `docs/physics/`。
- `docs/report/`：三个阶段的汇报材料。结题报告是 `docs/report/结题报告/report.md`，里面的数字对应提交 `3abdc30`。
- `.agents/chen-evidence/`、`.agents/xmon-evidence/`：求解的原始输出。
- `.agents/personal/README.md`：个人备忘，只在本地，不进仓库。
