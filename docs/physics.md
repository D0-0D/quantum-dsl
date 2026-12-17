# 计算方法与依据

这组文档说明 quantum_dsl 的每一步是怎么算的、为什么这样算、结果可信到什么程度。修改网格生成、Palace 配置、电路公式或测试容差之前，请先读相关的一篇。

正文分成四篇，放在 [`physics/`](physics/) 目录下。章节从 1 到 16 连续编号，代码注释和其他文档里写的「physics §8.1」指的就是这里的第 8.1 节。[L1]、[G3] 这类文献标号在四篇里通用，条目在本页 §16。

| 节 | 内容 | 文件 |
|---|---|---|
| 1–7 | 为什么只做静电仿真、仿真区域怎么建、金属怎么表示、单位、网格与收敛、golden value | [`physics/electrostatics.md`](physics/electrostatics.md) |
| 8–11 | 由电容矩阵计算比特和读出腔的参数、静态 ZZ、与 eigenmode 求解的比较、共面波导公式、各项检查、按 block 求解的适用范围 | [`physics/circuit.md`](physics/circuit.md) |
| 12–14 | 与 Sung 等 2021、Chen 等 2025 两篇论文的比较，Palace 的内存与时间 | [`physics/validation.md`](physics/validation.md) |
| 15 | 门仿真的模型与方法、对 Gambetta 等 2011 的复现（含图 5 的核对）、有 spectator qubit 时的单比特门、固定波形的数值核对、带控制线的两比特芯片上门误差与器件参数的联合优化 | [`physics/gates.md`](physics/gates.md) |
| 16 | 参考文献 | 本页 |

## 16. 参考文献与出处

### 电路量子化

- [L1] Minev, Z. K. et al., "Circuit quantum electrodynamics (cQED) with modular quasi-lumped models", arXiv:2103.10344（qiskit-metal LOM 2.0；Eq. 5 全局矩阵求和、Eq. 7b Schur 补、Eq. 8/11a 由电容矩阵的逆求充电能的做法）。
- [L2] Krantz, P. et al., "A quantum engineer's guide to superconducting qubits", Appl. Phys. Rev. 6, 021318 (2019)（Eq. 22 SQUID 幅值；Eq. 105 耦合 g 频率因子）。
- [L3] Blais, A. et al., "Circuit quantum electrodynamics", Rev. Mod. Phys. 93, 025005 (2021)（Eq. 23–25 零点涨落；Eq. 133/134 g 用 f_p）。
- [L4] Yanay, Y. et al., "Two-dimensional hard-core Bose–Hubbard model with superconducting qubits", npj Quantum Inf. 6, 58 (2020)（Eq. 50–57 floating transmon 的完整求逆约化）。
- [L5] Koch, J. et al., "Charge-insensitive qubit design derived from the Cooper pair box", Phys. Rev. A 76, 042319 (2007)（Eq. 2.17/2.18 SQUID；(3.9)/(3.10) 是 RWA 版 χ，本软件用的不是这一版）。
- [L6] Zhu, G. et al., "Circuit QED with fluxonium qubits: theory of the dispersive regime", arXiv:1210.1605（Eq. (11)–(14)，不做 RWA 的 χ 求和式）。
- [L7] Sete, E. A., Martinis, J. M. & Korotkov, A. N., "Quantum theory of a bandpass Purcell filter for qubit readout", Phys. Rev. A 92, 012325 (2015)（Eq. 2，近共振的 Purcell 衰减率 κ(g/Δ)²）。

### CPW

- [C1] Göppl, M. et al., "Coplanar waveguide resonators for circuit quantum electrodynamics", J. Appl. Phys. 104, 113904 (2008)（Eq. 2–5）。
- [C2] Simons, R. N., *Coplanar Waveguide Circuits, Components, and Systems* (Wiley, 2001)（Eq. 2.37/2.38 有限衬底 sinh 分支）。
- [C3] Mohebbi, H. R. & Majedi, A. H., "Analysis of series-connected discrete Josephson transmission line", Supercond. Sci. Technol. 22, 125028 (2009)（薄膜 L_k 拟合式）。
- [C4] Clem, J. R., "Inductances and attenuation constant for a thin-film superconducting coplanar waveguide resonator", J. Appl. Phys. 113, 013910 (2013) / arXiv:1210.5929（Eq. 35 总 L′ 重算相速；Pearl 长度 Λ = 2λ²/t）。
- Wen, C. P., "Coplanar waveguide: a surface strip transmission line…", IEEE Trans. MTT 17, 1087 (1969)（共形映射方法的原始文献）。

### 外部验证器件

- [S1] Sung, Y. et al., "Realization of High-Fidelity CZ and ZZ-Free iSWAP Gates with a Tunable Coupler", Phys. Rev. X 11, 021058 (2021) / arXiv:2011.01261（补充材料：E_J、E_C、电容表、g）。
- Goto, H., "Double-transmon coupler: Fast two-qubit gate with no residual coupling for highly detuned superconducting qubits", Phys. Rev. Applied 18, 034038 (2022)（比特之间直接电容只占 0.4% 的例子）。

### 门仿真

- [G1] Gambetta, J. M., Motzoi, F., Merkel, S. T. & Wilhelm, F. K., "Analytic control methods for high-fidelity unitary operations in a weakly nonlinear oscillator", Phys. Rev. A 83, 012308 (2011) / arXiv:1011.1949（Eq. 2.8 旋转系、3.2 截断高斯、3.4 六轴态保真度、4.36 / 4.41 / 4.42 一阶解、4.46 数值优化族；§III 高斯误差 0.198 / 0.0160 / 0.0030；App. A λ_j）。图 5 所用的参数与正文不同，见 §15.1。
- [G2] Motzoi, F., Gambetta, J. M., Rebentrost, P. & Wilhelm, F. K., "Simple pulses for elimination of leakage in weakly nonlinear qubits", Phys. Rev. Lett. 103, 110501 (2009)（原始 DRAG）。
- [G3] Wang, Z., Wu, F., Zhao, H.-H., Wan, X. & Ni, X., "SuperGrad: a differentiable simulator for superconducting processors", Quantum 9, 1722 (2025)；代码 github.com/iqubit-org/supergrad（PyPI 0.2.6）。
- [G4] Magesan, E. & Gambetta, J. M., "Effective Hamiltonian models of the cross-resonance gate", Phys. Rev. A 101, 052308 (2020)（一阶 ZX / IX）。
- [G5] Rigetti, C. & Devoret, M., Phys. Rev. B 81, 134507 (2010)；Chow, J. M. et al., Phys. Rev. Lett. 107, 080502 (2011)（CR 门）。
- [G6] Pedersen, L. H., Møller, N. M. & Mølmer, K., "Fidelity of quantum operations", Phys. Lett. A 367, 47 (2007)（含泄漏的平均门保真度）。
- [G7] Ni, X., Zhao, H.-H., Wang, L., Wu, F. & Chen, J., "Integrating quantum processor device and control optimization in a gradient-based framework", npj Quantum Inf. 8, 106 (2022) / arXiv:2112.12509（器件参数与控制脉冲的联合梯度优化）。
- [G8] Kandala, A. et al., "Demonstration of a high-fidelity CNOT gate for fixed-frequency transmons with engineered ZZ suppression", Phys. Rev. Lett. 127, 130501 (2021) / arXiv:2011.07050（直接 CNOT；器件 B 的 ZZ）。
- [G9] Abad, T., Fernández-Pendás, J., Frisk Kockum, A. & Johansson, G., "Universal fidelity reduction of quantum operations from weak dissipation", Phys. Rev. Lett. 129, 150504 (2022) / arXiv:2110.15883（式 12，退相干的一阶贡献）。
- [G10] Hertzberg, J. B. et al., "Laser-annealing Josephson junctions for yielding scaled-up superconducting quantum processors", npj Quantum Inf. 7, 129 (2021) / arXiv:2009.00781（频率偏差 14 MHz；表 I 的频率碰撞条件）。
- [G11] Motzoi, F. & Wilhelm, F. K., "Improving frequency selection of driven pulses using derivative-based transition suppression", Phys. Rev. A 88, 062318 (2013)（有多个频谱零点的高阶 DRAG）。

### Palace 的源码与文档（awslabs/palace）

- [P1] `scripts/schema/config-schema.json`：`CrackInternalBoundaryElements`（默认 true）。
- [P2] `palace/utils/configfile.cpp`：`Ground` 与 `PEC` 进同一数据结构；`BoundaryData::attributes` 不收集 `terminal`（cracking 从该集合出发）。
- [P3] `palace/models/laplaceoperator.cpp`：Electrostatic 把 Ground/PEC 与 Terminal 都加入 essential Dirichlet，对当前 terminal 投影 V = 1。
- `docs/src/guide/boundaries.md`：只禁止 wave port 在内部面。
- `examples/cpw/`、`examples/transmon/`：金属为零厚度 PEC 面，材料域只有 vacuum / substrate。
- issue #887：0.16.1 版同时打开 `SaveAdaptMesh` 和 `SaveAdaptIterations` 时结果会被覆盖。

### 同类工具

- KQCircuits (IQM)：Elmer/Palace 导出默认 `metal_height = 0`，默认 p = 3，cell bbox 每侧 +300 µm。
- SQDMetal (2026)：Palace / COMSOL / Q3D 零厚度 PEC 基准，互差 <0.3%；对实验 RMSE 频率 ~6% / g ~24.5%；接地盒 = 芯片高 ×2、XY +20%。
