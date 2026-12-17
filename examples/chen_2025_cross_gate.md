# Chen 2025 十字：中心比特的 X 门

这个例子接在外部验证 `chen_2025_cross` 之后：用同一个版图，只调 Q11 的约瑟夫森能，使频率等于实测平均值 4.139 GHz，再仿真一个 20 ns 的 DRAG X 门。它只说明倒装芯片的电容矩阵可以直接接到门仿真，不改版图尺寸，也不含两比特门。从门误差反推版图的完整流程见 [`xmon_pair_xy`](xmon_pair_xy.md)。

- 版图：[`chen_2025_cross.layout.yaml`](chen_2025_cross.layout.yaml)
- 参数：[`chen_2025_cross_gate.meta.yaml`](chen_2025_cross_gate.meta.yaml)
- 几何来源、间隙标定和与实测的比较：[physics §13.2](../docs/physics/validation.md)

## 运行

需要 Palace 和 `.[gmsh,gds,gates]`。19 个导体一次求解，内存约 42 GB，要在云机上跑。结不参加静电求解，所以只需求解一次。

```python
import yaml
from quantum_dsl import load_meta, simulate_gates, tune

r = tune("examples/chen_2025_cross_gate.meta.yaml", "build/chen_gate")
doc = yaml.safe_load(r["results"].read_text())
print(doc["validation"], doc["gates"])

# 换门时长, 不用重新求解
gate = load_meta(r["meta"]).gates[0]
for ns in range(8, 33, 4):
    g = simulate_gates(doc["hamiltonian"], [dict(gate, t_gate_ns=float(ns))])[0]
    print(ns, g["gaussian_error"], g["error"], g["leakage"])
```

看输出根目录的 `results.yaml`。`iter_0/results.yaml` 是调整结能之前的结果。

## 结果

间隙 10 µm、100/4 网格：Q11 的有效电容 111.6 fF，E_J/h 由 12.4 GHz 调到 13.44 GHz，非谐性 −193.0 MHz。20 ns 的 X 门，高斯脉冲误差 6.8×10⁻⁵，DRAG 脉冲 3.8×10⁻⁸。

## 适用范围

- 门仿真只含孤立的 Q11，取五个能级。相邻比特、耦合器和读出腔只通过有效电容起作用，不参加演化。没有计入退相干。
- 载片用均匀的地平面近似，读出腔只画读出爪。
- 门的时长和脉冲是本例选的，不对应论文里的实验。
