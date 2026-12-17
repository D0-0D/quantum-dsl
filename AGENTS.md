# AGENTS.md

给在本仓库里工作的 AI 助手的说明。

## 开始工作之前

1. 先读 `.agents/status.md`（项目现状）和 `.agents/plan.md`（待办事项）。
2. 修改代码之前读 [`docs/architecture.md`](docs/architecture.md)。
3. 修改网格生成、Palace 配置、物理公式或测试容差之前，读 [`docs/physics.md`](docs/physics.md) 里相关的那一篇。它是总目录，正文在 `docs/physics/` 下，分四篇。
4. 如果本地有 `.agents/personal/README.md`（个人备忘，不进仓库），在涉及项目背景、汇报或对外的说法之前先读它。

全部文档的目录在 [`docs/README.md`](docs/README.md)，例子的说明在 [`examples/README.md`](examples/README.md)。

## 项目是什么

`quantum_dsl` 是描述超导量子芯片版图的工具，源码在 `src/quantum_dsl/`，约 6600 行，只有 Python 接口，没有命令行。

输入是一份几何文件和一份 meta 文件 `*.meta.yaml`。几何文件可以是 Gmsh 的 `.geo`（长度单位微米），也可以是用 template 拼成的 layout 文件 `*.layout.yaml`。软件依次做以下几步：

1. 生成 GDS 版图。
2. 生成三维网格，调用 Palace 做静电仿真，得到导体之间的电容矩阵。
3. 由电容矩阵计算比特、耦合和读出腔的参数。
4. 可选：按 target 自动调整版图参数（`tune:`）。
5. 可选：仿真单比特门和两比特门的误差（`gates:`，需要可选依赖 `.[gates]`）。
6. 可选：两比特芯片上，按门误差自动改写设计指标并重调版图（`codesign:`，依赖同上）。

功能规格与对应测试见 [`docs/SPEC.md`](docs/SPEC.md)。

## 常用命令

conda 环境是 `qdsl313`，里面有 Python 3.13、gmsh、gdstk、shapely、pytest 和 supergrad。环境变量 `PALACE_BIN` 和 `HWLOC_COMPONENTS=-gl` 已经设好。

```bash
# 全部测试: 139 条通过, 6 条跳过, 约 10 分钟
~/miniconda3/envs/qdsl313/bin/python -m pytest tests/ -q

# 需要 Palace 的两焊盘求解测试, 约 3 分钟
QDSL_RUN_PALACE=1 ~/miniconda3/envs/qdsl313/bin/python -m pytest tests/test_live.py -k two_pads -q

# Sung 2021 器件的求解测试: 内存峰值 154 GB, 要在 384 GB 内存的远程机器上跑
# 需设置 QDSL_RUN_PALACE_SUNG=1 和 PALACE_BIN=tools/palace_remote.sh
```

## 技术约定

- ⚠ 在 WSL 上运行任何 MPI 程序（包括 Palace）需要设置 `HWLOC_COMPONENTS=-gl`，否则会卡在 MPI 初始化。`build()` 会自动设置；手动运行 Palace 或新建环境时注意加上。
- 不使用 qiskit_metal，不支持 `.metal.yaml` 输入。
- `import quantum_dsl` 保持轻量，gmsh、gdstk、shapely 等库在用到的函数内部按需 import。
- 内部长度单位和 GDS 坐标统一为微米，微米到米的换算在 Palace 配置的 `Model.L0 = 1e-6` 完成。
- 约瑟夫森结按 lumped element 处理：画进 GDS，不参加静电仿真。
- Palace 使用二阶单元（`Solver.Order = 2`）。
- 测试参考值基于物理和解析公式（见 physics §7 和 §12）。
- gmsh 会话在进程内复用，不主动 finalize；用到 gmsh 的函数自行设好所依赖的选项。

## 分支

- `main`：当前的版本。
- `v3`：旧的实现，只供参考。其中的算法可以借用，但代码要逐个文件检查后再搬。
- `v4-dev`：当前版本开发过程的存档，包括会话记录、文献调研、Sung 器件的原始数据、原型脚本。需要查某个结论的来历时去那里找，不要把里面的东西搬回 `main`。

## 工作记录

下面三处要随着工作保持更新：

- `.agents/status.md`：项目现状。有新的功能或新的结论时更新。
- `.agents/plan.md`：待办事项。做完的删掉，新发现的加上。
- `.agents/session/<年月日时分>.md`：每次工作写一篇，只留在本地，不进仓库，记下做了什么、依据是什么、还有什么没做。

`docs/` 下的文档只写现在的方法和结果，不写开发经过，也不引用 `.agents/` 下的文件。
