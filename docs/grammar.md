# 语法参考：`.geo`、`*.meta.yaml`、`*.layout.yaml` 与 template

本文是输入文件的语法参考，供写 layout、写 `*.meta.yaml`（下称 meta 文件）和写 template 的人查阅，每个语法元素配一段说明和一个最小片段。字段背后的物理见 [`physics.md`](physics.md)，其中读出电路在 §8.1，分 block 与拼装在 §11，门仿真在 §15。例子都可以运行，见 [`../examples/`](../examples/README.md)。

输入有问题时程序抛出异常并说明原因，按错误信息修改即可。几何方面的错误（漏赋值的输出变量、没有归到任何导体的面、没人连接的 port、短路）和大部分键名错误在求解之前就会报出来。有两个例外，见 §3 开头。

---

## 1. 设计模型：两层输入

这一节说明输入文件分成哪两层、各写什么。所有读者都应该先读这一节。

| 层 | 文件 | 写什么 | 不写什么 |
|---|---|---|---|
| Layer-2 几何 | `<name>.geo`（§2）或 `<name>.layout.yaml`（§4） | 金属图形（面）、Physical 名、可复用的宏。layout 由 template 实例、手写 `.geo` 步骤、route 和地组成 | 衬底、airbox、网格尺寸。这些由 `build_mesh` 按 meta 文件生成 |
| Layer-1 物理 | `<name>.meta.yaml`（§3） | 材料、计算域、网格、求解器、芯片层表与 GDS 图层映射、结参数、分 block | 任何坐标 |

一份 meta 文件引用一份几何源：

- 用 `geo:` 键或 `layout:` 键指定，二者只能选一个，两个都给会报错。路径相对于 meta 文件所在目录。
- 多份 meta 文件可以指向同一份几何，例如 `two_pads.meta.yaml` 与 `two_pads_blocks.meta.yaml`。

如果想在用 template 拼成的 layout 上手写一点微调，做法不是在 meta 文件里再加一个 `geo:`，而是在 layout 里加一个 `geo:` 步骤（§4.1）。这样微调和 template 落在同一个 gmsh 模型里，步骤顺序、只增不改的规则、短路检查都能覆盖到它。meta 文件这一层只接受一个几何入口。

走 layout 路线时，layout 程序（`layout.py`）还会自动生成一部分 Layer-1 内容：template 里的结自动进入 `circuit_model.qubits`，按波长定长的 route 自动进入 `circuit_model.resonators`，全部定长 route 都记入 `subsystems`（§4.6）。

整条处理流程如下：

```
几何源 → { GDS · 3D 网格 → Palace 静电 → C 矩阵 } → 逆电容 LOM → results.yaml
```

其中 LOM（lumped oscillator model）是由逆电容矩阵构造的集总电路模型。

Physical 名的 component 段就是导体名。一个 component 对应一块连通的金属导体，也就是电路里的一个 net。几何、电容矩阵（C 矩阵）和电路模型都靠它对应起来。

## 2. `.geo` 作者约定

这一节讲手写 Gmsh `.geo` 文件时要遵守的约定。直接手写几何的人、写 template `.geo` 的人都需要看。

### 2.1 基本规则

- 使用 OpenCASCADE 内核：第一行写 `SetFactory("OpenCASCADE");`。
- 单位是 µm：所有坐标就是微米，不做任何缩放。GDS 也按 µm 原样输出。
- 只画金属面，即 2D 的 `Plane Surface`、`Rectangle`、`Disk` 或布尔运算的结果。都画在 z = 0 平面里。z = 0 是芯片表面，衬底在 z < 0，airbox 由 meta 文件生成。倒装芯片中载片上的金属同样画在 z = 0，高度由层表的 `z_um` 给出（§3.2）。
- 每个有含义的面挂一个 Physical Surface，名字分四段：

```
Physical Surface("<role>::<layer>::<component>::<primitive>") = { <面 tag> };
```

| 段 | 约束 | 含义 |
|---|---|---|
| `role` | `metal`、`ground`、`jj` 三者之一 | 这个面的角色，见下 |
| `layer` | 非负整数，或标识符 `[A-Za-z_]\w*` | 芯片层 id |
| `component` | 非空 | 导体名。同名的面属于同一块导体 |
| `primitive` | 非空 | 只起注释作用（pad / cpw / lead …） |

各段的补充规则：

- `role`：
  - `metal` 的面是静电求解里的导体，每个 component 对应 Palace 的一个 Terminal。
  - `ground` 的面是接地导体面。
  - `jj` 的面是 lumped element，只进 GDS，会从静电几何中删除。
  - `substrate` / `port` / `symmetry` 这三个值在解析时合法，但 `build_mesh` 会拒绝。
- `layer`：
  - meta 文件有 `layers:` 表时，层 id 必须在表里。此时 GDS 按层映射，role 必须与该层的 kind 一致。`drawing` 层是例外：它接受任何 role，只进 GDS 不进网格。
  - meta 文件没有层表时，这一段只起注释作用，GDS 按 role 映射。
- `component`：这个名字同时是电容矩阵的行列标签、`circuit_model` 里 `island` / `islands` 的取值、`extract.blocks.components` 的取值。

名字不合约定时，`load_geo` 就会报错。不合约定包括：段数 ≠ 4、role 不在允许的集合里、layer 既不是整数也不是标识符、有空段。

电容矩阵的行序是 `sorted(component)`。

### 2.2 最小例子（`examples/two_pads.geo`）

```geo
SetFactory("OpenCASCADE");

padA = news;
Rectangle(padA) = { -120, -40, 0, 80, 80 };   // x[-120,-40] y[-40,40], µm
Physical Surface("metal::1::A::pad") = { padA };

padB = news;
Rectangle(padB) = { 40, -40, 0, 80, 80 };
Physical Surface("metal::1::B::pad") = { padB };
```

这里有两个 component（A、B），所以得到 2×2 的电容矩阵，行序是 `(A, B)`。

### 2.3 floating（差分）transmon 怎么写

如果结跨接在两块 pad 之间，而且两块 pad 都不接地，那么两块 pad 必须写成不同的 component：

```geo
Physical Surface("metal::1::QB1_t::pad") = { top };
Physical Surface("metal::1::QB1_b::pad") = { bot };
Physical Surface("jj::20::QB1::junction") = { jj };   // 器件名; 不进网格, 只进 GDS
```

然后在 meta 文件里把它们归为一个器件：`circuit_model.qubits: [{name: QB1, islands: [QB1_t, QB1_b], E_J: 12.2GHz}]`。

⚠ **如果把两块 pad 写成同一个 component，它们会被并成一个导体，相当于把结短路。此时比特总电容 C_Σ 与正确值相差 1.70 倍，而且没有任何报错。**

### 2.4 ground 与开放边界

芯片上有 ground 时，用 `ground` role 挂一张 ground sheet。它可以是用布尔差挖出 CPW gap 之后的带孔面：

```geo
Physical Surface("ground::1::GND::sheet") = { gnd };
```

再配合 meta 文件里的 `solver: {outer_boundary: open}`。这样计算域的外壁不挂边界条件（Palace 的自然边界，等价于 ZeroCharge），电位参考由 ground sheet 提供，更接近自由空间。

- ⚠ **没有任何 ground 的 layout 不能用 `open`。** 所有导体都悬浮时问题是奇异的，`palace_config` 会报错。这种 layout 只能用默认的接地盒。
- ground 面参与计算域包围盒（bbox）的计算和边缘网格细化，但它不占 C 矩阵的行。

### 2.5 宏库 `Include`

仓库里有两套宏库，都只做几何：宏只建面，把面的 tag 写进输出变量。Physical 名由调用宏的地方来打，所以同一个几何宏可以用于任意 role。

| 库 | 宏 | 入参 | 输出 | 用在哪 |
|---|---|---|---|---|
| `examples/qlib.geo` | `PAD` `POLY` `XMON` `CPW` `JUNCTION` `GROUND_CUTOUT` `GROUND_POCKET` `COUPLER` | 不带前缀的全局变量 `cx, cy, w, h, x1, …` | 面 tag 写进 `sret`（XMON 另外把 moat 写进 `mret`） | 手写 `.geo`（`sung_2021_*` 例子） |
| `examples/lib/cpw_macros.geo` | `LIB_CPW` `LIB_CPW_ARC` `LIB_CPW_MEANDER` | `_lib_x1, _lib_w, …` | `_lib_s` / `_lib_faces()` / `_lib_len` / `_lib_mlen` | template `.geo`（`cpw_meander` / `cpw_route` / `disc_transmon` / `readout_claw`） |

```geo
Include "qlib.geo";
cx = 0; cy = 100; w = 360; h = 180;
Call PAD;
Physical Surface("metal::1::QB1_t::pad") = { sret };
```

使用时注意：

- `Include` 的路径相对于“被包含文件所在目录”解析。两套库都带 include guard（`_QLIB_INCLUDED` / `_CPW_MACROS_INCLUDED`），可以安全地多次 Include。
- ⚠ **`Call X;` 必须独占一行。** gmsh 解析器会在宏体执行之前，把同一行里 `Call` 后面的语句先处理掉。例如 `Call PAD; s = sret;` 会报 "Unknown variable 'sret'"。
- ⚠ gmsh 的 Macro 和变量都是进程级全局的，而且本项目的 gmsh 会话从不关闭（[`architecture.md`](architecture.md) §7）。由此有两条要求：
  - 两套库不能有同名的宏。`qlib` 的 `CPW` 与 `lib` 的 `LIB_CPW` 因此用了不同的名字。重名会报 "Redefinition of function"，整个会话随之不可用。
  - 自己写 template 宏库时，请照 `LIB_` / `_lib_` 前缀命名。不带前缀的入参会一直留到后面的手写步骤里，只要漏设一个，就会读到上一个实例留下的旧值，而且不报错。

### 2.6 `.geo` 里能写什么、不能写什么

可以写：

- 变量、算式、`news`、宏（`Macro` / `Call`）、`Include`、`If` / `For`、OCC 布尔（`BooleanDifference` 等）、用于前置检查的 `Error(...)`、注释。解析用的是 gmsh 本体，所以 `.geo` 的全部语法都可用。

不要写：

- 不要自己建衬底、airbox 或任何 3D 体。`build_mesh` 会生成它们，并要求“衬底恰好 1 个体”。
- 不要给面以外的实体挂 Physical。程序只读 2D 的 Physical 组。

⚠ 分 block 时的限制（`extract.blocks`）：

- 从手写 `.geo` 派生 `block_<name>.geo` 时，程序只按行过滤 `Physical Surface("…")` 语句，`//` 注释里的不算。几何语句原样保留。名字被删掉的面成为没有归属的面，由 `build_mesh` 清掉。
- 源文件里有 `Include` 时，`build()` 的输出目录必须就是源文件所在目录，否则派生的 block 文件找不到被包含的文件。
- layout 路线不派生 `.geo`，而是直接在模型内按 component 过滤（§3.3）。

## 3. `*.meta.yaml` 字段参考

这一节逐个说明 meta 文件的字段。每个要跑仿真的人都要写这个文件。§3.5 到 §3.7 是可选功能，只有做 layout 优化、门仿真或门误差闭环时才需要看。

顶层只允许下面 16 个键：`schema` `geo` `layout` `layers` `materials` `airbox` `mesh` `solver` `gds` `circuit_model` `extract` `subsystems` `targets` `tune` `gates` `codesign`。

出现别的键（比如拼错）会报错。`layers`、`circuit_model`、`solver`、`materials.carrier`、`targets`、`tune`、`gates`、`codesign` 内部的键也会检查。有两个例外：

- ⚠ `materials.substrate`、`airbox`、`mesh`、`gds`、`extract.blocks[]`、`circuit_model.qubits[]` 和其中的 `squid` 里多写或拼错的键会被忽略。必填的键缺了仍然报错，可选的键（例如 `squid.flux`、`gds` 的 `datatype`）拼错时用默认值，没有提示。
- ⚠ `circuit_model` 各条目的键和取值（例如读出腔的 `mode`），以及每个导体是否都有归属，要到求出电容矩阵之后才检查。

### 3.1 基本结构（`examples/two_pads.meta.yaml`）

```yaml
schema: quantum-dsl/meta/1                    # 必填, 逐字
geo: two_pads.geo                             # 必填 (与 layout 二选一), 相对本文件目录

materials:
  substrate: {eps_r: 11.45, thickness_um: 100} # 两项都必填 (eps_r 给 Palace, thickness 给 mesh)
  # 倒装芯片可选。载片占 z = gap_um 到 gap_um + thickness_um，顶面须低于 airbox.top_um。载片上的金属见 layers.<id>.z_um。
  # carrier: {eps_r: 11.45, gap_um: 10, thickness_um: 430}

airbox: {top_um: 120, bottom_um: 120, side_um: 80}   # 三项必填, 从 z=0 (芯片面) 起算

mesh: {max_size_um: 40, min_size_um: 4}       # 两项必填

solver: {type: electrostatic, order: 2}       # 可选; 默认就是这两个值

gds:
  by_role:
    metal: {layer: 1, datatype: 0}             # role → GDS layer/datatype; 不写 gds 段 = 不出 GDS

circuit_model:
  qubits:
    - {name: A, island: A, L_J: 10nH}
    - {name: B, island: B, L_J: 10nH}
```

layout 路线的基本结构只有两处不同（见 `examples/two_pads_layout.meta.yaml`）：

- `geo:` 换成 `layout: two_pads.layout.yaml`。
- 加一张 `layers:` 表。有层表时 `gds.by_role` 不再起作用，GDS 图层写在层表里。

### 3.2 逐字段

下表每个字段只给一两句说明。更细的规则、例外和报错条件列在表后，按字段名分条。

几何、材料、网格与求解器：

| 键 | 类型 / 取值 | 必填 | 说明 |
|---|---|---|---|
| `schema` | `quantum-dsl/meta/1` | 必填 | 版本标识。其它值报错 |
| `geo` / `layout` | 文件名 | 二选一 | Layer-2 几何：手写 `.geo`，或 layout `*.layout.yaml`（§4）。两个都给报错 |
| `layers.<id>.kind` | `conductor` / `junction` / `drawing` | 用 `layout` 时整张表必填；用 `geo` 时可选 | 芯片层表。id 可以是整数或标识符，等于 Physical 名的第 2 段 |
| `layers.<id>.gds` | `[layer, datatype]` 或 `{layer, datatype}` | 可选 | 该层对应的 GDS 图层。datatype 默认 0 |
| `layers.<id>.z_um` | `0` / `materials.carrier.gap_um` | 可选，默认 0 | 该层的高度。0 是比特片表面，`gap_um` 是载片表面 |
| `materials.substrate.eps_r` | float | 必填（`palace_config` 要用） | 衬底相对介电常数。低温硅取 11.45；蓝宝石各向异性，取标量近似 ~10 |
| `materials.substrate.thickness_um` | float | 必填（`build_mesh` 要用） | 衬底厚度。衬底占 z ∈ [−thickness, 0] |
| `materials.carrier` | `{eps_r, gap_um, thickness_um}` | 可选，写了就三项都必填 | 倒装芯片的载片。占 z ∈ [gap, gap + thickness]，与比特片之间是真空 |
| `airbox.top_um` | float | 必填 | airbox 的顶面在 z = +top |
| `airbox.bottom_um` | float | 必填 | airbox 的底面在 z = −bottom。大于 thickness 时，衬底下方留有真空 |
| `airbox.side_um` | float | 必填 | xy 方向上，导体（含 ground）的包围盒每侧向外扩 side |
| `mesh.max_size_um` | float | 必填 | 远场的单元尺寸 |
| `mesh.min_size_um` | float | 必填 | 导体边缘的单元尺寸，在离导体 10 µm 到 130 µm 的范围内渐变到远场尺寸 |
| `mesh.refine` | 列表，每项 `{box: [x0, y0, x1, y1], min_size_um}` | 可选 | 框内的导体边缘改用这个更小的尺寸，从离边缘两倍该尺寸处开始渐变。用在小间隙的耦合焊盘上。框内没有导体边缘，或尺寸不小于 `mesh.min_size_um` 时报错 |
| `solver.type` | `electrostatic` | 可选，默认就是这个值 | 只做静电 |
| `solver.order` | int | 可选，默认 `2` | Palace 有限元阶数。⚠ 不要改成 1 |
| `solver.outer_boundary` | `ground` / `open` | 可选，默认 `ground` | 计算域外壁的边界条件 |
| `solver.amr` | `{max_its, tol?, max_size?, update_fraction?, nonconformal?}` | 可选 | Palace AMR，写进 config 的 `Model.Refinement` |
| `gds.by_role.<role>.layer` | int | 写了 gds 段就必填 | 没有层表时，该 role 的所有面都输出到这个 GDS layer |
| `gds.by_role.<role>.datatype` | int | 可选，默认 `0` | |

电路模型、分 block 与记录：

| 键 | 类型 / 取值 | 必填 | 说明 |
|---|---|---|---|
| `circuit_model.qubits[].name` | str | 必填 | 器件名，也就是结果里的 qubit 名。必须唯一 |
| `circuit_model.qubits[].island` / `islands` | component 名 / 两个 component 名的列表 | 二选一 | `island` 用于 grounded 的单导体比特，`islands` 用于 floating 的双导体比特 |
| `circuit_model.qubits[].L_J` | 带单位的字符串（`10nH`） | 三选一 | 结电感。换算为 `E_J = (ħ/2e)²/L_J` |
| `circuit_model.qubits[].E_J` | 带单位的频率（`12.2GHz`） | 三选一 | 按论文惯例写 E_J/h |
| `circuit_model.qubits[].squid` | `{E_J1: 46GHz, E_J2: 25GHz, flux: 0.0}` | 三选一 | 非对称 SQUID |
| `circuit_model.resonators[]` | `{name: R1, net: F0, f_r: 7GHz, Z0: 50Ohm, mode: quarter_wave, drawn: full}` | 可选 | 没有结的导体的第一种处置：传输线谐振腔，在电路里是一个集总 LC 节点（physics §8.1） |
| `circuit_model.ports[]` | `{name: feed, net: FL, R: 25Ohm}` | 可选 | 没有结的导体的第二种处置：外接负载的导体（feedline / 驱动线） |
| `circuit_model.floating` | net 名列表 | 可选 | 没有结的导体的第三种处置：电中性的悬浮导体 |
| `extract.blocks[]` | `{name: A, components: [A, ...]}` | 可选 | 按 block 提取（§3.3）。每个 block 只含这些 component 的 Physical 组 |
| `subsystems` | list | 可选 | 只作记录用，原样写进 `results.yaml` 的 `subsystems` 段 |

核对目标、优化：

| 键 | 类型 / 取值 | 必填 | 说明 |
|---|---|---|---|
| `targets.source` | str | 可选 | 期望值的出处，原样写进 `validation.source` |
| `targets.qubits.<name>` | `{C_sigma_fF: 99.3, tol: 8%}` | `qubits` / `couplings` / `resonators` / `readout` 四段至少写一项 | 对某个 qubit 的结果字段给出期望值和容差 |
| `targets.couplings[]` | `{pair: [QB1, CPLR], beta: 0.0347, tol: 20%}` | 同上 | 对一对 qubit 之间的耦合量给出期望值和容差 |
| `targets.resonators.<name>` | `{f_r_GHz: 7.2, tol: 0.2%}` | 同上 | 对某个谐振腔的结果字段给出期望值和容差 |
| `targets.readout[]` | `{pair: [Q1, R1], chi_MHz: -0.2, tol: 3%}` | 同上 | 对一对 qubit 与腔之间的读出量给出期望值和容差 |
| `tune.knobs[]` | `{param: Q1.arm_L, target: Q1.anharmonicity_exact_MHz, law: -1, bounds: [150, 500]}` | 写了 `tune` 就必填 | 按 target 优化 layout 时的 knob（§3.5）。每个参数对准一条 targets 核对项 |
| `tune.max_iter` / `tune.damping` | int / (0, 1] | 可选，默认 8 / 1 | 电磁仿真轮数的上限；步长阻尼 |

`gates` 和 `codesign` 的键分别见 §3.6 和 §3.7。

各字段的补充规则：

- `geo` / `layout`：
  - 用 `layout` 时必须同时给 `layers`。
  - layout 上的手写微调写成 layout 内的 `geo:` 步骤（§4.1），meta 文件里不再加 `geo:`。
- `layers.<id>.kind`：
  - `conductor`：进静电网格，高度由 `z_um` 给出。
  - `junction`：lumped element，进 GDS 不进网格。
  - `drawing`：只进 GDS，接受任何 role。
  - 条目里出现别的键会报错。
- `layers.<id>.z_um`：
  - 只能取 0 或 `materials.carrier.gap_um`，因为金属只能做在芯片表面上。改间隙时两处一起改，不一致会报错。
  - 写法示例，比特片金属 `ta`、载片金属 `cpw`：

    ```yaml
    layers:
      ta:  {kind: conductor, gds: [1, 0]}
      jj:  {kind: junction,  gds: [20, 0]}
      cpw: {kind: conductor, gds: [2, 0], z_um: 10}
    materials:
      substrate: {eps_r: 10.0, thickness_um: 430}
      carrier: {eps_r: 11.45, thickness_um: 430, gap_um: 10}
    airbox: {top_um: 510, bottom_um: 500, side_um: 200}
    ```
  - 几何步骤不变，仍在 z = 0 平面里画，用 `layers: {metal: cpw}` 把 template 放到载片上。layout 的 template 和手写步骤画在别的高度会报错，画在层高度也不行。
  - 同一高度的两个导体层相碰算短路，不同高度的上下重叠不算。
  - 有载片层时不能用 `extract.blocks`。不写 `z_um`、把面直接画在载片高度的手写 `.geo` 也一样。载片只有介质、没有金属时可以用。
- `layers.<id>.gds`：
  - 有层表时，GDS 按层映射，`gds.by_role` 被忽略。
  - 没给 `gds` 的层不进 GDS。整张表都没给，就不输出 GDS。
- `airbox.top_um`：flip-chip 有两种写法。简化写法不写 `carrier`，把这个值取成芯片到载片地的间隙，计算域顶面就充当载片地（`chen_2025_3x3` 取 10）。完整写法给出 `carrier` 和载片层，这个值要高过载片顶面（如取 510）。
- `airbox.side_um`：它同时是分 block 时“几何邻近”告警的阈值（§3.3）。
- `solver.order`：同一网格下一阶单元的结果偏 +7.3%。
- `solver.outer_boundary`：
  - `ground`：接地屏蔽盒，外壁是 Dirichlet 0 边界。
  - `open`：外壁不挂边界条件，此时 layout 里必须有 `ground::` 面。
- `solver.amr`：
  - 不写这一项时，config 不变。
  - 各轮结果在 `postpro/iterationK/`，最终值在 `postpro/`。
- `gds.by_role.<role>.layer`：想让 jj 进 GDS，就要给 `jj` 这个 role 也写一条映射。
- `circuit_model.qubits[].island` / `islands`：
  - 每个 metal component 必须恰好归到一个 qubit 名下，或者声明为 `resonators` / `ports` / `floating` 之一。
  - 否则 `solve_circuit_model` 报错。没有指定归属的导体如果当作接地处理，经过它的耦合会从电路模型里消失。
- `circuit_model.qubits[].E_J`：加载后以 Hz 存放，`build` 接入电路模型时再乘以 h。
- `circuit_model.qubits[].squid`：`flux` = Φ/Φ₀，无量纲，默认 0。`E_J1`、`E_J2` 两支都必填。
- `circuit_model.resonators[]`：
  - `f_r` 是整条线不带负载的裸频率。`drawn: full` 时，端部焊盘的对地电容要折算成长度算进线长（physics §8.1）。
  - `mode` 必填，没有默认值，因为 λ/4 与 λ/2 的 C_r 相差 2 倍。
  - `drawn: full`（默认）表示网格里画的是整条线，此时用 C_r 换掉该 net 由有限元算出的对地电容。
  - `drawn: claw` 表示只画了 coupling claw，此时 C_r 叠加在有限元结果上。
  - layout 里带 `length: {mode: quarter_wave|half_wave}` 的 route 会自动生成一条谐振腔条目：
    - name = route 步骤名；
    - net = route 的 net；
    - f_r = `length:` 里给的 `f_r`，对应画出长度加两端等效长度；
    - Z0 = 由同一组截面参数算出的特性阻抗。
  - 自动生成的条目如果与 meta 文件里的同名条目并存，二者必须逐字段一致。
- `circuit_model.ports[]`：
  - 这种导体在电路里按 AC 接地处理。它与各个模的互容给出 κ 和 `T1_port_us`。载片上的馈线也这样声明。
  - `R` 是从耦合点看进去的负载：一端端接时填 Z0，直通 feedline 填 Z0/2。
- `circuit_model.floating`：
  - 这些导体按总电荷为零消去。它们给读出腔增加的对地负载计入腔频。
  - 没有结的导体如果三种处置都没声明，仍然报错，理由同上。
  - 一个导体只能有一种处置。
  - qubit、腔、port 的名字共用一个命名空间，不能重名。
- `subsystems`：
  - layout 路线的定长 route 会往这里追加条目（§4.6）。
  - 其中按波长定长的条目会同时生成 `circuit_model.resonators`。进入电路模型的是后者。
- `targets.qubits.<name>`：
  - 键是 `results.yaml` 里 qubit 的数值字段：`C_sigma_fF` `E_C_GHz` `E_J_GHz` `f01_GHz` `anharmonicity_MHz` `EJ_over_EC` `f01_exact_GHz` `anharmonicity_exact_MHz` `T1_port_us`。
  - 值写不带单位的数（单位已经在键名里），不能为零。
  - `tol` 必填，只接受百分比字符串。
  - `tol` 也可以写成 `{字段: 百分比}` 逐字段给出，这时必须恰好覆盖本条目里的全部字段，例如 `{f_r_GHz: 0.2%, kappa_MHz: 5%}`。
- `targets.couplings[]`：
  - 可用字段：`beta` / `g_MHz` / `zz_MHz`。`zz_MHz` 是静态 ZZ。
  - 判据只有双边一种。想写成上限，可以用 `zz_MHz: x, tol: 100%`，它表示允许范围是“0 … 2x”。
  - `pair` 是两个不同的 qubit 名。
- `targets.resonators.<name>`：字段是 results 里 resonator 的数值字段：`f_r_GHz` `f_bare_GHz` `kappa_MHz` `C_r_fF` `L_r_nH` `Z0_ohm` `C_gnd_fem_over_tl`。
- `targets.readout[]`：
  - `pair` = [qubit, 腔]。
  - 可用字段：`beta` `g_MHz` `chi_MHz` `T1_purcell_us`。其中 `chi_MHz` 是单边的 cavity pull。
- `tune.knobs[]`：
  - `param` 可以写成四种形式：
    - `<版图步骤>.<模板参数>`；
    - `<步骤>.E_J` 或 `<步骤>.L_J`。步骤上没有这个键时，去找 meta 文件里同名的 qubit；
    - `<步骤>.length.f_r`；
    - 列表下标，如 `<步骤>.at.1`（放置位置的 y）。
  - `target` 是一条 targets 核对项的引用名，例如 `Q1.f01_exact_GHz` / `R1.f_r_GHz` / `Q1~R1.chi_MHz`。
  - 参数和目标必须一一对应：每个 `param` 只出现一次，每个 `target` 也只出现一次。
  - 几何参数必须给 `law`，含义是 target ∝ param^law，只要趋势方向对就行。结参数不接受 `law`。
  - 比例律要求几何参数的初值 > 0，否则在第一次电磁仿真之前报错。调放置坐标时，把参照物放在原点，或者翻转坐标方向。
  - `bounds` 可选。几何参数用 µm，E_J / f_r 用 SI 单位。

#### `targets:` 的核对结果

核对结果写进整个芯片的 `results.yaml` 的 `validation` 段，没达标只告警、不报错。格式和规则见 [`SPEC.md`](SPEC.md) 的「targets」。例子见 `examples/sung_2021_device.meta.yaml` 文末。

#### meta 文件与 layout 生成的 qubit 条目如何合并

走 layout 路线时，meta 文件里手写的 `circuit_model.qubits` 会与 layout 程序生成的条目合并。同名条目必须逐字段一致，否则报错。解决办法是删掉 meta 文件里的那条，或者把它改成一致。

#### 单位解析规则（`units.py`）

- 长度类的键以 `_um` 后缀命名，直接写数，单位就是 µm。
- 带量纲的量（`L_J`、`E_J*`、`f_r`、`Z0`、`R`、门时长等）必须带单位：`H` `F` `Hz` `Ohm` `s`，前面可加 SI 词头 f…T，如 `nH`、`GHz`、`ns`。
- 不带单位的 `10` 会被拒绝，因为一个裸数没有量纲。

#### 读出电路的输出

电路里有读出腔时，`results.yaml` 的 `hamiltonian` 多出 `resonators` 和 `readout` 两段。字段清单见 [`architecture.md`](architecture.md) §6，含义见 [`SPEC.md`](SPEC.md) 的「读出链路」。

### 3.3 分 block（`examples/two_pads_blocks.meta.yaml`）

```yaml
extract:
  blocks:
    - {name: A, components: [A]}
    - {name: B, components: [B]}
```

分 block 指把芯片拆成几个 block、每个 block 单独做静电求解。规则如下：

- 默认的 `build(m, out)` 会给整个芯片和每一 block 都生成网格与 config；加 `solve=True` 时只求解整个芯片。
  - 手写路线派生出 `block_<name>.geo/.msh/.json`。
  - layout 路线不派生 `.geo`。`Layout.for_block` 在模型内只给 block 内的 component 挂名，其余的面没有归属，被 `build_mesh` 删掉。
  - 每个 block 的 Palace 输出目录是 `postpro_block_<name>`。
- 只想要其中几个 block 时，用 `build(m, out, blocks=["A"])` 或 `blocks="all"`。
  - 这样会跳过整个芯片的网格与 config。整个芯片的网格可能比单个 block 大两个数量级。
  - `solve=True` 时逐个 block 跑 Palace，并写出 `block_<name>.results.yaml`。它的 schema 与整个芯片的结果相同，但 `hamiltonian` / `subsystems` 只含“全部导体都落在 block 内”的条目。
  - block 名不在 `extract.blocks` 里会报错。派生几何里的 metal net 集合 ≠ `components` 也会报错（通常是名字拼错）。
- block 之间有重叠（同一个导体完整地出现在多个 block 里）时会告警。这样的 block 只能单独看结果，不能用 `assemble()` 拼装，否则自电容会被重复计入。
- 分 block 时要遵守的检查规则：有意让它们直接耦合的一对导体，必须出现在同一个 block 里。跨 block 的直接互容在拼装后的模型里必然是零（见 physics.md §11）。
  - 给整个芯片建网格时，`build()` 会对“几何上邻近（bbox 间距 < `airbox.side_um`）却从不在同一个 block 里出现”的导体对发 `UserWarning`。
  - two_pads 的 A 与 B 相距 80 µm，就会触发这个告警。
  - `chen_2025_3x3` 有 24 条耦合器–耦合器告警。它沿用论文补充材料的做法，把每组“比特–耦合器–比特”单独计算，本来就不含耦合器之间的直接互容，所以这些告警属实。
- ⚠ 一个 block 会把 block 外的全部面都删掉，包括 block 内导体伸到 block 外的 claw 和 paddle。因此对地电容项会系统性偏低。`chen_2025_3x3` 里这一偏差的大小见 physics.md §13。

### 3.4 与论文对照的例子的 meta 文件（`examples/sung_2021_device.meta.yaml`）

这个文件展示了手写路线的全部高级用法：

- `thickness_um: 750`，真实的衬底厚度；
- `outer_boundary: open` 加 `ground::` sheet；
- `jj` 进 GDS layer 20；
- 三个 floating transmon（用 `islands` 列表）；
- `E_J` 用论文里的频率写法。

这个例子里哪些量可以和论文对照、哪些量因为结构原因被排除在外，以该文件开头的注释为准。

flip-chip 情形的 meta 文件请看 `examples/chen_2025_3x3.meta.yaml`：芯片上没有地，`top_um` 等于间隙，分成 12 个 block，每个 block 是一组“比特–耦合器–比特”。

### 3.5 按 target 优化 layout `tune:`（每轮都做一次电磁仿真；`examples/xmon_readout_tune.meta.yaml`）

`tune:` 让程序自动调整 layout 参数和结参数，直到 `targets:` 里指定的 target 达标。

```yaml
targets:
  qubits: {Q1: {anharmonicity_exact_MHz: -250, f01_exact_GHz: 4.8, tol: 1%}}
  resonators: {R1: {f_r_GHz: 7.2, tol: 0.2%}}
  readout: [{pair: [Q1, R1], chi_MHz: -0.2, tol: 3%}]
tune:
  knobs:
    - {param: Q1.arm_L, target: Q1.anharmonicity_exact_MHz, law: -1, bounds: [150, 500]}   # 几何: 每轮一次 FEM
    - {param: Q1.ro_gap, target: Q1~R1.chi_MHz, law: -1, bounds: [4, 60]}
    - {param: R1.length.f_r, target: R1.f_r_GHz, law: 1}
    - {param: Q1.E_J, target: Q1.f01_exact_GHz}                                            # 结: 缓存 C 上求根
```

怎么运行、每一轮做什么：

- 入口是 `quantum_dsl.tune(meta, out)`。每一轮把 knob 写进配置的副本，然后对整个芯片做一次 `build(solve=True)`。
- 结参数在这一轮的 C 矩阵上用对数二分法求解，不需要再跑有限元。
- 几何参数按 `x ← x·(y*/y)^(damping/p)` 走一步。从第二轮起，p 换成由前两轮观测到的指数。只有当观测指数与 `law` 同号、并且在 `law` 的 ¼–4 倍之内时才采用它，因为步子很小时，remeshing noise 会给出离谱的指数。
- knob 对应的核对项全部 pass 就停止。`max_iter` 用完还没达标时发告警。

输出文件：

- `out/iter_<k>/`：每一轮的完整配置，以及 build 的输出文件和 manifest。
- `out/<layout>` 加 `out/<meta>`：最终版配置。它们是普通文件，可以直接 `build`。相对路径已改写成指向 out。YAML 注释不保留。
- `out/results.yaml`：最终版配置在最后一轮 C 矩阵上的结果，加上 validation。
- `out/tune.yaml`：逐轮的参数值与偏差。

其它规则：

- 第 0 步：某个 qubit 同时有 `f01_exact_GHz` 与 `anharmonicity_exact_MHz` 两个目标时，程序先用 `transmon_from_spectrum` 的解析式反推出 (C_Σ*, E_J*)。结参数从 E_J* 起步。这两个值记在 `tune.yaml` 的 `closed_form` 里。这样在画几何之前就知道 C_Σ 需要多大。
- 带衰减通道的例子是 `examples/xmon_feedline_tune.meta.yaml`：`cpw_route` 画的 λ/2 读出腔、`feed_tap` 焊盘和 `pad` feedline，共五个 knob，其中一个用 `T1.tap_h` 调 `R1.kappa_MHz`。
- 两比特加复用读出的例子是 `examples/xmon_pair_tune.meta.yaml`：11 个 knob，调 g_qq 的参数是 `Q1.at.1`。
- `tol` 要高于 remeshing noise 的水平。几何参数每轮都会重新划分网格，同一个几何重新划分网格后结果会有散布，`tol` 应不小于它的两倍标准差。粗网格上各量的实测散布见 physics §8.1。
- 只支持 layout 路线，因为 knob 是 layout 步骤上的键。只能调顶层步骤的 template 参数，嵌套 template 内部的参数不行。

### 3.6 门仿真 `gates:`（`examples/xmon_pair.meta.yaml`，要 `pip install -e '.[gates]'`）

`gates:` 让程序在求出电路参数之后，再仿真单比特门和两比特门的误差。目前支持两种门：带 DRAG 修正的 X 门和 CR 门。

```yaml
gates:
  - {name: X_Q1, kind: x_drag, qubit: Q1, t_gate: 20ns, max_error: 1.0e-4}
  - {name: CX_Q1Q2, kind: cr, control: Q1, target: Q2, t_gate: 240ns, ramp: 20ns, max_error: 1.0e-3}
```

| 键 | 取值 | 必填 | 说明 |
|---|---|---|---|
| `name` | str | 必填 | 各个门的名字必须唯一。results 的 `gates` 段按它列出 |
| `kind` | `x_drag` 或 `cr` | 必填 | 允许出现哪些键，按 kind 查。`x_drag` 没有 `ramp` |
| `qubit` / `control` + `target` | qubit 名 | 必填 | `x_drag` 用 `qubit`；`cr` 用 `control` 和 `target`，两个名字必须不同 |
| `t_gate` | 时长字符串，如 `20ns` / `0.24us` | 必填 | 门的时长。只接受时间量纲 |
| `ramp` | 时长字符串 | 可选，默认 `20ns` | `cr` flat-top pulse 两端的 cos ramp |
| `levels` | int ≥ 3 | 可选，默认 5 | 每个 transmon 保留的本征态数，至少含 \|2⟩ 才能算泄漏 |
| `drag_gamma` | bool | 可选，默认不写 | 仅用于 `x_drag`：把时变失谐 γ 也作为待标定量 |
| `max_error` | (0, 1) 之间的数 | 可选 | 门误差预算。给了以后结果里多一个 `pass` |

各字段的补充规则：

- `qubit` / `control` / `target`：这些名字在划分网格之前就会对照 circuit_model 检查。
- `t_gate`：写成 `20GHz` 或不带单位的数都会报错。`x_drag` 脉冲的宽度参数 σ = t_gate / 4。
- `ramp`：必须 < t_gate / 2。
- `drag_gamma`：打开后从四个起点做标定，结果里多出 `drag_gamma` / `drag_start`。它对短门（8–12 ns）有用。
- `max_error`：没达标只发告警，不报错。写 `1.0e-4` 或 `1e-4` 都可以。后一种写法 PyYAML 会读成字符串，加载时程序再把它转成数。

运行方面的说明：

- `build(solve=True)` 在整个芯片的 `results.yaml` 里追加 `gates` 段，位置在 `validation` 之后。用 `blocks=` 按 block 求解时不跑门仿真，只发告警。`tune` 的各轮不跑，只在最终版 results 上跑一次。`converge` 的各档也不跑。
- 没装 `.[gates]` 时，`build(solve=True)` / `tune` 在划分网格之前就报错。门仿真阶段出错不会丢掉已写盘的有限元结果。
- 门误差里看不到静态 ZZ，因为 CR 门误差的定义允许在门前后加任意的单比特修正。ZZ 在 `hamiltonian.couplings[].zz_MHz` 里。想约束它，就把它写进 `targets.couplings`。
- 已经有 results 时不必重跑有限元：`quantum_dsl.simulate_gates(yaml.safe_load(open(".../results.yaml"))["hamiltonian"], load_meta(m).gates)`。
- 只演化门涉及的比特，spectator qubit 和读出腔不参与，也不含退相干。计算条件、精度对照与具体数字见 physics §15。

### 3.7 门误差闭环 `codesign:`（`examples/xmon_pair_xy.meta.yaml`，要 `pip install -e '.[gates]'`）

`codesign:` 让程序按门误差改写设计指标：先用 `tune` 把 target 落实到版图，再标定门、算误差，然后优化器件参数得到新的 target，如此循环。芯片须是两个接地或浮动的 transmon，各带一条控制线（声明为 `circuit_model.ports`）。

```yaml
codesign:
  control: Q1                    # CNOT 的控制比特
  target: Q2
  lines: [xy1, xy2]              # 两个比特各自控制线的 port 名, 顺序同上
  coherence: {Q_int: 3.0e6, T_phi: 200us}
  sigma_f_MHz: 14
  detuning_MHz: [-300, 300]
  EJ_over_EC: [50, 100]
  J_MHz: [1, 8]
  max_drive_MHz: 60
  grid: [61, 8]
  max_rounds: 4
  tol: 3%
```

| 键 | 必填 | 说明 |
|---|---|---|
| `control` / `target` / `lines` | 必填 | 比特名与控制线的 port 名 |
| `coherence` | 必填 | 材料假设：`Q_int` 是比特的内禀品质因数，`T_phi` 是纯退相位时间。经控制线、馈线和读出腔的衰减由版图算出，不在这里写 |
| `detuning_MHz` / `EJ_over_EC` / `J_MHz` | 必填 | 优化范围：控制比特频率减目标比特频率、两个比特的 E_J/E_C（须在 20 与 200 之间）、耦合 J。门误差偏好大的 \|α\|，`EJ_over_EC` 通常停在下界，所以下界要按电荷噪声来定：E_J/E_C = 50 时 f01 随偏置电荷变化约 10 kHz，40 时约 70 kHz，而目标函数不含这一项 |
| `max_drive_MHz` | 必填 | 驱动幅度上限，按峰值 Rabi 频率计。不设上限时优化会选择控制链路给不出来的强驱动 |
| `sigma_f_MHz` | 可选，默认 0 | 单个比特频率的制造偏差。误差对它取平均，每个偏差情形各自重新标定脉冲 |
| `grid` | 可选，默认 `[61, 8]` | 首轮在（频率差，J）平面上粗扫的点数。控制比特双光子共振（频率差 = −α/2）的峰只有约 2 MHz 宽，程序在峰上自动加密取点，不靠这里的间距 |
| `max_rounds` / `tol` | 可选，默认 4 / `3%` | 轮数上限；预计的相对改善小于 `tol` 时停止 |

`targets:` 里必须有两个比特的 `f01_exact_GHz`、`anharmonicity_exact_MHz` 和它们的 `g_MHz`，`tune:` 里要有对应的 knob，因为优化改写的就是这五个数。其余 target（读出、`T1_port_us`）保持不变。

运行：`codesign(meta, out, workers=N)`。标定、粗扫和器件优化都用 N 个进程，所以调用脚本要写 `if __name__ == "__main__":`。中断后用 `resume=True` 续跑，已有 `tune.yaml` 的轮次不重新求解。输出文件见 [`SPEC.md`](SPEC.md) 的「门误差闭环」。

## 4. layout 与 template（`*.layout.yaml`，schema `quantum-dsl/layout/1`）

这一节讲怎么用 layout 文件和 template 来拼出芯片几何。想复用现成器件 template 的人看 §4.1 和 §4.3；想自己写 template 的人再看 §4.2 和 §4.5。

`*.layout.yaml` 是几何源。在 meta 文件里用 `layout:` 代替 `geo:` 来引用它。meta 文件的其余字段照旧，只是 `layers:` 表变成必填。两个文件缺一不可：layout 负责几何和每块金属属于哪个导体，meta 文件负责物理和计算域。

一份 layout 对应一个 gmsh 模型。各个步骤按顺序写进同一个模型：

1. template 实例。分两种：放置型用 `at` / `rot` / `mirror` 指定位置，连接型用 `from` / `to` 指定两端。
2. 手写 `.geo`。它只能增加面，不能改已有的面。
3. 最后按 `ground:` 建地。

手写 `.geo` 与 template 之间靠 gmsh 本来就有的三条途径交换信息：

- 解析器变量。layout 程序把参数和已放置实例的 port（如 `Q1_RO_x/y/a/w`）写成变量，`.geo` 直接当变量用。反过来，`.geo` 算出的面表、port、长度，由 layout 程序读回。
- OCC tag。
- Physical 名。两边各自挂名，累积在同一个模型里。

设计依据见 [`design/component-library.md`](design/component-library.md)。

例子：

- `examples/two_pads.layout.yaml`：与手写的 `two_pads.geo` 完全等价。
- `examples/xmon_readout.layout.yaml`：template、手写、定长 route、平面地都用到了。
- `examples/chen_2025_3x3.layout.yaml`：9 比特加 12 耦合器的阵列，flip-chip，芯片上没有地。
- `examples/xmon_pair_xy.layout.yaml`：两个 Xmon，各带控制线和读出腔，引线焊盘用 `launch`。

template 库在 `examples/lib/`：

| template | 说明 |
|---|---|
| `pad` | 矩形焊盘 |
| `xmon` | 接地 Xmon。`ro`（默认 1）画读出桨；`xy`（默认 0）画控制线的开路端，占北臂端，结移到西臂端 |
| `launch` | 引线焊盘，渐变到 CPW 宽度，port 是 `P`。只有 external face |
| `cpw_meander` | 连接型，定长 meander CPW |
| `cpw_route` | 连接型，带自动 routing（`planner: cpw`）。两个 port 不必正对；可以横平竖直地走、用拼接的区域、走自由角度 |
| `feed_tap` | 读出腔接直通 feedline 用的耦合焊盘，只有 external face |
| `disc_transmon` | 多导体，带可选的 external face |
| `bar_coupler` | 连接型，多导体 |
| `readout_claw` | readout claw，`chen_2025_cross` 用 |

“external face”指 template 里画出、但电学上属于别的导体的面，对应 template 的 `external` 键，详见 §4.2.2 和 §4.3。

### 4.1 layout 文件

顶层只有四个键：`schema` `templates` `steps` `ground`。

```yaml
schema: quantum-dsl/layout/1
templates: [lib]                                   # 模板搜索目录, 相对本文件; 省略 = 本文件所在目录
steps:                                             # 非空有序表: 步骤顺序 = 依赖顺序, 引用不到的端口 / frame 报错
  - {template: xmon, name: Q1, at: [0, 0], rot: 0, layers: {metal: m1, jj: jj}, E_J: 12.2GHz}   # 放置型
  - {geo: xmon_readout_launch.geo, ports: {F0: {port: f0(0), net: F0}}, etch: f0_etch()}        # 手写 .geo (只增不改)
  - {template: cpw_meander, name: R1, from: Q1.RO, to: F0, params: {R: 40, n_legs: 6, gap: 6},   # 连接型 (route: 同义)
     length: {mode: quarter_wave, f_r: 7GHz, film_nm: 200}}
ground: {sheet: {layer: m1, margin_um: 200}}       # 见下
```

template 的查找方式：对 `templates` 里的每个目录，依次找 `<dir>/<name>.yaml` 和 `<dir>/<name>/<name>.yaml`。同名的 `.geo` 放在 yaml 旁边。

步骤上允许的键只有下表这些，出现别的键会报错：

| 步骤键 | 适用 | 说明 |
|---|---|---|
| `template` / `route` | template 步骤 | template 名。`route` 是连接型步骤的同义写法 |
| `name` | template 步骤 | 必填。必须是标识符，全 layout 唯一。它就是 component 名 |
| `at` `rot` `mirror` | 放置型 | 实例的位置、旋转和镜像 |
| `from` `to` | 连接型 | route 两端的 port，写成 `实例.端口`，或手写步骤声明的 port 名 |
| `params` | template 步骤 | 覆盖 template `params` 的默认值 |
| `layers` | template 步骤 | 把 template 的层槽位对应到芯片层 |
| `E_J` / `L_J` / `squid` | template 步骤 | 结参数。template 有 `junction` 时必须恰好给一个 |
| `length` | 连接型 | 定长：按谐振频率或按固定长度确定 route 画多长 |
| `region` | 连接型（仅 `planner:` template） | 自动 routing 允许占用的区域 |
| `axis` | 连接型（仅 `planner:` template） | 自动 routing 时 path 的方向。默认 0，即横平竖直 |
| `geo` | 手写步骤 | `.geo` 文件路径，以及这个步骤专用的 `frame` / `ports` / `etch` / `layers` / `connect` |

允许哪些键，按步骤类型检查。template 步骤写 `frame:` / `connect:`，或者手写步骤写 `at:` / `params:`，都会报错。

各步骤键的补充规则：

- `name`：多导体 template 的 component 名是 `<name>_<岛键>`，其中岛键指 template `islands` 段里的条目键。嵌套 template 再加上父实例的前缀，成为 `<父>_<子>`。
- `at` `rot` `mirror`：
  - `at: [x, y]`，单位 µm，默认 `[0, 0]`。
  - `rot` 的单位是度，默认 0。
  - `mirror: x` 或 `mirror: y`。先沿局部坐标轴镜像，再旋转。
  - 连接型步骤写 `at` / `rot` 会报错，因为它的位置由两个 port 决定。
- `from` `to`：
  - 局部坐标的原点在 from port，+x 轴指向 to port。
  - 两个 port 必须同宽、同层，而且每个 port 只能被连一次。
  - 普通的连接型 template 要求两个 port 正对。`planner: cpw` 的 template（`cpw_route`）不要求正对，也不做位置变换，直接在芯片坐标里规划 path。
  - 连接型步骤只接受 `mirror: x`，它把 template 翻到 route 轴的另一侧（如 `bar_coupler` 的五边形那一侧）。`mirror: y` 会把从 from 到 to 的轴本身翻过来，所以报错。
- `params`：写了 template 里没有的参数会报错。值必须是有限的数，布尔值会被拒绝。
- `layers`：
  - 省略时，先找与槽位同名的芯片层。
  - 没有同名的层、而该 kind 的芯片层恰好只有一个时，取那一个。
  - 其它情况报错。kind 不兼容也报错。
  - 嵌套时，值可以写父 template 的槽位名。
- `E_J` / `L_J` / `squid`：给出后，这个实例自动进入 `circuit_model.qubits`（§4.6）。
- `length`：
  - 按波长定长：`{mode: quarter_wave | half_wave, f_r: 7GHz, film_nm: 200}`。三项都必填，template 还要有参数 `gap`。波长由 `cpw.guided_wavelength` 算出：中心导体宽取 port 宽，缝宽取 `gap`，介电常数与厚度取线所在的那一片芯片（`materials.substrate` 或 `materials.carrier`）。
  - 按固定长度：`{mode: fixed, L: 900um}`。不带单位的数按 µm 理解。
  - `fixed` 的 `L` 就是画出的中心线长度，直接写进 template 变量 `L`。按波长定长时，先从目标长度减去两端 port 的等效长度 `leq` 再写入。
  - template 必须用 `outputs.length` 把实际画出的长度报回来。它与目标不符时报错。
  - 结果记入 `subsystems`。
- `region`：
  - 写成 `[x0, y0, x1, y1]`，是芯片坐标下的一个矩形（µm）。也可以写成矩形的列表，取它们的并集，可以拼成 L 形、T 形、回字形。
  - 自动 routing 画出的全部图形，连同缝宽在内，必须落在并集之内。否则报错，并指出是哪一段超出外框多少，或切进哪条缝多少。
  - 矩形之间的缝隙就是障碍。L 形拐角落在缝隙里时，path 会自动绕开。
  - template 参数 `n_legs: 0`（自动决定腿数）必须配合 `region` 使用。
  - 不是 planner 的 template 写 `region` 会报错。
- `axis`：
  - 写数值时，表示 Manhattan routing 的基准角度，单位 deg。默认 0 就是横平竖直；`axis: 45` 让全部直段走 45° / 135°。
  - 写 `free` 时，用 Dubins path 走自由角度，route 可以是斜的。
  - 不是 planner 的 template 写 `axis` 会报错。
- `geo`：
  - 路径相对于 layout 文件。嵌套时相对于 template 目录。
  - 可选的 `frame: <实例全名>`：在该实例的局部坐标下画。
  - `ports:`：用输出变量声明 port，必须带 `net:`。
  - `etch:`：声明蚀刻工具面的面表。
  - `layers: <芯片层 id>`：指明蚀刻面在哪一层。本步骤挂名的面不止一层，或者没有挂名的面时必填。层不在层表里会报错。
  - `connect: {<net>: [端口, …]}`：把 template 画的 external face（claw / paddle）归入本步骤挂名的 component。详见下文“手写步骤的规则”和 §4.3。

`ground`（省略时等于 `none`）有四种写法：

| 写法 | 含义 |
|---|---|
| `none` | 不建地。全部蚀刻工具面被丢弃 |
| `{sheet: {layer: m1, margin_um: 200}}` | 在这个导体层上建一张地，名字是 `ground::m1::GND::sheet` |
| `{sheet: {layer: m1, box: [x0, y0, x1, y1]}}` | 同上，外框直接给出，用来画芯片的边界。金属必须全部在框内。不能与 `margin_um` 同时写 |
| `{sheet: [{layer: m1, …}, {layer: m2, …}]}` | 多层各建一张。没有建地的层上的蚀刻面被丢弃 |

- `none` 用于 flip-chip 的简化写法：地在 carrier chip 上，对应接地盒的顶面 `airbox.top_um`。
- 单层 `sheet` 的做法：先取该层的 metal 面加上其他高度的 metal 面的包围盒（同一高度的其他层不算），四周外扩 margin（默认 0）得到矩形，再减去该层全部蚀刻工具面（template 的 `etch` 加手写的 `etch:`）。如果蚀刻把整张地都减光了，会报错。
- 载片地写成 `{sheet: {layer: cpw, margin_um: 300}}`，其中 `cpw` 是载片层。它盖住比特片上的全部器件，载片上没有其他金属时也可以建。

手写步骤的规则：

- 只增不改：只能加面。不能 `Delete`，也不能对已有的面做布尔运算。layout 程序会在步骤前后给已有的面各做一次快照（质量和包围盒），发现变了就报错。想改 template 的形状，请给 template 加参数。
- 在文件里自己打 Physical 名（§2.1 的四段）。层那一段必须是芯片层 id，role 必须与层的 kind 一致（drawing 层例外）。名字全 layout 唯一。只能给本步骤新建的面挂名，一个面只属于一个组。
- port 声明写成 `ports: {F0: {port: f0(0), net: F0}}` 或 `{x: …, y: …, a: …, w: …, leq: 0, net: F0}`。`net` 必须是已有面的 component，而且只在一层上。port 名是扁平的，不带 `实例.` 前缀，全 layout 唯一。
- 合并手写文件之前，layout 程序把此刻已有的全部 port 写成变量 `<实例>_<端口>_x/y/a/w`，其中点换成下划线（`Q1.RO` 变成 `Q1_RO_x`）。手写 `.geo` 可以直接读这些变量。
- 每块新面都必须有归属：要么挂了 Physical 名，要么列在 `etch:` 里。否则报错。
- 把 external face 归到手写的导体名下，写 `connect: {H00: [Q00.E, Q10.W]}`。它的意思是：本步骤以 `H00` 挂名的金属接在这两个 port 上。
  - port 背后的 external face 改挂到 `H00` 名下，名字变成 `metal::ta::H00::E`。port 记为已使用。
  - 检查方式与连接型 template 相同：每一端都必须被 `H00` 的面真正碰到，隔着缝会报错。
  - port 如果属于某个导体（如 `pad` 的 `P.E`），net 必须就是那个导体的 component。写法是 `connect: {P: [P.E]}`，手写的面命名为 `metal::m::P::stub`。
  - 例子 `chen_2025_3x3_hand.layout.yaml`：把 12 个 `bar_coupler` 换成一步手写 `.geo`，claw 仍然由 `disc_transmon` 画。它与 template 路线得到同一套 Physical 名和 GDS 多边形。
- ⚠ **文件里不能定义 Macro**，否则 layout 程序报错。手写步骤的文件解析完就关闭，里面的宏体随之失效，同一进程里第二次跑 layout 时 gmsh 会在 `Call` 处出错。宏要放在单独的文件里，加 `If (!Exists(…))` 守卫，由手写文件 `Include` 进来。例子见 `chen_2025_3x3_bar_macros.geo`。

### 4.2 template 文件（`lib/<name>.yaml` + `lib/<name>.geo`）

一个 template 由同名的两个文件组成，放在 `templates:` 列出的目录里：`lib/<name>.yaml` 加 `lib/<name>.geo`，或者放在子目录里，即 `lib/<name>/<name>.yaml` 加 `.geo`。

- YAML 是接口：声明参数、层槽位、哪些输出面是导体 / external face / 蚀刻面、结、port、要记录的量。
- `.geo` 是局部坐标下的几何。
- 没有 `.geo` 的 template 必须有 `steps:`（§4.5）。

layout 程序负责调用 template。每实例化一次，它依次做这些事：

1. 把 yaml 引用的全部输出变量先填成 NaN。
2. 写入参数。
3. `merge` template 的 `.geo`。
4. 比较前后的面，得到新建的面。
5. 按实例的位置、旋转和镜像做变换。
6. 读回输出变量。
7. 把层槽位对应到芯片层。
8. 按实例名挂 Physical 名。

#### 4.2.1 最小完整例子（`lib/pad.yaml` + `lib/pad.geo`）

```yaml
# pad — 矩形焊盘 (一个导体, 四个边中点端口)。几何在 pad.geo (局部坐标), 这里是接口。
schema: quantum-dsl/template/1
params: {w: 80, h: 80, gap: 0}                 # µm; gap > 0 时出蚀刻 pocket (接地芯片用)
layers: {metal: conductor}                     # 槽位 → 实例上 layers: {metal: <芯片层>} 重定位
islands: {pad: {faces: pad_faces(), layer: metal}}
etch: [{faces: pocket(), layer: metal, if: gap}]
ports: {E: port(0), N: port(1), W: port(2), S: port(3)}   # 简写 = {x: port_x(i), y: port_y(i), a: port_a(i), w: port_w(i)}
```

```geo
// pad — 矩形焊盘模板 (局部坐标, 中心在原点)。接口见 pad.yaml。
SetFactory("OpenCASCADE");
_s = news; Rectangle(_s) = { -w/2, -h/2, 0, w, h };          // 参数 w, h 由版图生成程序写进解析器变量
pad_faces() = { _s };                                        // 输出: 面表 (yaml islands.pad.faces)
port_x() = { w/2, 0, -w/2, 0 };   port_y() = { 0, h/2, 0, -h/2 };
port_a() = { 0, Pi/2, Pi, -Pi/2 }; port_w() = { h, w, h, w };  // 输出: 端口四列表, 索引 = yaml port(i)
If (gap > 0)
  _p = news; Rectangle(_p) = { -w/2 - gap, -h/2 - gap, 0, w + 2*gap, h + 2*gap };
  pocket() = { _p };                                         // 条件输出: yaml 侧同一个开关 if: gap
EndIf
```

实例 `{template: pad, name: A, at: [-80, 0], layers: {metal: 1}}` 得到 `metal::1::A::pad` 和 port `A.E` … `A.S`。这与手写的 `two_pads.geo` 完全等价，`tests/test_layout.py` 里有断言。

#### 4.2.2 YAML 接口

顶层允许的键如下，出现别的键会报错：`schema` `kind` `planner` `params` `layers` `islands` `external` `etch` `junction` `ports` `outputs` `body` `steps`。

| 段 | 条目键 | 说明 |
|---|---|---|
| `schema` | — | `quantum-dsl/template/1`，逐字 |
| `kind` | `connect` | 写了表示连接型 template。放置型 template 不写 `kind` |
| `planner` | `cpw` | 自动 routing。必须同时有 `kind: connect` |
| `params` | 任意标识符到数的映射 | 参数的默认值。必须是有限的数，可以用 0/1 当开关 |
| `layers` | 槽位到 `conductor` / `junction` / `drawing` 的映射 | template 内部的层名。实例上的 `layers:` 把它对应到芯片层 |
| `islands` | `faces` `layer` | 把面表变量声明为导体 |
| `external` | `faces` `layer` `if` `inst` | external face：由本 template 画，但属于哪个导体由连到同名 port 的 route 决定 |
| `etch` | `faces` `layer` `if` | 蚀刻工具面。这一段是列表 |
| `junction` | `a` `b` `x1` `y1` `x2` `y2` `width` `layer` | 结。前七个键必填 |
| `ports` | `port` `x` `y` `a` `w` `layer` `leq` `if` `island` | port |
| `outputs` | 名字到变量的映射 | 要记录的量 |
| `body` | 岛键 | 多导体的连接型 template 必填：指明哪个导体是 route 本体 |
| `if` | 参数名 | 可选部件的开关：参数非零才读取这个条目 |
| `steps` | 子步骤表 | 嵌套（§4.5） |

值可以是数字，也可以是对 `.geo` 变量的引用：`name`（标量）、`name(i)`（列表的第 i 项）、`name()`（整个列表，用于 `faces`）。

各段的补充规则：

- `kind`：连接型 template 会被注入三个变量：`D`（两个 port 的距离）、`w`（port 宽）、`L`（步骤给了 `length:` 才有）。`params` 里不得声明与这三个同名的参数。
- `planner`：
  - 用了 `planner: cpw` 后，layout 程序不要求两个 port 正对，也不做位置变换，而是用 `route.plan_cpw` 在芯片坐标里规划中心线。默认走 Manhattan routing，`axis: free` 时用 Dubins path；定长时在直段上放 meander。算法见 [`design/auto-route.md`](design/auto-route.md)。
  - 规划结果通过列表变量注入 `.geo`：`_rt_n` / `_rt_kind(k)` / `_rt_p0(k)…_rt_p4(k)`。直段的五个数是 x1, y1, x2, y2, 0；圆弧的五个数是 cx, cy, R, a0, a1。
  - `params` 必须声明 `R` `n_legs` `gap` `lead` 四个参数：
    - `R` 可以写 `auto`，表示取最大可行的整数弯半径。解出的数记进 `subsystems.R_um`。
    - `n_legs` 是总腿数，0 表示自动。
    - `lead` 是两端各自先沿 port 法向直走的长度，圆弧从这段之后才开始，所以 port 面上永远是直段。0 表示关掉。
  - 步骤上可以给 `region:` 和 `axis:`（§4.1）。写 `mirror:` 会报错。
  - 样板见 `lib/cpw_route`。
- `params`：
  - 实例的 `params:` 覆盖默认值。写了未声明的名字会报错。
  - ⚠ 参数不要叫 `on` / `off` / `yes` / `no`，YAML 1.1 会把它们读成布尔值。
- `layers`：实例把槽位对应到芯片层时，kind 不符会报错。
- `islands`：
  - component 名的规则：单导体 template 等于实例名；多导体 template 是 `<实例>_<岛键>`；连接型 template 里 `body` 指定的那个导体等于 net 名（§4.3）。
  - Physical 名是 `metal::<层>::<component>::<岛键>`。
- `external`：
  - 连上之后，external face 的 component 等于 route 的 net，Physical 名是 `metal::<层>::<net>::<外挂键>`。
  - 画了 external face 却没有 route 连到它，会报错。
  - `inst` 只用于嵌套 template 的再导出（§4.5）。
- `etch`：蚀刻工具面按层记录。`ground` 是 `sheet` 时从地里减去，是 `none` 时丢弃。
- `junction`：
  - `a` / `b` 是岛键。`b` 可以写 `ground`，这时生成 `island:` 的单导体条目；否则生成 `islands: [a, b]` 的 floating 条目。
  - 层槽位必须对应到 junction 层。
  - 长度为 0 或宽度 ≤ 0 会报错。
  - 生成的矩形面叫 `jj::<层>::<实例>::jj`，只进 GDS。
- `ports`：
  - 简写 `"port(0)"` 等于 `{x: port_x(0), y: port_y(0), a: port_a(0), w: port_w(0)}`。简写可以和其它键一起用，如 `{port: port(0), if: claw_E}`。
  - `layer` 默认取第一个声明的槽位。`leq` 是端部焊盘对地电容折算的等效长度（physics §8.1），默认 0，按波长定长时从目标长度里扣掉。
  - port 的键名等于某个 `external` 键时，它是 external port，net 要等连接步骤来确定。
  - 否则 port 属于 `island:` 指定的导体。不写 `island:` 时，取 `body` 指定的导体，或单导体 template 里唯一的那个导体。多导体 template 不写 `island:` 会报错。
- `outputs`：其中 `length` 参与定长检查：连接型 template 实际画出的长度必须 == 注入的 `L`。
- `if`：
  - `external` / `etch` / `ports` 的条目都支持。
  - 指向没有声明的参数会报错。
  - port 的 `if` 与它对应的 external face 的 `if` 必须是同一个参数。

#### 4.2.3 `.geo` 侧协议

| 方向 | 变量 | 谁写 | 说明 |
|---|---|---|---|
| 入 | `params` 各键（`w` `gap` `ro` …） | layout 程序 | 默认值被实例的 `params:` 覆盖后写入解析器，`.geo` 直接当变量读 |
| 入 | `D` `w` `L` | layout 程序（连接型） | 从 from port（原点）沿 +x 到 to port `(D, 0)`。`w` 是 port 宽，`L` 是目标画出长度 |
| 出 | 面表 `xxx() = { tags }` | `.geo` | 由 yaml 的 `faces:` 引用。只能含本次 merge 新建的面 |
| 出 | `port_x()` `port_y()` `port_a()` `port_w()` | `.geo` | 四个平行的列表，索引对应 yaml 的 `port(i)`。也可以用任意标量（如 `ro_x`） |
| 出 | 结端点（`jj_x1` … `jj_y2`）、要记录的标量（`cpw_length`） | `.geo` | 名字任意，在 yaml 的 `junction:` / `outputs:` 里指名 |
| 内部 | `_xxx` | `.geo` | 临时量一律用 `_` 前缀 |

补充说明：

- 面表：一个导体可以由多块面组成，因为 OCC 的并运算不保证把它们合并成一块。
- `port_a()`：`a` 是外法向的角度，单位是弧度。
- `_xxx`：不带前缀的名字会串到别的 template 或手写步骤里去（§2.5）。

规则（违反会报错，或者让整个 gmsh 会话出错）：

- 首行写 `SetFactory("OpenCASCADE");`。引用宏库写 `Include "cpw_macros.geo";`，路径相对于 template 目录。include guard 保证多次实例化是安全的。
- 不打 Physical 名，名字由 layout 程序按 yaml 生成。
- 不定义 `Macro`，否则第二次实例化会报 "Redefinition of function"。
- 输出变量的 NaN 检查：merge 之前，layout 程序把 yaml 引用的全部输出变量设成 NaN。读回时仍是 NaN 就报错，所以漏赋值一定会被发现。条件输出放在 `If (flag != 0) … EndIf` 里，yaml 里对应的条目挂同一个 `if: flag`。
- 前置检查用 `Error("…", 值)`：几何自相矛盾时在 gmsh 这一层就停下。例如 `bar_coupler` 的五边形超出了条。
- `Call X;` 独占一行（§2.5）。

#### 4.2.4 放置型全功能样板（`lib/xmon.yaml`）

```yaml
# xmon — 接地 Xmon: 十字导体 + 同形 moat (蚀刻) + 北臂端结 + 可选读出耦合桨 (外挂面 RO) + 可选控制线开路端 (外挂面 XY)。
schema: quantum-dsl/template/1
params: {arm_w: 30, arm_L: 340, gap: 32, jj_w: 2, ro: 1, ro_gap: 20, ro_pad_w: 20, ro_pad_h: 120, ro_w: 10,
         xy: 0, xy_gap: 60, xy_w: 10, xy_cut: 6, xy_l: 20}
layers: {metal: conductor, jj: junction}
islands: {island: {faces: island(), layer: metal}}
external:                                                          # 由本模板画, net 由连到同名口的路由决定
  RO: {faces: ro_pad(), layer: metal, if: ro}
  XY: {faces: xy_end(), layer: metal, if: xy}
etch:
  - {faces: moat(), layer: metal}
  - {faces: ro_pocket(), layer: metal, if: ro}
  - {faces: xy_pocket(), layer: metal, if: xy}
junction: {a: island, b: ground, x1: jj_x1, y1: jj_y1, x2: jj_x2, y2: jj_y2, width: jj_w, layer: jj}
ports:                                                             # 端面中点 (局部), 外法向 rad, 宽 = CPW 宽
  RO: {x: ro_x, y: 0, a: 0, w: ro_w, leq: ro_leq, if: ro}
  XY: {x: 0, y: xy_y, a: xy_a, w: xy_w, if: xy}
```

`xmon.geo` 的输出：

- `island()`：两个矩形的 `BooleanUnion`。
- `moat()`：同样的形状外扩 `gap`。
- `jj_x1..jj_y2`：结的两个端点，从北臂末端到地；`xy: 1` 时从西臂末端到地。
- 在 `If (ro != 0)` 里输出 `ro_pad()`、`ro_pocket()`、`ro_x`、`ro_leq`。`ro_leq` 的式子只对默认的焊盘宽度、缝宽和 10/6 µm CPW 截面标定过。
- 在 `If (xy != 0)` 里输出 `xy_end()`、`xy_pocket()`、`xy_y`、`xy_a`。

实例 `{template: xmon, name: Q1, layers: {metal: m1, jj: jj}, E_J: 12.2GHz}` 的结果：

- 得到 `metal::m1::Q1::island` 和 `jj::jj::Q1::jj`，external face 等待有 route 连到 `Q1.RO`。
- `circuit_model.qubits` 里得到 `{name: Q1, island: Q1, E_J: …}`。

`params: {xy: 1}` 另画一段控制线的开路端，external face 是 `XY`，要有 route 连到 `Q1.XY`。`xy_gap` 是臂端到开路端面的距离，决定驱动强度和经控制线的 T1。

写 `params: {ro: 0}` 可以关掉 readout paddle。这时没有 external face，这个比特可以单独成一份 layout。

#### 4.2.5 连接型样板（`lib/cpw_meander`、`lib/bar_coupler`）

```yaml
# cpw_meander — 端口到端口的定长蛇形 CPW (连接型: from/to 两个正对端口, 宽度继承端口)。
schema: quantum-dsl/template/1
kind: connect
params: {R: 40, n_legs: 8, gap: 6}
layers: {metal: conductor}
islands: {cpw: {faces: cpw_centre(), layer: metal}}     # 单导体 = 连线本体: 与两端并成一个 net
etch: [{faces: cpw_etch(), layer: metal}]
outputs: {length: cpw_length}                           # 步骤给 length: 时必须 == 注入的 L
```

```geo
// cpw_meander — 从原点 (from 口) 沿 +x 到 (D, 0) (to 口) 的定长蛇形。注入 D, w, L; 参数 R, n_legs, gap。
SetFactory("OpenCASCADE");
Include "cpw_macros.geo";
_lib_x1 = 0; _lib_y1 = 0; _lib_x2 = D; _lib_y2 = 0; _lib_w = w;
_lib_R = R; _lib_n = n_legs; _lib_L = L;
Call LIB_CPW_MEANDER;
cpw_centre() = _lib_faces();  cpw_length = _lib_mlen;
_lib_w = w + 2*gap;
Call LIB_CPW_MEANDER;
cpw_etch() = _lib_faces();                              // 同一路径、宽 w + 2 gap 的缝工具面
```

多导体的连接型 template（`lib/bar_coupler.yaml`）用 `body:` 指明哪个导体是 route 本体。另一个导体照常命名为 `<步骤名>_<岛键>`。结可以跨在两个导体之间：

```yaml
schema: quantum-dsl/template/1
kind: connect
params: {pent_w: 482.1, pent_wall: 182.5, pent_h: 423.1, pent_gap: 77, pent_off: 372.5, jj_w: 5}
layers: {metal: conductor, jj: junction}
body: bar
islands: {bar: {faces: bar(), layer: metal}, pent: {faces: pent(), layer: metal}}
junction: {a: bar, b: pent, x1: jj_x1, y1: jj_y1, x2: jj_x2, y2: jj_y2, width: jj_w, layer: jj}
```

步骤 `{template: bar_coupler, name: H00, from: Q00.E, to: Q10.W, …, E_J: 21.1GHz}` 的结果：

- 条加两只 claw 合成导体 `H00`，五边形是 `H00_pent`。
- 结条目是 `{name: H00, islands: [H00, H00_pent]}`。
- 五边形画在局部 +y 一侧。用 `mirror: x` 可以翻到另一侧，纵向的耦合器就这样用。

#### 4.2.6 多导体 + 可选 external face（`lib/disc_transmon.yaml`）

```yaml
schema: quantum-dsl/template/1
params: {dia: 523.6, slot: 77.2, slot_deg: -45, jj_w: 5,
         claw_E: 1, claw_N: 1, claw_W: 1, claw_S: 1, gap: 9.6, claw_t: 28.9, claw_deg: 23.65, stub: 20, bar_w: 38.5}
layers: {metal: conductor, jj: junction}
islands: {a: {faces: half_a(), layer: metal}, b: {faces: half_b(), layer: metal}}     # component = <实例>_a / <实例>_b
external:
  E: {faces: faces_E(), layer: metal, if: claw_E}          # 爪由本模板画 (与盘共形), 电学归连上来的 bar_coupler
  N: {faces: faces_N(), layer: metal, if: claw_N}
  W: {faces: faces_W(), layer: metal, if: claw_W}
  S: {faces: faces_S(), layer: metal, if: claw_S}
junction: {a: a, b: b, x1: jj_x1, y1: jj_y1, x2: jj_x2, y2: jj_y2, width: jj_w, layer: jj}   # 不接地: islands: [<实例>_a, <实例>_b]
ports: {E: {port: port(0), if: claw_E}, N: {port: port(1), if: claw_N},
        W: {port: port(2), if: claw_W}, S: {port: port(3), if: claw_S}}                   # 与 external 同键 → 外挂端口
```

- `.geo` 里用 `For _k In {0:3}`，按 `_on() = { claw_E, claw_N, claw_W, claw_S }` 有条件地画 claw。`port_*()` 四个列表无条件赋值。yaml 靠同一个 `if:` 决定读哪几个。
- 阵列最外圈的比特在没有邻居的方向上，要用 `params: {claw_W: 0}` 把 claw 关掉。否则会因为“画了没人连”而报错。

#### 4.2.7 宏库文件（`lib/cpw_macros.geo`）

```geo
SetFactory("OpenCASCADE");
If (!Exists(_CPW_MACROS_INCLUDED))        // include guard: 每实例化一次就 Include 一次, 不能重定义
_CPW_MACROS_INCLUDED = 1;

Macro LIB_CPW                              // 入参 _lib_x1 _lib_y1 _lib_x2 _lib_y2 _lib_w → 输出 _lib_s (面), _lib_len
  ...
Return

Macro LIB_CPW_ARC                          // _lib_cx _lib_cy _lib_R _lib_a0 _lib_a1 _lib_w → _lib_s
  ...
Return

Macro LIB_CPW_MEANDER                      // _lib_x1.._lib_y2 _lib_w _lib_R _lib_n _lib_L → _lib_faces(), _lib_mlen, _lib_amp
  ...
Return
EndIf
```

- 宏库只做几何：只建面、写输出变量，不打 Physical 名。
- 宏名用 `LIB_` 前缀，入参和出参用 `_lib_` 前缀，原因见 §2.5。
- 自检用 `Error(...)`。例如 `LIB_CPW_ARC` 拒绝 |Δ角| ≥ π 和内径 ≤ 0。

### 4.3 port、route 与 net

这一小节说明 port 是什么、route 怎样把几块金属合并成一个导体。net 指电学上连在一起的一组面，它的名字就是这些面的 component。

port：

- 一个 port 由五项组成：端面中点、外法向、宽、层、等效长度。哪个 template 或步骤画了那块面，就由它给出 port。
- 实例放置之后，port 随实例的位置、镜像和旋转一起变换。
- port 表 `Layout.ports` 的键：template 给出的 port 是 `实例全名.端口`（如 `Q1.RO`、嵌套的 `P_L.E`），手写 port 就是声明时的名字（`F0`）。

route 的几何要求：

- route 只能接 port，宽度继承 port 的宽度。两端宽度不同会报错（taper 尚未实现）。
- 每个 port 只能被连一次。
- 普通的连接型 template（`cpw_meander` / `bar_coupler`）要求两个 port 正对，不正对会报错。
- 两个 port 不正对时有两个办法：
  - 用 `cpw_route`（`planner: cpw`，§4.2.2）自动 routing。
  - 用手写 `.geo` 加 `connect:`。

route 是电连接：

- route 本体和两端的 external face 并成一个 net。route 本体必须真正碰到每一端（external face 或导体），隔着缝会报错。
- net 名的规则：
  - 两端里恰好有一端是导体：net 取该导体的名字。
  - 两端都不是导体：net 取步骤名。
  - 两端都是导体：报错。两块已有名字的导体在电学上合并后，没有唯一的名字可用。解决办法是把其中一端改成 external face，或者把它们画成一个实例。
- route 本体（`body:` 指定的导体）的 component 就是 net 名。template 里其它导体仍然是 `<步骤名>_<岛键>`。
- 例一：`bar_coupler` 步骤 `H00` 连两只 claw（external face）。条加两只 claw 成为 `H00`，五边形是 `H00_pent`，结条目是 `islands: [H00, H00_pent]`。
- 例二：`xmon_readout` 的 `R1` 从 readout paddle（external face）连到手写的焊盘 `F0`（导体）。paddle、meander、焊盘合起来成为 `F0`。
- 手写步骤也能接 port：`connect: {net: [端口…]}`（§4.1）把 external face 归入手写挂名的 net。net 名就是 Physical 名的 component 段。

检查：

- 不同 net 的导体面在同一高度上相交或相切（距离 ≤ 1e-6 µm）就是短路，会报错，分属两个层也一样。通常是漏了蚀刻或缝。同一个 net 的面互相重叠是允许的。
- 每块面都必须有归属，即属于导体、external face、蚀刻面、结、手写 Physical 名之一，否则报错。external face 没有 route 连到它也报错。

### 4.4 生成的 Physical 名一览

| 来源 | 名字 |
|---|---|
| template 里的导体 | `metal::<芯片层>::<component>::<岛键>`（`metal::ta::Q00_a::a`、`metal::m1::Q1::island`） |
| external face（连上后） | `metal::<芯片层>::<net>::<外挂键>`（`metal::ta::H00::E`、`metal::m1::F0::RO`） |
| route 本体 | `metal::<芯片层>::<net>::<岛键>`（`metal::ta::H00::bar`、`metal::m1::F0::cpw`） |
| 结 | `jj::<芯片层>::<实例全名>::jj` |
| 地 | `ground::<芯片层>::GND::sheet` |
| 手写步骤 | 文件里写的原样 |

全部名字必须唯一。layout 程序生成的名字与手写的名字相同时报错。分 block 用的 `for_block(components)` 只给 `components` 里的 component 挂名。

### 4.5 嵌套 template 与再导出

这一小节讲怎样用几个现成 template 组合出一个新 template。

template 可以没有 `.geo`，只由 `steps:` 组成：

- 子步骤的语法与 §4.1 相同。
- `templates` 的搜索路径是 template 所在目录，加上父级的搜索路径。
- 子实例名是 `<父>_<子>`。
- 子步骤的 `layers:` 值可以写父 template 的槽位名，它经过父 template 再对应到芯片层。

没有 `.geo` 的父 template 可以把子实例的 port 和面再导出：

```yaml
schema: quantum-dsl/template/1
layers: {metal: conductor}
steps:
  - {template: pad, name: L, at: [-100, 0], params: {w: 40, h: 20}}
  - {template: pad, name: R, at: [100, 0],  params: {w: 40, h: 20}, mirror: x}
ports: {E: R.E, W: L.W}            # 子端口 P_R.E 改名为 P.E (原名不再可用)
external: {C: {inst: R}}           # 子实例 R 的导体面变成父的外挂面 (等人来连); 其端口随之变外挂端口
```

顶层写 `{template: pair, name: P, at: [0, 0], rot: 90}` 之后：

- `P.E` 可以作为 route 的端点。
- 没有再导出的 `P_L.E` 仍然可以按子实例名访问，它的 component 是 `P_L`（`metal::<层>::P_L::pad`）。

带 `.geo` 的 template 也能加 `steps:`，顺序是先 `.geo`、后子步骤。但它不支持用点号或 `inst` 做再导出。

### 4.6 layout 程序给出的记录（`compile_layout(meta)` 返回的 `Layout`）

`compile_layout(meta)` 返回一个 `Layout` 对象，它有下面这些属性：

| 属性 | 内容 |
|---|---|
| `qubits` | 每个带 `junction` 的实例一条结条目 |
| `subsystems` | 每条带 `length:` 的 route 一条记录 |
| `ports` | 全部 port（§4.3），已连接的带 `net` |
| `inputs` | layout 用到的全部输入文件，都进 manifest |
| `for_block(components)` | block 视图（§3.3） |

各属性的细节：

- `qubits`：
  - 条目是 `{name: <实例全名>, island: <comp>}` 或 `{islands: [a, b]}`，再加上 `E_J`（Hz）、`L_J`（H）或 `squid: {E_J1, E_J2, flux}`。
  - `build()` 把它与 meta 文件里手写的条目合并，同名条目必须一致。
- `subsystems`：
  - 条目是 `{name: <net>, route: <步骤名>, kind: cpw_resonator, mode, width_um, length_total_um, equiv_length_um, length_drawn_um}`。
  - 按波长定长的条目另有 `f_r_hz, lambda_g_um, gap_um, film_nm, z0_ohm`。
  - `planner: cpw` template 的条目另有 `route_primitives, R_um`。
  - 这些条目追加到 meta 文件的 `subsystems` 之后，写进 `results.yaml`。
- `inputs`：包括 layout 文件、用到的 template yaml 和 `.geo`、手写 `.geo`，以及它们递归 `Include` 的宏库。所以改了宏库，哈希也会变。

`Layout` 本身是一个可调用的几何源，`load_geo` / `build_gds` / `build_mesh` / `build` 都可以直接接受它。公共 API 见 [`architecture.md`](architecture.md)。

## 5. 常见错误

这一节列出最容易出错的地方，以及对应的报错信息和改法。输入报错或者结果明显不对时，先来这里查。

1. ⚠ **floating 的两块 pad 写成同一个 component。** 结果是结被短路，而且没有报错。写法见 §2.3。template 路线会自动做对。
2. `L_J: 10`（没有单位）会报错。应写 `10nH`。
3. 用了 `open` 边界但没有 `ground::` 面：`palace_config` 报错，因为所有导体都悬浮时问题是奇异的。加一张 ground sheet，或者用默认的接地盒。
4. meta 文件、layout、template 的键拼错（`meshh`、`iff`、`connnect`）：报错并列出合法的键。template 子条目的键也会检查。meta 文件里不检查的段见 §3 开头。
5. `airbox.side_um` 太小：导体贴近外壁会使耦合偏大（实测 +13–17%）。外壁到导体的距离至少要有缝宽的几十倍。two_pads 的 80 µm 是为了做回归测试而刻意缩小的，不是推荐值。
6. 只报一档网格的数字：复杂几何在单一网格上有百分之几量级的不确定度。报数之前请做两档网格（如最大尺寸 40 µm、导体边缘处 4 µm，与最大尺寸 20 µm、导体边缘处 2 µm），看相对变化。
7. 在 `.geo` 注释里写示例 Physical 名：可以，按 block 派生时会跳过 `//` 注释。但不要写成没有注释掉的语句。
8. 把 JJ 画成 metal：它会被当成导体桥，把两块 pad 短路。role 应该用 `jj`，它会自动从静电几何中删除。
9. layout 里两块金属挨上了（pad 直接落在地上、忘了 `gap` 或蚀刻）：layout 程序报 short。给 template `gap` 参数，或者加 `etch`。
10. 在 template 或手写步骤的 `.geo` 里定义 Macro：layout 程序报错，原因见 §4.1。宏应放在带 include guard 的库里再 `Include`，名字加 `LIB_` / `_lib_` 前缀（§2.5）。宏库没有 include guard 时报 "Redefinition of function"。
11. `Call X;` 后面同一行接着写语句：报 "Unknown variable"。`Call` 要独占一行。
12. YAML 1.1 布尔值：`on` / `off` / `yes` / `no` 会被读成 `True` / `False`。不要拿它们当参数名或槽位名。数值参数写 `1` / `0`。
13. 连接型步骤写 `at:` / `rot:` / `mirror: y`：报错。它的位置由两个 port 决定，只有 `mirror: x` 有意义。
14. `templates:` 漏了 `lib`：报 "template 'xmon' not found"。路径相对于 layout 文件。
15. `if:` 指向的参数没有在 `params` 里声明：报错，而不是当作“关闭”。port 与 external face 的 `if` 要用同一个参数。
16. 画了 claw 或 paddle 却没有 route 连到它（`disc_transmon` 的外圈比特、`xmon` 没接读出）：报 "nothing connects"。用 `params: {claw_W: 0}` / `{ro: 0}` 关掉。
17. 只想跑一个 block 却调用了 `build(m, out)`：它会先给整个芯片生成网格（`chen_2025_3x3` 整个芯片约 9M 个四面体）。应该用 `build(m, out, blocks=["H01"])`。
18. 接了 port 却没有碰到（手写 `connect:` 的条差几 µm 够不到 claw、template 的 route 本体没画到 from port）：报 "not touched by" / "does not touch island"。
