# 倒装芯片中心比特的 X 门

本例沿用 [Chen 十字版图](chen_2025_cross.layout.yaml) 和 [圆盘比特模板](lib/disc_transmon.yaml)。[参数文件](chen_2025_cross_gate.meta.yaml) 指定中心比特 Q11 的目标频率、可调结能和 20 ns 的 DRAG X 门。几何尺寸、间距标定与实测输入见[器件对比](../docs/physics/validation.md)第 13.2 节。

## 在 10 µm 等效间距下运行

在仓库根目录使用安装了 `.[gmsh,gds,gates]` 的环境和 Palace。整片 19 个导体用二阶单元求解，应在能容纳网格和求解器的大内存云机上运行。

```python
import yaml
from quantum_dsl import tune

r = tune("examples/chen_2025_cross_gate.meta.yaml", "build/chen_gate")
if not r["converged"]:
    raise RuntimeError("Q11 的目标频率没有达到容差")
doc = yaml.safe_load(r["results"].read_text())
q = next(q for q in doc["hamiltonian"]["qubits"] if q["name"] == "Q11")
print(q["islands"], q["C_sigma_fF"], q["E_J_GHz"], q["f01_exact_GHz"])
print(doc["validation"])
print(doc["gates"])
```

初次求解在 `build/chen_gate/iter_0/` 中生成 GDS、网格和 Palace 的原始电容矩阵。两个半盘 Q11_a、Q11_b 是独立的静电端子。程序用整片电容矩阵计算两者之间的有效电容，调整 Q11 的约瑟夫森能，将频率调至实测样本均值 4.139 GHz。结不参与静电求解，因此只需一次整片求解。注意查看输出根目录的最终 `results.yaml`，迭代子目录保存的是调整结能前的结果。

在 100/4 µm 网格的已有静电矩阵上，Q11 的有效电容为 111.6 fF，结能除以 h 由 12.4 GHz 调至约 13.442 GHz，非谐性为 −193.0 MHz。这里调整的是结能，未改变焊盘几何尺寸。电磁模型用均匀地平面近似载片，读出腔只画出读出爪。

## 扫描脉冲时长

用上面的最终哈密顿量比较高斯与 DRAG 脉冲，改变门时长无须重复静电求解。

```python
from quantum_dsl import load_meta, simulate_gates

gate = load_meta(r["meta"]).gates[0]
for ns in range(8, 33, 4):
    spec = dict(gate, t_gate_ns=float(ns))
    result = simulate_gates(doc["hamiltonian"], [spec])[0]
    print(ns, result["gaussian_error"], result["error"], result["leakage"])
```

这两种脉冲都在孤立 Q11 的五能级模型上标定。整个十字结构的导体影响有效电容，但相邻比特、可调耦合器和读出腔不参加门演化。未建模退相干。脉冲为本例选定，不对应原论文中的实验门。

## 比较不同间距

将参数文件复制到同一目录，分别把 `airbox.top_um` 改为 8 和 12，并在不同输出目录运行上述 `tune`。每个间距需要各自的电容矩阵，每次都把频率调至同一值。三档计算的非谐性分别约为 −174.6、−193.0、−207.7 MHz。10 µm 最接近实测均值 −192.4 MHz，因而选它做上面的门仿真。
