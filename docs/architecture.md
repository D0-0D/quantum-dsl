# 代码结构

本文面向要修改代码的人，说明数据怎样流过各个模块、模块之间怎样依赖、对外有哪些函数、`build()` 会写出哪些文件，以及几条设计约定。计算方法的依据见 [`physics.md`](physics.md)，输入文件的写法见 [`grammar.md`](grammar.md)。

## 1. 概述

quantum_dsl 用两类文件描述一块超导量子芯片。一类是几何：Gmsh 的 `.geo` 文件，或者由 template 拼成的 layout 文件 `*.layout.yaml`，长度单位是微米。另一类是 meta 文件 `*.meta.yaml`，写材料、仿真区域、网格尺寸、约瑟夫森结的参数和 target。

调用一次 `build()`，软件会生成流片用的 GDS 版图和静电仿真用的三维网格，调用 Palace 求出各导体之间的电容矩阵，再由电容矩阵算出比特的充电能 E_C、跃迁频率 f01、非谐性 α 和比特之间的耦合强度 g。在此基础上还可以按 target 自动调整版图参数，以及仿真量子门的误差。

整个软件是一个纯 Python 包，只提供函数接口，没有命令行工具。

## 2. 数据流

```
  几何文件 (.geo 或 .layout.yaml)  ──┐
                                     ├─► build_gds ─────► <名字>.gds 和预览图 <名字>.gds.png      第 1 步
  参数文件 (.meta.yaml) ─────────────┤
                                     ├─► build_mesh ────► <名字>.msh                             第 2 步
                                     │        │
                                     │        └─► palace_config ─► <名字>.json                   第 3 步
                                     │                  │
                                     │        运行 Palace ─► postpro/terminal-C.csv
                                     │                  │
                                     │        parse_capacitance ─► 电容矩阵                      第 4 步
                                     │                  │
                                     └─► solve_circuit_model ◄──┘                               第 5 步
                                              │
                                        results.yaml, manifest.yaml
                                              │
                                        simulate_gates ─► results.yaml 的 gates 段              第 6 步
```

第 1 到 3 步不需要 Palace，几秒钟就能完成。第 4、5 步只在调用 `build(..., solve=True)` 时执行。第 6 步只在 meta 文件里写了 `gates:` 时执行；也可以对已有的结果文件单独调用 `simulate_gates`，不必重新做电磁仿真。

几何来自 layout 文件时，`compile_layout` 先把 template、手写的 `.geo` 片段和 port 之间的连线按顺序画进同一个 gmsh 模型，得到一个 `Layout` 对象。之后的步骤把它当作几何文件使用。`compile_layout` 同时生成比特列表和读出腔列表，所以用 template 拼出来的版图不必在 meta 文件里手写这些条目。

meta 文件里写了 `extract.blocks` 时，芯片被分成几个 block 分别求解。各 block 的电容矩阵可以用 `assemble()` 合并成一个。

`tune()` 在 `build()` 之上循环：每一轮修改版图参数、重新求解，直到 target 全部满足。

`codesign()` 在 `tune()` 之上再循环一层：版图达到 target 后，用求得的电容矩阵标定两比特芯片上的门，算出总误差，再对器件参数求梯度，改写 target，回到 `tune()`，直到门误差不再改善。

## 3. 导体的命名

`.geo` 文件里每个有意义的面都有一个名字，由 `::` 分隔的四段组成：`role::layer::component::primitive`。

| 段 | 取值 | 用途 |
|---|---|---|
| `role` | `metal`、`ground`、`jj` | `metal` 是参加仿真的导体；`ground` 是接地的金属；`jj` 是约瑟夫森结，画进 GDS 但不参加静电仿真 |
| `layer` | 整数或标识符 | 决定这个面画到 GDS 的哪一层 |
| `component` | 标识符 | 导体名 |
| `primitive` | 标识符 | 只起注释作用 |

导体名把所有步骤串在一起。电容矩阵的行和列、meta 文件里比特引用的导体（`island` 或 `islands`）、划分 block 时每块包含的导体（`extract.blocks[].components`）、合并电容矩阵时的节点，用的都是 `component` 这一段。

名字相同的面属于同一块导体，仿真时合并成一个 terminal。因此导体名对应的是一块连通的金属，而不是一个器件。floating transmon 有两块金属，要起两个导体名，例如 `QB1_t` 和 `QB1_b`，再在 meta 文件里用 `islands: [QB1_t, QB1_b]` 说明它们组成一个比特。如果两块金属用了同一个名字，它们会被当成一块，相当于把结短路，算出的电容是错的，程序无法发现这种错误。

电容矩阵的行列顺序是所有 `metal` 导体名按字典序排列的结果，保存在 `Mesh.labels` 里。Palace 配置里的 terminal 编号、读取结果时的标签、电路计算时的标签都按它对齐。

## 4. 模块

源码在 `src/quantum_dsl/`，共 20 个文件，约 6600 行。下面按用途分组。表中「需求」一列是 [`SPEC.md`](SPEC.md) 里对应条目的名字。

读取输入：

| 模块 | 功能 | 需求 |
|---|---|---|
| `errors.py` | 定义唯一的异常类 `QuantumDslError`，所有可以预见的错误都抛它 | import 纯度 |
| `units.py` | `parse_length` 把带单位的长度转成微米；`parse_quantity` 把带单位的物理量转成国际单位制 | 单位 |
| `geo.py` | `load_geo` 读入几何，返回所有已命名的面和包围盒；`parse_physical_name` 检查四段式名字 | .geo 加载 |
| `_gmsh.py` | 管理 gmsh 的会话，提供 `geo_model()` 上下文管理器 | — |
| `meta.py` | `load_meta` 读入 meta 文件，检查每一级的键名，把结参数换算成数值 | meta 加载、targets、tune、门仿真、门误差闭环 |
| `cells.py` | `rounded_polygon` 给多边形倒圆角；`emit_geo` 生成 `.geo` 文本 | 圆角 cell |

生成版图：

| 模块 | 功能 | 需求 |
|---|---|---|
| `layout.py` | `compile_layout` 读入 layout 文件和 template，按步骤放置 template、连接 port、插入手写几何，并检查短路、未连接的面等错误；最后按层表把各层抬到自己的高度 | 版图编排、自动布线 |
| `route.py` | `plan_cpw` 在两个 port 之间规划共面波导走线；`auto_radius` 求能走通的最大弯曲半径。只做几何计算。算法见 [`design/auto-route.md`](design/auto-route.md) | 自动布线 |

生成输出文件和求解：

| 模块 | 功能 | 需求 |
|---|---|---|
| `gds.py` | `build_gds` 把面写成 GDS；`render_gds_png` 画预览图，载片金属画在比特片金属下面 | GDS |
| `mesh.py` | `build_mesh` 建立仿真区域（倒装芯片含两片介质），把各层导体面放到层高度并 imprint 进芯片与真空的交界面，设置网格尺寸，生成网格 | 网格 |
| `palace.py` | `palace_config` 生成 Palace 配置；`parse_capacitance` 读取电容矩阵 | Palace |
| `build.py` | `build` 依次调用以上各步，运行 Palace，核对 target，写结果文件；`converge` 做网格收敛检查 | build 编排、划分 block、网格收敛、targets |

电路计算及之后的步骤：

| 模块 | 功能 | 需求 |
|---|---|---|
| `circuit_model.py` | `solve_circuit_model` 由电容矩阵计算比特、耦合、读出腔的参数；另有 transmon 能级的数值对角化、静态 ZZ、谐振腔等效电路、色散位移等函数 | 电路模型、子系统、读出链路 |
| `assemble.py` | `assemble` 合并划分 block 求得的电容矩阵 | 拼装 |
| `cpw.py` | `lumped_cpw`、`guided_wavelength` 计算共面波导的特征阻抗、波长和单位长度参数 | CPW |
| `tune.py` | `tune` 按 target 反复调整版图参数 | tune |
| `gates.py` | `simulate_gates` 仿真单比特 X 门和两比特 CR 门，给出门误差 | 门仿真 |
| `codesign.py` | `codesign` 在版图优化和门误差之间循环，按门误差改写频率、非谐性、耦合三类 target；另有两比特门的快速传播、标定和器件参数优化 | 门误差闭环 |
| `drive.py` | `voltage_drive` 从指定电压端口和浮动结的 Maxwell 矩阵求有符号逆电容、电压系数 | 只用于核对 `circuit_model` 的 `network` 段 |

### 模块之间的依赖

```
errors          被所有模块使用
units           被 meta、tune 使用
circuit_model   被 meta、assemble、build、tune 使用
geo             被 cells、gds、mesh、layout 使用
_gmsh           被 geo、gds、mesh、layout 使用
cpw             被 layout 使用（按频率确定连线长度）
route           被 layout 使用（自动布线 template）
gds、mesh、palace、layout、meta、circuit_model   被 build 使用
build、meta、circuit_model、units                被 tune 使用
gates           被 build、tune、codesign 使用
tune            被 codesign 使用
```

模块顶层的 import 没有循环。`circuit_model` 处理孤立导体时需要 `assemble`，这个 import 写在函数内部。

第三方库都在用到它们的函数内部才 import：gmsh、gdstk、PIL、shapely、numpy、supergrad、jax、scipy、threadpoolctl。模块顶层只 import 了 yaml。

## 5. 对外的函数

下表列出 `import quantum_dsl` 后可以直接使用的函数。

| 函数 | 返回 | 说明 |
|---|---|---|
| `parse_length(v)` | 微米数 | `"0.5mm"` 得 `500.0`；不带单位的数按微米算 |
| `parse_quantity(s)` | 国际单位制的数 | `"10nH"` 得 `1e-8`；不带单位报错 |
| `load_geo(source)` | `Geo` | `source` 是 `.geo` 路径或 `Layout` |
| `load_meta(path)` | `Meta` | 文件路径已按 meta 文件所在目录解析 |
| `compile_layout(meta)` | `Layout` | meta 文件须有 `layout:` 和 `layers:`；所有版图检查在这一步完成 |
| `build_gds(source, meta, out)` | 文件路径 | |
| `render_gds_png(gds_path, out, jj_layers=(), px_per_um=None, bbox=None, carrier_layers=())` | 文件路径 | 默认长边 2000 像素 |
| `build_mesh(source, meta, out)` | `Mesh` | 网格为空时报错 |
| `palace_config(mesh, meta, out, output="postpro")` | 字典 | 同时写出 JSON 文件 |
| `parse_capacitance(postpro_dir, labels)` | `Cap` | 结果里有 NaN 或无穷大时报错 |
| `solve_circuit_model(labels, maxwell_fF, junctions, resonators=(), ports=(), floating=())` | `CircuitModelResult` | 包含比特、耦合、读出腔、读出四组结果 |
| `build(meta, out, solve=False, blocks=None, *, gates=True)` | 字典 | 见第 6 节 |
| `converge(meta, out, scales=(1.0, 0.6))` | 字典 | 各档网格分别求解，比较最细的两档 |
| `tune(meta, out)` | 字典 | meta 文件须有 `layout:`、`targets:`、`tune:` |
| `simulate_gates(hamiltonian, gates)` | 列表，每个门一项 | 需要安装可选依赖 `.[gates]` |
| `codesign(meta, out, workers=1, resume=False)` | 字典 | meta 文件须有 `targets:`、`tune:`、`codesign:`；需要 `.[gates]`。`workers` 是标定与优化用的进程数，调用脚本要有 `if __name__ == "__main__":` |
| `assemble(cells, keep)` | `AssembledMatrix` | `keep` 里的名字拼错时报错 |
| `lumped_cpw(...)`、`guided_wavelength(...)` | 共面波导参数 | 注意这两个函数的长度单位是米，频率单位是赫兹 |
| `resonator_lumped_lc(f_res_hz, z0_ohm, mode)` | `(C_r, L_r)` | `mode` 取 `half_wave` 或 `quarter_wave` |
| `dispersive_shift_hz(g, f_r, E_C, E_J)` | 色散位移，赫兹 | 能量用焦耳；腔频与某个比特跃迁重合时报错 |
| `transmon_from_spectrum(f01, α)` | `(E_C, E_J)` | 由频率和非谐性反推 |
| `rounded_polygon(points, radius_um)` | 顶点列表 | |
| `emit_geo(cells)` | `.geo` 文本 | |

另外还导出了异常类 `QuantumDslError`、函数 `parse_physical_name`、物理常数 `ELEM_CHARGE`、`H_PLANCK`、`HBAR`、`FLUX_QUANTUM_REDUCED`，以及数据类型 `Geo`、`Physical`、`Meta`、`Mesh`、`Cap`、`Layout`、`Port`。

下面几个函数没有在顶层导出，要从子模块里取：`route.plan_cpw`、`route.auto_radius`、`circuit_model.transmon_levels_hz`、`circuit_model.static_zz_hz`、`cpw.complete_elliptic_k`。

## 6. `build()` 写出的文件

```
<输出目录>/
├── <名字>.gds              GDS 版图（参数文件里给了图层对应关系时才有）
├── <名字>.gds.png          GDS 预览图
├── <名字>.msh              网格，坐标单位微米
├── <名字>.json             Palace 配置
├── manifest.yaml           每个输入文件和输出文件的路径与 sha256
├── block_<块名>.geo/.msh/.json     划分 block 时每个 block 一套; 用 layout 文件时没有 .geo
├── postpro/                solve=True 时 Palace 的输出，电容矩阵在 terminal-C.csv
├── postpro_block_<块名>/   按 block 求解时各 block 的 Palace 输出
├── results.yaml            solve=True 时的计算结果
└── block_<块名>.results.yaml       按 block 求解时各 block 的计算结果
```

其中 `<名字>` 是几何文件或 layout 文件的文件名去掉扩展名。打开 AMR（`solver.amr`）时，每一轮的中间结果在 `postpro/iterationK/` 下，最终结果在 `postpro/` 下。

`results.yaml` 的结构：

```yaml
capacitance: {labels: [A, B], maxwell_fF: [[..],[..]], mutual_fF: [[..],[..]]}
hamiltonian:
  method: lumped_oscillator_inverse_cap
  qubits:    [{name, islands, C_sigma_fF, E_C_GHz, E_J_GHz, f01_GHz, anharmonicity_MHz, EJ_over_EC,
               f01_exact_GHz, anharmonicity_exact_MHz[, T1_port_us]}, ...]
  couplings: [{qubit_a, qubit_b, beta, g_MHz, zz_MHz}, ...]
  resonators: [...]        # meta 文件里有读出腔时
  readout:    [...]        # 同上
subsystems:  [...]         # meta 文件里写的或版图生成的附加记录
validation:                # meta 文件里有 targets: 时
  {source, passed, checks: [{qubit | pair, field, expected, tol, actual, deviation, pass}, ...]}
gates:                     # meta 文件里有 gates: 时
  - {name, kind: x_drag, t_gate_ns, levels, qubit, f01_GHz, anharmonicity_MHz, error, leakage, gaussian_error,
     amp, drag_beta, beta_first_order, lambda1, detuning_MHz[, drag_gamma, drag_start][, max_error, pass]}
  - {name, kind: cr, t_gate_ns, levels, control, target, ramp_ns, error, leakage, zz_static_MHz, detuning_MHz,
     drive_MHz, drive_first_order_MHz, drive_detuning_MHz, coupling_J_MHz[, max_error, pass]}
```

`build()` 的返回值是一个字典，包含上述文件的路径。键有 `gds`、`gds_png`、`mesh`、`config`、`manifest`，视情况还有 `layout`、`blocks`、`capacitance`、`results`。另有一项 `circuit_model`，是 meta 文件里的电路条目与版图自动生成的条目合并后的结果。

按 block 求解时，`build(blocks=[...], solve=True)` 逐个 block 求解并写出各 block 的结果文件。把各 block 的电容矩阵合并成整个芯片的矩阵再计算电路参数，需要调用方自己调用 `assemble()` 和 `solve_circuit_model()`。

## 7. 设计约定

**`import quantum_dsl` 不加载重型库。** gmsh、gdstk、shapely 等只在用到它们的函数内部 import。有一条测试在子进程里检查这一点。

**长度单位只换算一次。** 软件内部和 GDS 文件一律用微米。微米到米的换算只发生在 Palace 配置的 `Model.L0 = 1e-6` 这一处。不要用缩放几何的办法来换单位，那样会重建全部几何，可能损坏它。

**gmsh 会话在整个进程里只初始化一次，不关闭。** `.geo` 里用 `Macro` 定义的宏在 gmsh 进程里一经定义就无法清除。如果关闭会话再重开，或者调用 `clear()`，防止重复引入的标记变量会被清掉，而宏定义还在，第二次读同一个宏文件就会报重复定义的错。所以每次读几何都在同一个会话里新建一个模型，用完后只删除这个模型。由此带来一个要求：gmsh 的选项是全局的，每个用到 gmsh 的函数都要自己把所依赖的选项设好，不能假定别的函数留下了什么值。

**输入有问题时抛出异常。** 包括 meta 文件里有不认识的键、面的名字不合格式、有导体没被任何比特或读出腔引用、`assemble` 的 `keep` 里名字拼错、结果里有 NaN 或无穷大。没被引用的导体如果当成接地处理，经过它的耦合会从结果里消失，所以也在此列。电容矩阵求逆之前检查它是否对称，不对称的程度超过 1e-6 时报错，不做对称化。

**导体面的高度只写在层表里。** 几何步骤都在 z = 0 平面里画，`layers.<id>.z_um` 决定这一层在比特片表面还是载片表面。`_gmsh.place_faces` 负责移动，layout 在收尾时调用，手写 `.geo` 在 `build_mesh` 里调用。需要高度的地方一律用 `Meta.layer_z_um`。

**不做推断。** `assemble` 要求调用方明确列出保留哪些导体。划分 block 时，meta 文件里列出的导体与几何里实际存在的导体不一致就报错。

**测试的参考值来自物理和解析公式。** 不要把别的软件的输出当作参考值，那样会把那个软件的错误也固定成需求。

## 8. 与旧版本（v3 分支）的区别

| | v3 | 现在 |
|---|---|---|
| 运行环境 | Python 3.10，依赖 qiskit_metal | Python 3.13 及以上，不依赖 qiskit_metal |
| 几何输入 | `.metal.yaml`、`.geo`，以及用 YAML 描述几何图形的 template | `.geo`，以及由「局部坐标的 `.geo` 加 yaml 接口」构成的 template 拼成的 layout 文件 |
| 金属的表示 | 2 微米厚的板，从真空里挖去 | 没有厚度的面，imprint 在衬底与真空的交界面上 |
| 网格的长度单位 | 米 | 微米，由 `Model.L0` 换算 |
| meta 文件 | 多层嵌套的键 | 扁平的键，格式标识 `quantum-dsl/meta/1` |
| floating transmon | 不支持 | 支持 |
| 合并划分 block 电容矩阵 | 自动推断保留哪些导体 | 调用方明确列出 |
| 共面波导公式 | 特征阻抗和波长不含动态电感 | 由总电感算出，各量自洽 |
