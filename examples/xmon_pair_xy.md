# 带控制线的两比特芯片：由门误差反推设计指标

这是本项目的全流程例子。两个 Xmon 直接耦合，各有一条控制线和一条读出腔，两条读出腔共用一条馈线。给定初始指标后，程序先调版图达到指标，再算门误差、改写指标、重新调版图，直到误差不再下降。模型、方法和讨论见[物理文档 §15.4](../docs/physics/gates.md)。

![终版版图](../docs/physics/fig/xmon_pair_xy_layout.png)

- 版图：[`xmon_pair_xy.layout.yaml`](xmon_pair_xy.layout.yaml)。控制线的开路端在十字北臂外侧，结移到西臂；控制线和馈线的外端接引线焊盘 `lib/launch`。
- 参数：[`xmon_pair_xy.meta.yaml`](xmon_pair_xy.meta.yaml)。`targets:` 是初始指标，`tune:` 有 13 个可调参数，`codesign:` 给出材料假设、制造偏差和优化范围。

## 运行

需要 Palace 和 `.[gmsh,gds,gates]`。整个循环要做约 9 次整片静电求解和上千次脉冲标定，建议在 64 核机器上跑，约 80 分钟。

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

「终版」是把循环第 1 轮的版图换到 100/6 µm 网格再调 3 次得到的，13 项指标全部达标。

| | 初始指标 | 循环第 1 轮 | 终版 |
|---|---|---|---|
| f01，Q1 / Q2（GHz） | 4.800 / 5.000 | 4.800 / 4.605 | 4.800 / 4.605 |
| 非谐性，Q1 / Q2（MHz） | −250 / −250 | −291 / −278 | −291 / −277 |
| g（MHz） | 7.9 | 4.9 | 4.9 |
| 单比特层 + CNOT 的误差 | 1.34% | 0.22% | 0.22% |
| 计入 14 MHz 制造偏差后的平均误差 | 3.13% | 0.26% | 0.26% |

误差以退相干为主，取决于假设的 Q_int = 3×10⁶ 和 Tφ = 200 µs。结果是仿真，没有流片。

## 核对与出图

```bash
# 换步长、能级数, 放进读出腔, 加串扰, 再用 1 MHz 密网格重算制造偏差的平均 (64 核约 10 分钟)
PYTHONPATH=src python tools/codesign_check.py build/xy/round_1/results.yaml build/xy/round_1/gates.yaml \
    examples/xmon_pair_xy.meta.yaml build/xy/round_1/check.yaml 60
```

`tools/codesign_plot.py` 出 §15.4 的五张图，各轮目录和终版目录都要先有 `check.yaml`。
