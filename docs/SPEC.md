# 需求说明

本文列出 quantum_dsl 必须做到的事。每一条需求都有对应的测试，测试函数的说明文字第一行写着「契约「需求名」」，指回这里的条目。要加新功能时，先在本文加一条需求，再写测试，最后写实现。需求按名字引用，不编号。

本文只说明「软件保证什么」：接受什么输入、给出什么输出、什么情况下报错。其他问题请看：

- 输入文件怎么写：[`grammar.md`](grammar.md)
- 计算方法和依据：[`physics.md`](physics.md)
- 版图生成与自动布线 的算法：[`design/`](design/)
- 代码结构：[`architecture.md`](architecture.md)

## 1. 范围

**软件做什么。** 输入是一份几何文件和一份 meta 文件。几何文件可以是 Gmsh 的 `.geo`（OpenCASCADE 内核，长度单位微米），也可以是由 template 拼成的 layout 文件 `*.layout.yaml`。meta 文件是 `*.meta.yaml`。软件依次完成下面几步：

1. 生成 GDS layout 文件（用 gdstk）。
2. 生成三维网格（用 gmsh），调用 Palace 做静电仿真，得到各导体之间的电容矩阵。
3. 由电容矩阵计算电路参数：比特的充电能、频率、非谐性，比特之间的耦合强度，读出腔的频率、线宽等。
4. 可选：按给定的 target 自动调整版图参数（`tune`）。
5. 可选：仿真单比特门和两比特门，给出门误差（用 SuperGrad）。
6. 可选：对两比特芯片，按门误差自动改写频率、非谐性和耦合的 target，再调整版图，循环到误差不再改善（`codesign`）。

**软件不做什么。** 不依赖 qiskit_metal；不支持旧版的 `.metal.yaml` 输入和旧版的 YAML template 引擎；不提供命令行工具，只有 Python 接口。

**运行环境。** Python 3.13 及以上。必需的依赖只有 `pyyaml`、`shapely`、`threadpoolctl`。`gmsh`、`gdstk`、`supergrad` 是可选依赖，执行 `import quantum_dsl` 时不能加载它们。

## 2. 全局约定

下面六条贯穿所有模块。

1. **面的命名。** 几何文件里每个有意义的面都要起名，格式是 `"<role>::<layer>::<component>::<primitive>"`。`role` 只能是 metal、ground、jj、substrate、port、symmetry 之一。约瑟夫森结（jj）按 lumped element 处理：它会画进 GDS，但不参加静电仿真。
2. **导体名就是 `component` 段。** 电容矩阵的行列标签、电路模型里引用的导体、block 拼接时的节点名，用的都是它。名字相同的面属于同一块导体。floating transmon 有两块金属，必须起两个不同的导体名（例如 `QB1_t` 和 `QB1_b`）。如果起成同一个名字，两块金属会被当成一块，相当于把结短路，旧版本里这样做曾使总电容错到 1.70 倍。哪两块导体组成一个比特，写在 meta 文件的 `circuit_model.qubits[].islands` 里。
3. **长度单位是微米。** 软件内部一律用微米，GDS 文件里的坐标也是微米（`unit=1e-6`）。微米到米的换算只在一处发生：Palace 配置里的 `Model.L0 = 1e-6`。别处不得再做缩放。
4. **测试里的参考值只来自物理和解析公式，不来自别的软件的输出。** 包括：两焊盘例子 two_pads 实测的电容矩阵（physics §7）、由电容矩阵求电路参数的解析结果、共面波导公式的自洽性、不做旋转波近似的色散位移、四分之一波长谐振腔的等效电感电容、Schur 消元的手算结果。
5. **输入有问题时抛出异常。** 包括 meta 文件里出现不认识的键、有导体没被任何元件引用、名字拼错、结果里出现 NaN 或无穷大。异常信息说明是哪一处、可以怎么改。
6. **按 block 求解是近似。** 把芯片分成几个 block 分别求解时，两块导体之间的直接电容只有在它们出现在同一个 block 里时才算得出来；不在同一个 block 的两块导体，直接电容按零处理，而这个量并不总是可以忽略。所以设计上有意直接耦合的两块导体，必须放进同一个 block（physics §11）。

## 3. meta 文件的结构

meta 文件的格式标识是 `quantum-dsl/meta/1`。下面是它的骨架，每个字段的详细说明见 grammar §3。

```yaml
schema: quantum-dsl/meta/1
geo: two_pads.geo                    # 几何文件; 或写 layout: x.layout.yaml 并配 layers: {...}（grammar §4）
materials:
  substrate: {eps_r: 11.45, thickness_um: 100}
airbox: {top_um: 120, bottom_um: 120, side_um: 80}          # airbox
mesh: {max_size_um: 40, min_size_um: 4}
solver: {type: electrostatic, order: 2}   # 可选 outer_boundary: ground|open; amr: {...}
gds:
  by_role:
    metal: {layer: 1, datatype: 0}
circuit_model:
  qubits:
    - {name: A, island: A, L_J: 10nH}                       # grounded 比特: 一块导体
    # - {name: QB1, islands: [QB1_t, QB1_b], E_J: 12.2GHz}  # floating 比特: 两块导体; L_J 与 E_J 只写一个
  # resonators: / ports: / floating:                        # 没有结的导体, 三种处理方式选一种
extract: {blocks: [{name: A, components: [A]}]}             # 可选: 按 block 求解
targets: {...}                                              # 可选: target 与允许偏差
tune: {...}                                                 # 可选: 按 target 自动调整版图
gates: [{name: XA, kind: x_drag, qubit: A, t_gate: 20ns}]   # 可选: 门仿真
codesign: {...}                                             # 可选: 门误差与 target 的闭环
subsystems: [...]                                           # 可选: 原样写进结果文件的附加记录
```

## 4. 需求条目

每条的写法：需求名、对应的函数、软件保证的行为、对应的测试。

### 4.1 读取输入

**import 纯度**

- `import quantum_dsl` 不加载 gmsh、gdstk 等重型库。
- 要求 Python 3.13 及以上，全程不出现 qiskit_metal。
- 测试：`test_pipeline.py::test_import_is_light_and_metal_free`

**单位**

- `parse_length("0.5mm")` 返回 `500.0`，单位微米。不带单位的数按微米算。
- `parse_quantity("10nH")` 返回 `1e-8`，国际单位制。必须带单位，否则报错。
- 换算后不是有限数（例如 `"1e400um"`）时报错。meta 里的网格尺寸、airbox 尺寸和百分比容差也这样检查。
- 测试：`test_frontend.py::test_parse_length_to_um`、`::test_parse_quantity_to_si_requires_unit`、`::test_overflowing_numbers_are_rejected`

**.geo 加载**

- `load_geo(path)` 返回 `Geo`，其中 `.physicals` 是所有已命名的面（每个带 name、role、layer、component、primitive），`.bbox_um` 是包围盒。
- 测试：`test_frontend.py::test_load_geo_*`

**meta 加载**

- `load_meta(path)` 返回 `Meta`。顶层出现不认识的键就报错。
- 测试：`test_frontend.py::test_load_meta_*`

**圆角 cell**

- `rounded_polygon(points, radius_um)` 把多边形的角倒圆，返回顶点列表。
- `emit_geo(cells)` 生成 `.geo` 文本，这段文本能被 `load_geo` 读回来。
- 测试：`test_frontend.py::test_rounded_polygon_area`、`::test_emit_geo_roundtrip`

### 4.2 生成版图、网格并求解

**GDS**

- `build_gds(source, meta, out)` 写出 GDS 文件并返回路径。`source` 可以是 `.geo` 路径，也可以是版图对象 `Layout`。
- 坐标按微米原样写出。面到 GDS 图层的对应关系取自 `layers` 表；没有 `layers` 表时取自 `gds.by_role`。
- 测试：`test_pipeline.py::test_build_gds_two_pads_roundtrip`

**倒装芯片**

两片芯片面对面放置，中间是真空间隙。比特片（`materials.substrate`）的金属面在 z = 0，载片（`materials.carrier`）的金属面在 z = `gap_um`。写法见 grammar §3.2，物理见 physics §3。

- `layers.<id>.z_um` 给出一层的高度，省略时为 0。取值只能是 0 或 `materials.carrier.gap_um`，其他值报错。没有写 `z_um` 的 meta 文件，除下面的短路检查外，行为与以前相同。
- 几何都在 z = 0 平面里画。layout 在收尾时把各层抬到自己的高度；手写 `.geo` 由 `build_mesh` 抬，已经画在该高度的面不动，画在别处的报错。
- 短路检查按高度进行：同一高度上不同导体相碰是短路，包括分属两个层的情形；不同高度的上下重叠不是。
- `ground: {sheet: {layer: …}}` 可以建在载片层上，外框取本层的金属加上另一高度的金属，只减去本层的蚀刻区。
- 按波长定长的连线，截面参数取自所在的那一片芯片。对面芯片的影响不计入（physics §9）。
- GDS 中各层使用同一套俯视坐标，不做镜像。预览图把载片金属画在下面，用另一种颜色。
- 载片上有金属时不支持 `extract.blocks`，会报错，因为 block 只保留列出的导体，载片地会丢失。手写 `.geo` 不写 `z_um`、直接画在载片高度时同样报错。
- 测试：`test_flipchip.py`、`test_drive.py::test_carrier`

**网格**

- `build_mesh(source, meta, out)` 返回 `Mesh`，包含导体标签 `.labels`、各导体的面组 `.conductor_groups`、单元数 `.num_cells` 等。
- 金属按没有厚度的面处理，imprint 在芯片介质与真空的交界面上，作为边界面参加仿真。金属面不在芯片表面上时报错。
- 生成的网格为空时报错。
- 测试：`test_pipeline.py::test_build_mesh_two_pads`

**Palace**

- `palace_config(mesh, meta, out)` 生成 Palace 的配置并返回字典。
- `parse_capacitance(postpro, labels)` 读取 Palace 输出的电容矩阵，返回 `Cap`，包含 `.labels`、`.maxwell_fF`、`.mutual_fF`。
- `solver` 下只允许 `type`、`order`、`outer_boundary`、`amr` 四个键，拼错报错。
- `solver.amr` 可选，用来打开 Palace 的 AMR，写法是 `{max_its, tol?, max_size?, update_fraction?, nonconformal?}`，对应 Palace 配置的 `Model.Refinement`。不写这一项时，生成的配置与以前逐字节相同。Palace 的 `SaveAdaptMesh` 选项不开放。加密后的最终结果在顶层的 `postpro` 目录（physics §6、§14）。
- 测试：`test_pipeline.py::test_palace_config_shape`、`::test_parse_capacitance_verbatim_csv_and_nan_guard`、`test_amr.py`

**build 编排**

- `build(meta, out, solve=False)` 一次完成上面各步，返回 `{gds, gds_png, mesh, config, manifest}`。
- `manifest` 记录每个输入文件的 sha256 和全部输出文件。`<stem>.gds.png` 是 GDS 的预览图。
- 测试：`test_pipeline.py::test_build_no_solve_artifacts_and_manifest`

**划分 block**

- meta 文件里写了 `extract.blocks` 时，为每个 block 生成只含该 block 的导体的几何文件 `block_<name>.geo` 和各自的 Palace 配置，结果目录是 `postpro_block_<name>`。
- 不在同一个 block、但几何上离得很近的导体，以及出现在多个 block 里的导体，会给出警告。
- `build(blocks=[...])` 只处理指定的 block，不生成整个芯片的网格。同时给 `solve=True` 时逐个 block 求解，写出 `block_<name>.results.yaml`，格式与整片的结果文件相同。
- 测试：`test_pipeline.py::test_extract_blocks_derived_and_scoped`、`::test_build_blocks_only_skips_the_whole_chip`

**网格收敛**

- `converge(meta, out, scales=(1.0, 0.6))` 把 `mesh.max_size_um` 和 `mesh.min_size_um` 同时乘以每个比例，各求解一次，结果放在 `out/mesh_x<s>/`，返回 `{runs, convergence, doc}`。
- `convergence.yaml` 记录最细两档之间的相对变化，计算方式是（细 − 次细）/ |细|，对电容矩阵的每个元素和每个电路参数都算。
- 测试：`test_pipeline.py::test_converge_scales_mesh_and_diffs_finest_two`、`test_live.py::test_two_pads_converge`

### 4.3 由电容矩阵计算电路参数

**电路模型**

- `solve_circuit_model(labels, maxwell_fF, junctions)` 返回比特参数 `.qubits` 和比特之间的耦合 `.couplings`，后者包含耦合强度 g、电容分压比 β 和静态 ZZ `zz_MHz`。
- 支持 grounded 比特、floating 比特（两块导体，取差模）和 SQUID。输入里有 NaN 时报错。
- `zz_MHz` 由两个 transmon 加电荷耦合的哈密顿量数值对角化得到，不依赖 SuperGrad（physics §8.2）。
- 测试：`test_physics.py::test_single_island_closed_form` 等、`::test_static_zz_exact_diagonalization`

**拼装**

- `assemble(cells, keep)` 把划分 block 求得的几个电容矩阵合并成一个：同名导体的电容相加，不在 `keep` 里的导体用 Schur 消元消去。返回 `.labels` 和 `.maxwell_fF`。
- 测试：`test_physics.py::test_assemble_*`

**CPW**

- `guided_wavelength(...)` 和 `lumped_cpw(...)` 计算共面波导的波长、特征阻抗和单位长度参数，椭圆积分用算术几何平均法。
- 特征阻抗和波长由总电感（几何电感加动态电感）算出，各个量之间自洽。
- 测试：`test_physics.py::test_cpw_*`

**子系统**

- `resonator_lumped_lc(f, Z0, mode)` 给出传输线谐振腔在谐振点附近的等效电感和电容。
- `dispersive_shift_hz(g, f_r, E_C, E_J)` 给出色散位移，能级和电荷矩阵元取电荷基精确值。`purcell_rate(κ, g, f01, f_r, mode)` 给出比特经读出腔的衰减率，失谐大时也成立。
- 测试：`test_physics.py::test_resonator_lumped_lc_half_and_quarter_wave`、`::test_dispersive_shift_matches_diagonalisation`、`::test_purcell_rate_matches_transmission_line`

**读出链路**

没有结的导体（读出腔、feedline、孤立金属）必须在 meta 文件里说明怎么处理，不说明就报错。`solve_circuit_model(..., resonators, ports, floating)` 支持三种处理方式（physics §8.1）：

- `floating`：孤立金属，按总电荷为零消去。它给读出腔增加的对地负载计入腔频。
- `ports`：接外部线路的 port，交流上接地。它与比特之间的电容决定比特经这个 port 的衰减率 `Γ = ω²ΣC_kp²R / C_eff`。floating 比特的 C_kp 先按总电荷为零消去共模。
- `resonators`：读出腔，按传输线的等效 LC 电路处理。`drawn: full` 表示整条腔都画在版图里，这时用等效电容代替仿真得到的对地电容；`drawn: claw` 表示只画了耦合端，这时两者相加。`mode` 必须写明，没有默认值。

输出：

- `hamiltonian.resonators`：每个腔的 `C_r`、`L_r`、`Z0`、不带负载的频率 `f_bare`、带负载的频率 `f_r`、线宽 κ/2π，以及仿真对地电容与传输线等效电容之比 `C_gnd_fem_over_tl`。
- `hamiltonian.readout`：每一对比特与读出腔的 β、g、色散位移 χ、Purcell 效应限制的 `T1_purcell`。
- 每个比特多出 `f01_exact_GHz` 和 `anharmonicity_exact_MHz`（由数值对角化得到的精确值；原有的近似值字段不变），以及 `T1_port_us`。

其他：

- 版图里按频率确定长度的连线会自动登记为读出腔，频率取画出长度对应的不带负载的频率。
- λ/2 腔两端各接一个比特时，集总模型给不出正确的比特间耦合，`build(solve=True)` 在网格化之前报错。只能识别两端直接连到比特模板的连线（physics §8.1）。
- `targets` 可以对 `resonators` 和 `readout` 里的量提 target。
- `transmon_from_spectrum(f01, α)` 由频率和非谐性反推 `(E_C, E_J)`。

测试：`test_physics.py::test_transmon_exact_levels_limits`、`::test_transmon_from_spectrum_inverts_exact_levels`、`::test_readout_chain_closed_form`、`::test_readout_chain_declarations_are_strict`、`::test_floating_island_loads_the_resonator`、`::test_half_wave_bus_coupling_is_outside_the_lumped_model`、`test_flipchip.py::test_port_decay_of_a_floating_qubit_eliminates_the_common_mode`、`test_frontend.py::test_load_meta_readout_targets_and_tune_strict`、`test_pipeline.py::test_readout_resonator_generated_from_layout_and_checked`、`::test_feedline_port_gives_kappa_and_port_t1`、`::test_half_wave_resonator_between_two_qubits_is_rejected`

### 4.4 用 template 生成版图

**版图编排**

`compile_layout(meta)` 读入 layout 文件，返回 `Layout` 对象。它可以代替 `.geo` 文件传给 `build_gds` 和 `build_mesh`，并带有自动生成的比特列表 `.qubits`、附加记录 `.subsystems`、port `.ports` 和用到的输入文件 `.inputs`。写法见 grammar §4，设计上的考虑见 [`design/component-library.md`](design/component-library.md)。

- meta 文件里用 `layout:` 指定 layout 文件，同时必须有 `layers:` 表。
- template 由一份局部坐标下的 `.geo` 和一份说明接口的 yaml 组成。layout 文件按顺序列出各个步骤：放置 template、用 template 连接两个 port、插入手写的 `.geo`。所有步骤画在同一个 gmsh 模型里。
- 手写 `.geo` 的步骤只能添加几何，不能改动前面步骤已经画好的。
- 连接两个 port 的 template 要求两个 port 正对（自动布线 template 除外）。连线宽度取自 port。给了目标长度或目标频率时，长度用 `guided_wavelength` 算出并严格满足。
- 手写步骤可以用 `connect: {net: [端口]}` 把 template 留出的面归到某个导体上，效果与用连接 template 相同。
- `.inputs` 包括 `.geo` 里用 `Include` 引入的宏文件，包括多层嵌套引入的。

下列情况报错：

- 用到了没有赋值的量（内部先把变量填成 NaN，包括 `port(i)` 这种简写）；
- 两块不同的导体在同一高度接触（短路）；
- 有面没有归到任何导体；template 留给别的导体的面没有被连接；port 后面没有面；
- 面的全名重复；面的 role 与所在层的类型不符；
- template yaml 里出现不认识的键或 `kind` 取值；`if:` 引用了没声明的参数；`body:` 写的不是导体名；
- 连接型 template 的步骤里写了 `at:`、`rot:` 或 `mirror: y`；步骤里出现该类型步骤不支持的键；
- 连线或手写的金属没有碰到它要连接的每一个 port；
- 被合并进来的 `.geo` 文件里定义了 Macro；手写的蚀刻区写了 `layers:`。

测试：`test_layout.py`

**自动布线**

`route.plan_cpw(start, end, R, length, region, n_legs, width, lead, axis)` 在两个 port 之间规划一条共面波导的走线，返回由直线段 `("line", …)` 和圆弧段 `("arc", …)` 组成的列表。`route.auto_radius(…)` 返回能走通的最大弯曲半径。这两个函数只做几何计算，不加载 gmsh。算法见 [`design/auto-route.md`](design/auto-route.md)。

- 走线在两端先沿 port 的法线方向直走一段 `lead`，再转弯。
- 默认只走水平和竖直方向；`axis` 可以把这个坐标架转一个角度，`axis: free` 则允许任意方向。常见的几种走法都走不通时，改为在允许区域内搜索转弯最少的路径。
- 给了目标长度 `length` 时，在直线段上加 meander 来补足长度。每个弯能伸出多远，按它所在位置的实际空间单独计算，所以各个弯的长度可以不同。弯的个数取能满足长度的最小值。一段直线放不下时，分摊到多段直线上。
- `R: auto` 表示自动取能走通的最大弯曲半径。`region` 是允许走线的区域，可以是一个矩形，也可以是几个矩形拼成的区域。
- 输出保证：每段圆弧不超过 90°；相邻两段方向连续；总长度等于目标长度；走线不出允许区域；走线自己与自己的间距不小于 2R（对沿线距离不小于 πR 的两段而言）。
- 两个 port 正对、共线、且没有给 `region` 时，结果与 template `cpw_meander` 逐段相同。
- 走不通、出了区域或输入不合法时报错。报错信息逐条说明每种走法失败的原因；如果换一个较小的半径能走通，会给出这个半径。
- 对应的 template 是 `lib/cpw_route`（template yaml 里写 `planner: cpw`）。用它连接的两个 port 不必正对。步骤里的 `region:` 和 `axis:` 只有这类 template 能用，对它写 `mirror:` 会报错。规划结果的线段数 `route_primitives` 和半径 `R_um` 记在 `subsystems` 里。

测试：`test_route.py`

**Chen 2025 template**

用 template 搭出 Chen 等人 2025 年论文（Nat. Phys. 21, 1489）里的圆盘形比特阵列。尺寸是从论文照片上量出来的，见 [`design/paper-chen2025-geometry.md`](design/paper-chen2025-geometry.md)。

- template `disc_transmon`：两个半圆盘、跨在缝上的结，东南西北四个方向各有一只可选的 coupling claw。
- template `bar_coupler`：连接型 template，由一根长条、一个五边形和一个结组成；两端比特上的 coupling claw 并入长条所在的导体；支持 `mirror:`。
- template `readout_claw`：readout claw。
- 例子 `chen_2025_3x3`：9 个比特加 12 个耦合器，共 21 步；21 个结的条目自动生成；flip-chip 另一片上的地用 `airbox.top_um` 表示；`extract.blocks` 里有 12 个「比特—耦合器—比特」块，每块 6 个导体，取法与论文补充材料一致。
- 例子 `chen_2025_3x3_hand`：把 12 个耦合器改成一步手写的 `.geo` 加 `connect:`，生成的几何与 template 方式逐点相同。
- 例子 `chen_2025_cross`：中心比特带 4 只 coupling claw 和 1 只 readout claw，四周 4 个比特各带 1 只 coupling claw，加 4 个耦合器，共 19 个导体、9 个结、1 个读出腔，整个芯片一次求解。

测试：`test_chen_2025.py`

### 4.5 核对 target 与自动调整版图

**targets**

在 meta 文件里写出期望的电路参数和允许偏差，求解后自动核对。

```yaml
targets:
  source: 出处说明
  qubits: {Q: {<字段>: 值, tol: 8%}}
  couplings: [{pair: [a, b], beta│g_MHz│zz_MHz: 值, tol: 20%}]
```

- 字段名就是结果文件 `results.yaml` 里 `hamiltonian` 段的数值字段名，值不带单位。
- `tol` 只接受百分比。也可以写成 `{字段: 百分比}` 给每个字段单独指定，这时必须正好覆盖该条目的全部字段。
- `build(solve=True)` 在整片的结果文件里多写一段 `validation`，包含 `source`、是否全部通过 `passed`，以及逐项的 `checks`：每项有 `qubit` 或 `pair`、`field`、`expected`、`tol`、`actual`、`deviation`、`pass`。其中 `deviation` = 实际值 / 期望值 − 1。
- 没达到 target 只给警告，不报错。比特名拼错会在生成网格之前报错。按 block 求解的结果不核对，只给警告。
- 测试：`test_frontend.py::test_load_meta_targets_flattened_and_strict`、`test_pipeline.py::test_targets_validation_in_results`

**tune**

`tune(meta, out)` 反复调整版图参数并重新仿真，直到指定的 target 全部满足。返回 `{converged, iterations, meta, layout, results, tune, history}`。

```yaml
tune:
  knobs: [{param, target, law, bounds}]
  max_iter: ...
  damping: ...
```

- 每个 knob（`param`）对应一条 `targets` 里的 target（`target`），两者一一对应，不能重复。
- 几何参数必须给出 `law`，即 target 随该参数变化的大致幂次。结参数（`E_J`、`L_J`）不需要也不接受 `law`。
- 每一轮做一次整片的电磁仿真。结参数不需要重新仿真，直接在已有的电容矩阵上用二分法求解。几何参数第一步按 `law` 给的幂次推算；之后用前两轮的结果估计实际幂次，但只有当估计值与 `law` 同号、且在 `law` 的 1/4 到 4 倍之间时才采用。
- knob 对应的 target 全部通过即停止。
- 一个比特同时给了精确的 f01 和 α target 时，第一轮之前先用解析关系反推所需的总电容和 E_J，记在 `tune.yaml` 的 `closed_form` 里。
- 最后输出一套普通的 layout 文件和 meta 文件（相对路径已改写，可以直接拿去 `build`），以及 `results.yaml` 和 `tune.yaml`。
- 测试：`test_pipeline.py::test_tune_closes_the_loop_and_emits_a_plain_config`、`test_frontend.py::test_load_meta_readout_targets_and_tune_strict`

### 4.6 门仿真

**门仿真**

meta 文件里写了 `gates:` 时，`build(solve=True)` 在求出电路参数之后仿真这些门，把结果写进结果文件的 `gates` 段。也可以对已有的结果单独调用 `simulate_gates(results["hamiltonian"], gates)`。模型和数值方法见 physics §15。

```yaml
gates:
  - {name, kind: x_drag, qubit, t_gate, levels: 5, max_error}
  - {name, kind: cr, control, target, t_gate, ramp, levels: 5, max_error}
```

输入检查和执行顺序：

- 每种门只允许它自己的那几个键。时长必须带时间单位。
- 门里的比特名拼错，或者没有安装门仿真所需的可选依赖（`.[gates]`），都在生成网格之前报错。
- `results.yaml` 和 `tune.yaml` 先写到磁盘，然后才开始门仿真。门仿真出错不会丢掉电磁仿真的结果。
- `tune` 的中间各轮不做门仿真，只在最终结果上做一次。

模型：

- 每个比特是 SuperGrad 的 `Transmon`（电荷基，偏置电荷 n_g = 0），比特之间是电荷耦合 `J·n_a·n_b`，其中 J = 8β√(E_C,a E_C,b)。所需的量都来自结果文件。
- 时间演化在相互作用绘景里计算，不做旋转波近似。

单比特 X 门（`x_drag`）：

- 脉冲取自 Gambetta 等 2011（arXiv:1011.1949）：截断的高斯包络，门时长 t_g = 4σ，另一个正交分量加上包络的导数（DRAG），再加一个固定的频率偏移。
- 幅度、DRAG 系数 β 和频率偏移 δ₀ 三个量用梯度优化确定。
- 输出：门误差 `error`（计算子空间上的平均门保真度，泄漏计入误差；在驱动的旋转坐标系里算，不做额外的 Z 旋转修正）、泄漏 `leakage`、同样方法优化的纯高斯脉冲的误差 `gaussian_error`、`drag_beta`、一阶理论值 `beta_first_order`。
- 可选 `drag_gamma: true`（只接受布尔值）：让频率偏移随时间变化，多一个参数 γ，并从四个初始值出发优化。结果里多 `drag_gamma` 和 `drag_start` 两项。见 physics §15.1。

两比特 CR 门（`cr`）：

- 在控制比特上加驱动，频率在目标比特的频率附近，包络是两端带余弦上升沿的平顶脉冲。驱动幅度和驱动频率一起标定。
- 门误差 `error` = 1 − F，其中 F 是与 ZX90 门的保真度，并且允许在门的前后各加任意的单比特旋转（假定单比特门是理想的），取最大值。
- 另外输出 `leakage`、`zz_static_MHz`、`drive_MHz`、`drive_first_order_MHz`、`drive_detuning_MHz`（目标比特频率减驱动频率）。
- 两个比特接近共振，或一个的 f01 接近另一个的 f12 时，计算态混合过强（与裸态的重叠低于 0.75），报错而不给出门误差。

给了 `max_error` 而门误差超过它时，只给警告，结果里记 `pass: false`。

测试：`test_gates.py`（复现论文第 III 节高斯脉冲的 0.198 / 0.0160 / 0.0030、二阶解与第 V 节、能级与 ZZ 的解析值、相互作用绘景与实验室坐标系的一致性、transmon 上的 DRAG 优化、CR 优化）、`test_gates_gamma.py`、`test_frontend.py::test_load_meta_readout_targets_and_tune_strict`、`test_pipeline.py::test_gates_stage_in_build_and_tune`、`::test_gates_missing_dependency_raises_before_fem`

**门误差闭环**

`codesign(meta, out)` 用于带两条控制线的两比特芯片。meta 文件同时写 `targets:`、`tune:` 和 `codesign:`（键见 grammar §3.7）。模型和数值方法见 physics §15.4。

- 每一轮依次做三件事：用 `tune` 把 target 落实到版图；用求得的电容矩阵标定门、计算总误差；以这个器件为起点优化器件参数，得到新的 target。预计的改善小于 `tol` 时停止。
- 优化改写的 target 只有五个：两个比特的 `f01_exact_GHz`（控制比特的频率保持不变）、`anharmonicity_exact_MHz` 和它们的 `g_MHz`。读出和控制线的 target 不动。
- 耦合 J、每条控制线对每个比特的驱动系数、经控制线和读出腔的 T1 都来自同一张电容矩阵，符号保留。结果文件的 `hamiltonian.network` 段给出带符号的逆电容块和电压系数。
- 总误差 = 单比特层（同一套脉冲的 X⊗I、I⊗X、X⊗X 取平均）+ CNOT，两项都计入泄漏和退相干，只允许门后加虚 Z。
- 误差对制造偏差取平均。取点钉在频率差与 |α₁| 之比上，并在双光子共振处加密，设计值移动时不会漏掉窄峰。
- 输出：`round_<k>/`（该轮 `tune` 的全部产物和 `gates.yaml`）、`scan.yaml`（首轮的误差图）、`valleys.yaml`（各候选谷的优化结果）、`codesign.yaml`（逐轮的 target、预计误差、版图实现后的误差）。
- 测试：`test_codesign.py`（能级对电荷基对角化、传播对独立积分器、梯度对差分、退相干系数对 Lindblad 方程、读出腔对二阶微扰、退相干积分对多能级主方程、制造偏差取点对密积分、对制造偏差平均后的梯度对差分、meta 检查）、`test_layout.py::test_xy_control_line_layout`、`test_drive.py::test_network_matches_voltage_drive`

**门仿真周边工具**

下面几个脚本在 `tools/` 下，不属于 `build` 的流程，单独运行：

- `tools/crosstalk_1q.py`：有 spectator qubit 时的单比特门（physics §15.2）。
- `tools/eigen_check.py`：用 Palace 的 eigenmode 求解核对由静电结果算出的频率（physics §8.3），包括带载片的倒装芯片。
- `tools/gambetta2011.py`：逐图复现 Gambetta 等 2011。
- `tools/codesign_check.py`、`tools/codesign_plot.py`：门误差闭环结果的前向核对与出图（physics §15.4）。

测试：`test_crosstalk_1q.py`、`test_eigen_check.py`（其中一条需要 Palace）

### 4.7 需要真实求解器的测试

这两条测试要调用 Palace，默认跳过，设置环境变量后才运行。

**two_pads 锚**

- `build(meta, out, solve=True)` 求解两焊盘例子。电容矩阵与参考值相差小于 2%，f01 相差小于 3%。
- 开关：`QDSL_RUN_PALACE=1`
- 测试：`test_live.py::test_two_pads_end_to_end`

**sung 外部锚**

- 求解 Sung 等 2021（PRX 11, 021058）的器件。三个比特的总电容与论文相差在 ±8% 以内，比特与耦合器之间的 β 相差在 ±20% 以内。
- target 写在例子 meta 文件的 `targets:` 里，测试固定了核对哪些量、容差多少。
- 容差原来是 ±5%，后来发现那是早期用一阶单元计算时两种误差恰好抵消的结果，改成了 ±8%，经过见 physics §12。
- 开关：`QDSL_RUN_PALACE_SUNG=1`
- 测试：`test_live.py::test_sung_2021_against_paper`

## 5. 验收标准

1. Python 3.13 下运行 `pytest tests/ -q` 没有失败。目前共 145 条测试，139 条通过，6 条跳过（跳过的是需要 Palace 的；没装门仿真依赖时相关测试也会跳过）。
2. 设置 `QDSL_RUN_PALACE=1` 后，two_pads 的求解测试通过。用的是 Palace 0.16。在 WSL 上必须设置 `HWLOC_COMPONENTS=-gl`。
3. 设置 `QDSL_RUN_PALACE_SUNG=1` 后，sung 的求解测试通过。这个算例有 1850 万个未知量，内存峰值约 154 GB，需要 384 GB 内存的机器。
4. 全程不使用 qiskit_metal。

第 2、3 条的作用不同：two_pads 检查的是同样的设置能否重复得到同样的结果，sung 检查的是结果与论文的实测值是否相符，两条都需要。

v4.0（2026-08-26）发布时四条全部满足：two_pads 求解用时 123 秒，电容矩阵与参考值逐位相同；sung 于 2026-08-25 通过，总电容是论文值的 0.940–0.969 倍，β 偏大 13% 和 15%。

## 6. 其他分支

- `v3` 分支是旧的实现。其中的算法（电容矩阵求逆、Schur 消元、椭圆积分）可以借用，但代码要逐个文件检查后再搬，不能把对 qiskit_metal 的依赖带进来。
- `v4-dev` 分支的 `.claude/` 目录存着 v4 开发过程的记录：会话日志、文献调研、sung 的原始数据、原型脚本。
