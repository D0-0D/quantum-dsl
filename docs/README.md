# quantum_dsl 文档

安装和运行的命令在仓库根目录的 [`README.md`](../README.md)。本目录的文档分三类：跟随代码更新的参考文档，做设计决定时写下的设计说明，以及各阶段对外汇报的材料。

## 参考文档

| 文档 | 内容 | 什么时候看 |
|---|---|---|
| [`architecture.md`](architecture.md) | 数据怎样流过各模块、模块的功能与依赖、对外的函数、`build()` 写出的文件、设计约定 | 修改代码之前 |
| [`grammar.md`](grammar.md) | 三种输入文件的写法：几何文件 `.geo`、meta 文件 `*.meta.yaml`、layout 文件 `*.layout.yaml` 及其 template | 写输入文件的时候 |
| [`physics.md`](physics.md) | 计算方法与依据的总目录和参考文献，正文在下面四篇 | 查某一节在哪 |
| [`physics/electrostatics.md`](physics/electrostatics.md) | 静电仿真：仿真区域、金属的表示、单位、网格收敛、golden value | 修改网格生成或 Palace 配置之前 |
| [`physics/circuit.md`](physics/circuit.md) | 由电容矩阵计算比特、耦合和读出腔的参数，共面波导公式，按 block 求解的适用范围 | 修改电路公式之前 |
| [`physics/validation.md`](physics/validation.md) | 与两篇论文实测结果的比较，Palace 需要的内存和时间 | 对真实器件给出预测、安排大规模求解之前 |
| [`physics/gates.md`](physics/gates.md) | 门仿真的模型、脉冲的优化、对已发表结果的复现 | 使用或修改门仿真之前 |
| [`SPEC.md`](SPEC.md) | 软件必须做到的事，每条对应哪些测试 | 增加功能、修改测试的时候 |
| [`../examples/README.md`](../examples/README.md) | 例子列表、运行方法、预期输出 | 第一次运行的时候 |

## 设计说明

| 文档 | 内容 |
|---|---|
| [`design/component-library.md`](design/component-library.md) | template 和 layout 文件为什么这样设计 |
| [`design/auto-route.md`](design/auto-route.md) | 共面波导自动布线 的算法 |
| [`design/paper-chen2025-geometry.md`](design/paper-chen2025-geometry.md) | Chen 等 2025 的器件尺寸是怎样从论文照片上量出来的 |
| [`related-work.md`](related-work.md) | 同类工具的情况，本项目与它们的区别 |

## 汇报材料

[`report/`](report/README.md) 下按时间分成三套：结题报告（2026 年 11 月）、`Sep18/`（2026 年 9 月）、`Aug27/`（2026 年 8 月）。每一套记录的是当时的状态，里面的数字不随后来的改动更新。

## 论文原文

`papers/` 目录用来放论文的 PDF。PDF 不进入版本库，换机器后需要重新下载。
