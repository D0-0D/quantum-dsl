# 例子

每个例子由一份几何文件和一份 `*.meta.yaml` 组成。几何文件是手写的 `.geo`，或者用 `lib/` 里的模板拼成的 `*.layout.yaml`。多数例子同时是测试的输入。语法见 [`../docs/grammar.md`](../docs/grammar.md)。

第一次运行从 `two_pads` 开始。想看从版图到门误差的完整流程，看 [`xmon_pair_xy`](xmon_pair_xy.md)。

## 例子清单

「怎么跑」一栏的含义：

- `build`：`build(meta, out, solve=True)`，求解一次。加 `blocks=[…]` 只解指定的 block。
- `tune`：`tune(meta, out)`，反复求解并调整版图，直到达到 meta 里的指标。
- `codesign`：`codesign(meta, out, workers=N)`，按门误差改写指标，再调版图。

网格写成「最大尺寸 / 导体边缘尺寸」，单位 µm。

### 入门

| 例子 | 是什么 | 演示什么 | 怎么跑、关键结果 |
|---|---|---|---|
| `two_pads` | 两块 80 × 80 µm 焊盘，各接一个 10 nH 的结 | 整条流程的最小例子，也是回归测试的基准（[physics §7](../docs/physics/electrostatics.md)） | `build`，单进程几分钟，内存不到 2 GB |
| `two_pads_layout` | 同一几何，用 `two_pads.layout.yaml` 里的两个 `pad` 模板拼成 | 版图写法的最小例子。GDS 和网格标签与手写版相同 | 同上 |
| `two_pads_blocks` | 同一几何分成 A、B 两个 block | `extract.blocks`，以及丢掉跨 block 互容时的警告 | `build`，不求解也能看到警告 |

### 布线、读出与自动调版图

| 例子 | 是什么 | 演示什么 | 怎么跑、关键结果 |
|---|---|---|---|
| `cpw_route_demo` | 四对 `xmon`，各用一条 3000 µm 的共面波导相连 | 自动布线的四种情形：横平竖直、绕开缺口、斜向、自动取弯曲半径（[自动布线 §8](../docs/design/auto-route.md)） | `build(…, solve=False)`，十几秒 |
| `xmon_readout` | 一个 `xmon`、一条 λ/4 读出腔、一块手写焊盘（`xmon_readout_launch.geo`） | 模板、手写几何和定长走线放进同一个模型 | `build` |
| `xmon_readout_tune` | 同一版图，4 个指标、4 个可调参数 | 自动调整版图的最小例子 | `tune`，3 次求解收敛 |
| `xmon_feedline` | 一个 `xmon`、一条 λ/2 读出腔，经 `feed_tap` 耦合到馈线 | 读出腔的线宽 κ 和比特的 Purcell 寿命（[physics §8.1](../docs/physics/circuit.md)） | `build`，8 进程约 75 秒：κ/2π = 5.8 MHz，Purcell T1 = 266 µs |
| `xmon_feedline_tune` | 同一版图，5 个指标、5 个可调参数 | 把 κ 也作为指标。容差要大于重划网格带来的波动（[physics §8.1](../docs/physics/circuit.md)） | `tune`，5 次求解收敛：κ/2π = 0.40 MHz，Purcell T1 = 1.5 ms |

### 两比特芯片

| 例子 | 是什么 | 演示什么 | 怎么跑、关键结果 |
|---|---|---|---|
| **[`xmon_pair_xy`](xmon_pair_xy.md)** | 两个直接耦合的 `xmon`，各有控制线和读出腔，共用一条馈线 | **全流程**：由门误差改写频率、非谐性和耦合，再调版图（[physics §15.4](../docs/physics/gates.md)） | `codesign`，64 核约 80 分钟：误差 1.34% → 0.22% |
| `xmon_pair` | 同类芯片，没有控制线 | 门仿真 `gates:`，以及两条读出腔共用馈线（[physics §15](../docs/physics/gates.md)） | `build`，140/10 网格：g = 19.3 MHz，ZZ = 12.1 MHz，240 ns 的 CR 门误差 1.9e-7 |
| `xmon_pair_tune` | `xmon_pair` 的版图，11 个指标、11 个可调参数 | 多比特版图的自动调整。比特间距用来调 g | `tune`，4 次求解收敛：g = 7.98 MHz，ZZ = 2.6 MHz，CR 门误差 2.9e-7 |

`xmon_pair` 的 CR 门误差不含退相干，并假定单比特修正是理想的。它不反映 ZZ，也不能与 `xmon_pair_xy` 的误差直接比较。

### 与论文器件比较

这些例子用来检验计算方法，不是设计流程的演示。

| 例子 | 是什么 | 演示什么 | 怎么跑、关键结果 |
|---|---|---|---|
| `chen_2025_cross` | Chen 等 2025 倒装芯片的十字结构：5 个比特、4 个耦合器、中心比特的读出爪，共 19 个导体 | 与实测非谐性比较，标定芯片间隙（[physics §13.2](../docs/physics/validation.md)） | `build`，约 360 万个四面体，内存约 42 GB：间隙 10 µm 时 α = −193.0 MHz，实测 −192.4 ± 5.9 MHz |
| [`chen_2025_cross_gate`](chen_2025_cross_gate.md) | 同一版图，指定 Q11 的频率和一个 20 ns 的 X 门 | 只调结能，再仿真单个比特的门 | `tune`，1 次求解：DRAG 误差 3.8e-8 |
| `chen_2025_3x3` | 同一器件的 3 × 3 阵列：9 个比特、12 个耦合器，不画读出 | 用模板拼阵列，按「比特—耦合器—比特」分 block 求解 | `build(…, blocks=["H01"])`，8 进程约 10 分钟。整片约 900 万个四面体，要上云 |
| `chen_2025_3x3_hand` | 几何相同，12 个耦合器改用手写的 `chen_2025_3x3_bars.geo` 和 `chen_2025_3x3_bar_macros.geo` | 手写步骤用 `connect:` 接到模板的端口（[grammar §4.1](../docs/grammar.md)） | 同上 |
| `sung_2021_device` | Sung 等 2021 可调耦合器件的简化版图，尺寸按论文的电容调过 | 三个比特的总电容与论文比较，也是需要大内存的求解测试（[physics §12](../docs/physics/validation.md)） | `build`，80/2 网格，内存峰值 154 GB：总电容是论文值的 0.94–0.97 倍 |
| `sung_2021_xmon` | 同一器件，按论文照片量出的真实形状，不调参数 | 不调参数的预测能做到什么程度 | `build`，80/2 网格：总电容是论文值的 0.87 / 0.70 / 0.87 倍，与论文不符 |
| `sung_2021_xmon_traced` | 同一照片的逐点描摹，由 `tools/micrograph_to_geo.py` 生成 | 检验上一个例子的参数化损失了多少 | `build`，内存峰值 168 GB |

论文 Chen 等 2025 是 Nat. Phys. 21, 1489，Sung 等 2021 是 PRX 11, 021058。

### 供工具和其他例子使用的文件

| 文件 | 用途 |
|---|---|
| `two_pads_eigen`、`two_pads_eigen_leads` | `tools/eigen_check.py` 的输入，比较静电方法与全波本征模（[physics §8.3](../docs/physics/circuit.md)） |
| `gambetta2011/` | Gambetta 等 2011 图 5(b) 的脉冲参数与核对结果，由 `tools/check_fig5.py` 读取（[physics §15.3](../docs/physics/gates.md)） |
| `qlib.geo` | 手写 `.geo` 用的宏库，Sung 的例子 `Include` 它 |
| `lib/` | 版图模板，见下一节 |

## `lib/` 模板

一个模板由两个同名文件组成。`<名字>.geo` 在局部坐标里画几何，`<名字>.yaml` 声明参数、导体、端口和结。各参数的含义和默认值写在 `.yaml` 里，语法见 [grammar §4.2](../docs/grammar.md)。

| 模板 | 类型 | 画什么 | 端口 | 用在 |
|---|---|---|---|---|
| `pad` | 放置 | 矩形焊盘。`h` 取长时可作馈线 | E / N / W / S | `two_pads_layout`、`xmon_feedline`、`xmon_pair`、`xmon_pair_xy` |
| `xmon` | 放置 | 接地 Xmon、蚀刻区和结。可选读出桨（`ro`，默认画）和控制线开路端（`xy`，默认不画） | RO、XY | 全部 `xmon_*`、`cpw_route_demo` |
| `feed_tap` | 放置 | 读出腔与馈线之间的耦合焊盘。`tap_h` 调 κ | T | `xmon_feedline`、`xmon_pair`、`xmon_pair_xy` |
| `launch` | 放置 | 引线焊盘，渐变到共面波导的宽度 | P | `xmon_pair_xy` |
| `disc_transmon` | 放置 | 圆盘切成两半的浮动比特，四个可选的耦合爪 | E / N / W / S | `chen_2025_*` |
| `readout_claw` | 放置 | 圆盘比特的读出爪和一段引线 | 无 | `chen_2025_cross` |
| `bar_coupler` | 连接 | 浮动耦合器：横条、五边形板和两者之间的结 | 两端由 `from`、`to` 指定 | `chen_2025_3x3`、`chen_2025_cross` |
| `cpw_meander` | 连接 | 定长蛇形共面波导，两端口必须正对 | 同上 | `xmon_readout` |
| `cpw_route` | 连接 | 自动布线的共面波导，两端口不必正对，可定长（[算法](../docs/design/auto-route.md)） | 同上 | `cpw_route_demo`、`xmon_feedline`、`xmon_pair`、`xmon_pair_xy` |

`cpw_macros.geo` 是共面波导的宏库，供 `cpw_meander`、`cpw_route`、`disc_transmon` 和 `readout_claw` 使用。

```yaml
templates: [lib]
steps:
  - {template: xmon, name: Q1, at: [0, 0], layers: {metal: m1, jj: jj}, E_J: 12.2GHz}            # 放置: at / rot / mirror
  - {template: cpw_meander, name: R1, from: Q1.RO, to: F0, params: {gap: 6},                     # 连接: from / to
     length: {mode: quarter_wave, f_r: 7GHz, film_nm: 200}}
```

- `layers` 把模板里的层名对应到 meta 的 `layers:` 表。
- 带结的模板必须给出 `E_J`、`L_J` 或 `squid` 中的一个。程序据此自动生成比特条目。
- 读出桨和耦合爪画了就必须有走线接上，否则报错。不需要时用 `params: {ro: 0}` 或 `{claw_W: 0}` 关掉。

写新模板时，从最接近的一个改起：

| 要画的 | 参考 | grammar |
|---|---|---|
| 单个导体 | `pad` | §4.2.1 |
| 导体加蚀刻区、结和可选部件 | `xmon` | §4.2.4 |
| 两端口之间的定长走线，或带结的耦合器 | `cpw_meander`、`bar_coupler` | §4.2.5 |
| 多个导体加多个可选部件 | `disc_transmon` | §4.2.6 |
| 可复用的宏 | `cpw_macros.geo` | §4.2.7 |

## 运行

在仓库根目录执行：

```bash
P=~/miniconda3/envs/qdsl313/bin/python
export PYTHONPATH=src

# 只生成 GDS、预览图、网格和 Palace 配置, 几秒
$P -c "from quantum_dsl import build; print(build('examples/two_pads.meta.yaml', 'build/two_pads'))"

# 求解, 得到电容矩阵和比特参数
PALACE_BIN=/path/to/palace $P -c "from quantum_dsl import build; \
  r = build('examples/two_pads.meta.yaml', 'build/two_pads', solve=True); \
  print(r['capacitance'].maxwell_fF); print(open(r['results']).read())"

# 版图例子只解一个 block, 结果在 build/chen/block_H01.results.yaml
QDSL_PALACE_NP=8 PALACE_BIN=/path/to/palace $P -c "from quantum_dsl import build; \
  build('examples/chen_2025_3x3.meta.yaml', 'build/chen', solve=True, blocks=['H01'])"
```

第二条命令的预期结果：电容矩阵约为 `[[24.53, -1.95], [-1.95, 24.54]]` fF，两个 `f01_GHz` 都约为 9.40，`g_MHz` 约为 373。

Sung 的例子要在 384 GB 内存的机器上求解。`tools/palace_remote.sh` 可以作为 `PALACE_BIN`，把求解转到远程机器：

```bash
QDSL_RUN_PALACE_SUNG=1 PALACE_BIN=tools/palace_remote.sh QDSL_REMOTE_HOST=<主机> QDSL_PALACE_NP=32 \
  $P -m pytest tests/test_live.py -k sung -q
```

## 写自己的例子

优先用版图写法（grammar §4）：

1. 从 `lib/` 里选模板，写 `<名字>.layout.yaml`。
2. 写 `<名字>.meta.yaml`，用 `layout:` 指向版图，并给出 `layers:` 表。
3. 模板里没有的形状，先用手写的 `geo:` 步骤补上，例如 `xmon_readout_launch.geo`。常用的再做成模板。

全部手写时（grammar §2）：

1. 在 `.geo` 里给每块面命名：`Physical Surface("role::layer::component::primitive")`。`component` 是导体的名字。浮动比特的两块焊盘是两个导体，名字必须不同。
2. 照 `two_pads.meta.yaml` 写 meta 文件。芯片上有地平面时可以用 `solver: {outer_boundary: open}`。

两种写法都先用 `solve=False` 检查 GDS 和网格，再求解。正式报告数值之前至少比较两档网格（[physics §6](../docs/physics/electrostatics.md)）。
