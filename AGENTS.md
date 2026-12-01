# AGENTS.md

给在本仓库里工作的 AI 助手的说明。

## 开始工作之前

1. 先读 `.agents/status.md`（项目现状）和 `.agents/plan.md`（待办事项）。不要凭印象猜测项目进展到了哪一步。
2. 修改代码之前读 [`docs/architecture.md`](docs/architecture.md)。
3. 修改网格生成、Palace 配置、物理公式或测试容差之前，读 [`docs/physics.md`](docs/physics.md) 里相关的那一篇。它是总目录，正文在 `docs/physics/` 下，分四篇。
4. 如果本地有 `.agents/personal/README.md`（个人备忘，不进仓库），在涉及项目背景、汇报或对外的说法之前先读它。

全部文档的目录在 [`docs/README.md`](docs/README.md)，例子的说明在 [`examples/README.md`](examples/README.md)。

## 项目是什么

`quantum_dsl` 是描述超导量子芯片版图的工具，源码在 `src/quantum_dsl/`，约 5500 行，只有 Python 接口，没有命令行。

输入是一份几何文件和一份 meta 文件 `*.meta.yaml`。几何文件可以是 Gmsh 的 `.geo`（长度单位微米），也可以是用 template 拼成的 layout 文件 `*.layout.yaml`。软件依次做以下几步：

1. 生成 GDS 版图。
2. 生成三维网格，调用 Palace 做静电仿真，得到导体之间的电容矩阵。
3. 由电容矩阵计算比特、耦合和读出腔的参数。
4. 可选：按 target 自动调整版图参数（`tune:`）。
5. 可选：仿真单比特门和两比特门的误差（`gates:`，需要可选依赖 `.[gates]`）。

软件必须做到的事逐条写在 [`docs/SPEC.md`](docs/SPEC.md) 里，每一条都有对应的测试。

## 常用命令

conda 环境是 `qdsl313`，里面有 Python 3.13、gmsh、gdstk、shapely、pytest 和 supergrad。环境变量 `PALACE_BIN` 和 `HWLOC_COMPONENTS=-gl` 已经设好。

```bash
# 全部测试: 98 条通过, 5 条跳过, 约 5 分钟
~/miniconda3/envs/qdsl313/bin/python -m pytest tests/ -q

# 需要 Palace 的两焊盘求解测试, 约 3 分钟
QDSL_RUN_PALACE=1 ~/miniconda3/envs/qdsl313/bin/python -m pytest tests/test_live.py -k two_pads -q

# Sung 2021 器件的求解测试: 内存峰值 154 GB, 要在 384 GB 内存的远程机器上跑
# 需设置 QDSL_RUN_PALACE_SUNG=1 和 PALACE_BIN=tools/palace_remote.sh
```

## 不能违反的约定

- ⚠ 在 WSL 上运行任何 MPI 程序（包括 Palace）都必须设置 `HWLOC_COMPONENTS=-gl`，否则程序会卡在 MPI 初始化。`build()` 会自动设置；手动运行 Palace 或新建环境时要自己设置。
- 不使用 qiskit_metal，不支持 `.metal.yaml` 输入，不恢复旧版本的 template 引擎。
- `import quantum_dsl` 不能加载 gmsh、gdstk、shapely 等库，它们只在用到的函数内部 import。有测试检查这一点。
- 内部长度单位是微米，GDS 里的坐标也是微米。微米到米的换算只在 Palace 配置的 `Model.L0 = 1e-6` 这一处做。
- 约瑟夫森结按 lumped element 处理：画进 GDS，不参加静电仿真。
- Palace 必须用二阶单元（`Solver.Order = 2`），不要改成一阶。
- 测试里的参考值只能来自物理和解析公式，不能来自别的软件的输出。修改参考值之前先读 physics §7 和 §12。
- gmsh 的会话在整个进程里共用，不要关闭它。每个用到 gmsh 的函数都要自己设好所依赖的 gmsh 选项。
- 出错就报错。meta 文件里有不认识的键、有导体没被引用、名字拼错、结果里有 NaN，都要抛出异常，不要改成悄悄使用默认值。

## 分支

- `main`：当前的版本。
- `v3`：旧的实现，只供参考。其中的算法可以借用，但代码要逐个文件检查后再搬。
- `v4-dev`：当前版本开发过程的存档，包括会话记录、文献调研、Sung 器件的原始数据、原型脚本。需要查某个结论的来历时去那里找，不要把里面的东西搬回 `main`。

## 工作记录

下面三处要随着工作保持更新：

- `.agents/status.md`：项目现状。有新的功能或新的结论时更新。
- `.agents/plan.md`：待办事项。做完的删掉，新发现的加上。
- `.agents/session/<年月日时分>.md`：每次工作写一篇，记下做了什么、依据是什么、还有什么没做。

`docs/` 下的文档只写现在的方法和结果，不写开发经过，也不引用 `.agents/` 下的文件。
