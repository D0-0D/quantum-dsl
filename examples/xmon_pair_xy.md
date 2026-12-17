# 带控制线的两比特芯片：由门误差反推设计指标

这是本项目的全流程例子。芯片 5 × 5 mm，两个 Xmon 直接耦合，各有一条控制线和一条读出腔，两条读出腔共用一条馈线，引线焊盘都在芯片边上。给定初始指标后，程序先调版图达到指标，再算门误差、改写指标、重新调版图，直到误差不再下降。模型、方法和讨论见[物理文档 §15.4](../docs/physics/gates.md)。

![优化后的版图](../docs/physics/fig/xmon_pair_xy_layout.png)

- 版图：[`xmon_pair_xy.layout.yaml`](xmon_pair_xy.layout.yaml)。控制线从上下两边直着进来，开路端停在比特臂端外侧，结移到西臂。读出腔是 λ/2 蛇形，两端开路，用耦合焊盘接到右侧的馈线。排法参照 USC Levenson-Falk 组公开的[三比特芯片版图](https://github.com/LFL-Lab/design_schema_MUNNIN)；那块芯片用 λ/4 腔，部分比特可调频，这里比特频率固定，没有磁通线。
- 走线：读出腔的 `region` 分成四格，腿数固定，可调参数在允许范围内怎么组合，走法都不变。走法一旦切换，电容会跳，版图就调不收敛。
- 参数：[`xmon_pair_xy.meta.yaml`](xmon_pair_xy.meta.yaml)。`targets:` 是初始指标，`tune:` 有 13 个可调参数，`mesh.refine` 在比特和耦合焊盘处局部加密网格，`codesign:` 给出材料假设、制造偏差和优化范围。

## 运行

需要 Palace 和 `.[gmsh,gds,gates]`。整个循环做 8 次整片静电求解和上千次脉冲标定，64 核约 100 分钟。每次求解约 6 分钟，内存约 34 GB。

```python
from quantum_dsl import codesign

if __name__ == "__main__":                 # 标定用多进程, 这一行不能省
    r = codesign("examples/xmon_pair_xy.meta.yaml", "build/xy", workers=60)
    for k in r["rounds"]:
        print(k["round"], k["nominal"], k["realized"], k["targets"])
```

中断后加 `resume=True` 续跑，已经调好的版图不再重新求解。只想调版图而不算门，用 `tune("examples/xmon_pair_xy.meta.yaml", out)`。

## 输出

| 文件 | 内容 |
|---|---|
| `round_<k>/` | 第 k 轮的版图、GDS、电容矩阵，以及 `gates.yaml`：标定后的脉冲和误差分解 |
| `scan.yaml` | 首轮在（频率差，J）平面上的误差图 |
| `valleys.yaml` | 三个候选谷各自优化到的器件 |
| `codesign.yaml` | 逐轮的指标、预计误差和版图实现后的误差 |

## 结果

循环两轮收敛，每轮求解 4 次，两轮的版图都达到全部 13 项指标。「优化结果」就是第 1 轮的版图（`round_1/`）。

| | 初始指标 | 优化结果 |
|---|---|---|
| f01，Q1 / Q2（GHz） | 4.800 / 5.000 | 4.800 / 4.603 |
| 非谐性，Q1 / Q2（MHz） | −250 / −250 | −291 / −279 |
| g（MHz） | 8.0 | 4.7 |
| 两个比特的中心距（µm） | 515 | 570 |
| 单比特层 + CNOT 的误差 | 1.22% | 0.21% |
| 计入 14 MHz 制造偏差后的平均误差 | 2.63% | 0.25% |

误差以退相干为主，取决于假设的 Q_int = 3×10⁶ 和 Tφ = 200 µs。结果是仿真，没有流片。

## 核对与出图

```bash
# 换步长、能级数, 放进读出腔, 加串扰, 再用 1 MHz 密网格重算制造偏差的平均 (每点反复用邻近点的脉冲重标, 64 核约 20–40 分钟)
PYTHONPATH=src python tools/codesign_check.py build/xy/round_1/results.yaml build/xy/round_1/gates.yaml \
    examples/xmon_pair_xy.meta.yaml build/xy/round_1/check.yaml 60
```

`tools/codesign_plot.py <输出目录> <出图目录>` 出 §15.4 的五张图，各轮目录都要先有 `check.yaml`。
