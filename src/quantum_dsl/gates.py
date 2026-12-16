# -*- coding: utf-8 -*-
"""门级时间演化 (契约「门仿真」): results 的 hamiltonian 段 → SuperGrad → 标定后的单比特 DRAG X 门 / 两比特 CR 门。

管线的最后一段: 逆电容 LOM 给出每个 transmon 的 (E_C, E_J) 与成对 β; 这里原样交给 SuperGrad
(``Transmon`` 电荷基 n_g = 0 + ``capacitive_coupling`` J·n_a·n_b), 在缀饰本征基里含时演化、标定脉冲、报门误差。
口径与实测账 = docs/physics.md §15:

* 耦合: H = ½QᵀC'⁻¹Q, Q = 2e·n ⇒ J_ab = 4e²[C'⁻¹]_ab/h = **8β·√(E_C,a·E_C,b)** (只用 results 里已有的量)。
  β 是绝对值: 两比特对里 J 变号 = 对一个比特做宇称变换 (缀饰基里对角 ±1, 局域), 不改任何保真度。
* 演化: 对缀饰空转哈密顿量 H₀ = diag(Λ) 的**精确**相互作用绘景, 不做 RWA:
  ``i dU_I/dt = E(t)·e^{iΛt} N e^{−iΛt} U_I`` (N = 被驱动比特的 n, 缀饰基), SuperGrad ``ode_expm`` 中点指数积分。
  实验室系同一问题 (SuperGrad ``Evolve``) 的换位子误差里有 ~30 rad/ns 的 H₀, 要 ~20× 步数; 测试交叉验证过两者。
* **X 门** (Gambetta, Motzoi, Merkel & Wilhelm, PRA 83, 012308 (2011) = arXiv:1011.1949):
  Eq. 3.2 截断高斯 (t_g = 4σ, 单位面积) → ``E(t) = A·[Ω_G cos ω_d t − (β/Δ)·Ω̇_G sin ω_d t]``, Δ = 2π·α (rad/ns),
  A = π/n₀₁ × ``amp``。标定 (amp, β, δ₀ = ω₀₁ − ω_d) = 论文 §IV C 的「x 高斯 + y 导数 + 常失谐」族 (Eq. 4.46, γ = 0),
  SuperGrad 的 jax 梯度 + L-BFGS 最小化 log₁₀(1 − F), 初值 = 一阶最优闭式 β = λ₁/2 (Eq. 4.41, λ₁ = n₁₂/n₀₁);
  再以残差形式的最小二乘收尾 (长门上 L-BFGS 会半路停住)。
  opt-in ``drag_gamma: true``: 再放开时变失谐 γ (δ = δ₀ + γΩ_G²/Δ, App. B 相位斜坡) + 论文一阶解多起点 (``_drag_starts``)。
  同法标定 β ≡ 0 给高斯基线 (DRAG 的收益 = 两者之比)。F = 计算子空间平均门保真度含泄漏 (Pedersen 2007; d = 2 时
  = 论文 Eq. 3.4 的六轴态平均, 测试逐位对过), 在驱动系里比, **不给**虚 Z 补偿 (论文口径: 相位误差算误差)。
* **CR 门** (Rigetti & Devoret 2010; Chow 2011): 控制比特上平顶 cos 斜坡脉冲, 频率 = 目标比特缀饰频率 − δ;
  误差 = 1 − max_{前后任意单比特旋转} F(ZX90) (SuperGrad ``compute_fidelity_with_1q_rotation_axis``, arbit_single;
  ZX90 与 CNOT 局域等价) —— 即假定单比特门理想。驱动相位只是目标比特的局域系变换, 被补偿吸收;
  失谐 δ 不是 (控制比特 |0⟩ / |1⟩ 时目标比特的两个转动同时变, 相对转动也变), 所以标定幅度与 δ (``_cr``)。幅度初值 = 一阶闭式
  ``c_ZX = −(gΩ/2)·α_c/(Δ(Δ+α_c))`` (H ⊃ c_ZX·Z⊗X, g = J·n₀₁·n₀₁; Magesan & Gambetta PRA 101, 052308 (2020))。

ponytail: 只演化门涉及的比特 (旁观比特 / 读出腔不进), 无退相干; 要加时往 ``_dressed`` 的 SCGraph 里加节点 / 改 mesolve。
依赖 SuperGrad (``pip install -e '.[gates]'``, 拉 jax / dm-haiku / scipy), 全部惰性 import (契约「import 纯度」)。
"""

from __future__ import annotations

import math
import warnings

from .errors import QuantumDslError

__all__ = ["GATE_KINDS", "simulate_gates"]

GATE_KINDS = ("x_drag", "cr")
STEPS_PER_NS = 50          # 相互作用绘景中点步数; 测试锚了步数加倍时门误差的变化
MIN_OVERLAP = 0.75         # 缀饰计算态与同名裸态的最小重叠
COARSE_STEPS_PER_NS = 10   # CR 标定扫驱动频率时用, 只用来挑谷; 报的误差都用 STEPS_PER_NS
_TWO_PI = 2.0 * math.pi


def _supergrad():
    """``.[gates]`` 装没装; build / tune 在第一次 FEM 之前就调 (缺依赖不能等解完才 raise)。"""
    try:
        import supergrad  # noqa: F401  (import 时打开 jax x64)
    except ImportError as exc:
        raise QuantumDslError("gates: needs SuperGrad — pip install -e '.[gates]' "
                              "(pulls jax / dm-haiku / scipy)") from exc


def _dressed(qubits, j_ghz: float, levels: int):
    """SuperGrad 静态系统: ``qubits = [(节点名, E_C GHz, E_J GHz)]`` (+ 两个时的耦合 J GHz) →
    (Λ rad/ns 以基态为零, [各比特 n 算符 (缀饰基)])。缀饰态按裸积基标签排 (节点按名字排序, 调用方用 'c' < 't');
    两比特杂化太强、计算态没有明确定义时 raise (``MIN_OVERLAP``)。"""
    import jax.numpy as jnp
    import numpy as np
    from supergrad.helper import Helper
    from supergrad.scgraph.graph import SCGraph
    from supergrad.utils.utility import identity_wrap

    graph = SCGraph()
    for name, e_c, e_j in qubits:
        graph.add_node(name, ec=_TWO_PI * e_c, ej=_TWO_PI * e_j, system_type="transmon",
                       arguments={"ng": 0.0, "phiext": 0.0, "basis": "charge", "n_max": 31, "num_basis": 62,
                                  "truncated_dim": levels})
    if len(qubits) == 2:
        graph.add_edge(qubits[0][0], qubits[1][0], capacitive_coupling={"strength": _TWO_PI * j_ghz})

    class Static(Helper):
        def _init_quantum_system(self):
            self.hilbertspace = self.graph.convert_graph_to_quantum_system(
                add_random=False, share_params=False, truncated_dim=levels)

        def matrices(self):
            hs = self.hilbertspace
            u = hs.compute_transform_matrix()            # 积基 → 缀饰本征基
            lam = jnp.real(jnp.diag(u.conj().T @ hs.idling_hamiltonian_in_prod_basis().full() @ u))
            return lam, [u.conj().T @ identity_wrap(hs[name].n_operator, hs.subsystem_list).full() @ u
                         for name, _, _ in qubits], jnp.abs(jnp.diag(u)) ** 2

    st = Static()
    st.graph, st.share_params, st.unify_coupling = graph, False, False
    lam, ns, overlap = st.matrices(st.all_params)
    lam, ns = np.asarray(lam), [np.asarray(n) for n in ns]
    if len(qubits) == 2:
        # 计算态与同名裸态的重叠 |⟨裸|缀饰⟩|²: |01⟩ / |10⟩ 近共振, 或 |11⟩ 撞上 |02⟩ / |20⟩ 时掉到 1/2 附近, 标号就没有意义了
        worst, label = min((float(overlap[k]), s) for k, s in zip((0, 1, levels, levels + 1), ("00", "01", "10", "11")))
        if not worst >= MIN_OVERLAP:
            raise QuantumDslError(
                f"gates: dressed |{label}> keeps only {worst:.3g} of the bare state (needs >= {MIN_OVERLAP}) — the "
                f"computational states are not well defined; dressed f01 difference "
                f"{abs(lam[levels] - lam[1]) / _TWO_PI * 1e3:.4g} MHz at J = {j_ghz * 1e3:.4g} MHz, (name, E_C GHz, "
                f"E_J GHz) = {qubits}; move the two f01 away from each other and from the other qubit's f12, or "
                f"weaken the coupling")
    return lam - lam[0], ns


def _propagate(lam, drive, eps, w_d: float, t_ns: float, steps_per_ns=None):
    """U_I(T): 对 diag(Λ) 的相互作用绘景, ``i dU/dt = E(t)·e^{iΛt} N e^{−iΛt} U``, 驱动 ``E(t) = Re[ε(t)·e^{−iω_d t}]``
    (ε = 慢复包络)。SuperGrad ode_expm 每步取**步内平均**的 H_I: 包络取中点, 快相位 e^{iνt} 精确积分 (× sinc(ν·dt/2))
    —— 一阶 Magnus + 振荡项精确求积, 仍是厄米。只在中点取样相位的话, 2ω_d … 4ω_d 的反旋转项要逐周期分辨
    (两比特 5 能级 50 步/ns 时 CR 泄漏差 20%); 这样步数只受包络与换位子限制。"""
    import jax.numpy as jnp
    from supergrad.time_evolution.ode import ode_expm

    steps = max(int(round(t_ns * (steps_per_ns or STEPS_PER_NS))), 1)
    dt = t_ns / steps
    dl = jnp.asarray(lam[:, None] - lam[None, :])
    lo, hi = dl - w_d, dl + w_d                       # ε 项 / ε* 项的相位频率 (w_d 可以是被求导的量)
    op = jnp.asarray(drive)
    a_lo = op * jnp.sinc(lo * dt / (2 * math.pi))     # jnp.sinc(x) = sin(πx)/(πx)
    a_hi = op * jnp.sinc(hi * dt / (2 * math.pi))

    def gen(_, t):
        e = eps(t)
        return -0.5j * (e * a_lo * jnp.exp(1j * lo * t) + jnp.conj(e) * a_hi * jnp.exp(1j * hi * t))

    return ode_expm(gen, jnp.eye(len(lam), dtype=complex), jnp.array([0.0, t_ns]),
                    astep=steps + 1, custom_vjp=None)[-1]


def gaussian(t, t_g, sigma):
    """Gambetta 2011 Eq. 3.2 截断高斯 (单位面积, 两端为零) 与其时间导数。"""
    import jax.numpy as jnp
    from jax.scipy.special import erf

    off = jnp.exp(-t_g ** 2 / (8 * sigma ** 2))
    norm = jnp.sqrt(2 * jnp.pi * sigma ** 2) * erf(t_g / jnp.sqrt(8 * sigma ** 2)) - t_g * off
    e = jnp.exp(-(t - t_g / 2) ** 2 / (2 * sigma ** 2))
    return (e - off) / norm, -(t - t_g / 2) / sigma ** 2 * e / norm


def _gaussian_sq_integral(t, t_g, sigma):
    """∫₀ᵗ g² dt' (g = ``gaussian`` 的单位面积截断高斯) 的 erf 闭式 —— γ 失谐的相位斜坡 ∫δ 用它 (jax 可导, 不做数值累加)。
    g = (e − off)/norm ⇒ ∫g² = (∫e² − 2·off·∫e + off²·t)/norm², e = exp(−(t − c)²/2σ²) 与 e² 的积分各是一个 erf。"""
    from jax.scipy.special import erf

    c, s2 = t_g / 2, math.sqrt(2) * sigma
    off = math.exp(-t_g ** 2 / (8 * sigma ** 2))
    norm = math.sqrt(2 * math.pi) * sigma * math.erf(c / s2) - t_g * off
    i1 = sigma * math.sqrt(math.pi / 2) * (erf((t - c) / s2) + math.erf(c / s2))
    i2 = sigma * math.sqrt(math.pi) / 2 * (erf((t - c) / sigma) + math.erf(c / sigma))
    return (i2 - 2 * off * i1 + off ** 2 * t) / norm ** 2


def _drag_starts(lam1: float) -> dict:
    """``drag_gamma`` 的多起点 (β, γ) = 论文 §IV B 的一阶闭式解 + 默认族的起点 (amp = 1, δ₀ = 0 都一样); 标定取误差最小的。"""
    return {"optimal": {"beta": lam1 / 2, "gamma": (lam1 ** 2 - 2 * lam1) / 4},   # Eq. 4.41
            "motzoi": {"beta": 1.0, "gamma": (lam1 ** 2 - 4) / 4},               # Eq. 4.42 (Motzoi 2009)
            "y_only": {"beta": lam1 ** 2 / 4, "gamma": 0.0},                     # Eq. 4.36
            "default": {"beta": lam1 / 2, "gamma": 0.0}}                         # 默认族的起点, γ 从 0 放开


def _x_drag(spec: dict, q: dict) -> dict:
    import jax
    import jax.numpy as jnp
    from jax.flatten_util import ravel_pytree
    from scipy.optimize import least_squares
    from supergrad.utils.fidelity import compute_average_fidelity_with_leakage as fid
    from supergrad.utils.optimize import scipy_minimize

    lam, (n,) = _dressed([("q", q["E_C_GHz"], q["E_J_GHz"])], 0.0, spec["levels"])
    w01, alpha = lam[1], lam[2] - 2 * lam[1]
    n01 = abs(n[0, 1])
    lam1 = abs(n[1, 2]) / n01
    t_g = spec["t_gate_ns"]
    target = jnp.array([[0, 1], [1, 0]], dtype=complex)
    # γ 族 (opt-in ``drag_gamma``, Eq. 4.46 全族): δ(t) = δ₀ + γ·Ω_G²/Δ, Ω_G = π·g (论文 A = π 的参考高斯, rad/ns, 不乘 amp),
    # Δ = 2π·α = alpha (rad/ns, < 0), γ 无量纲 (= tools/gambetta2011.py 的 g)。固定频率比特按 App. B 用驱动相位实现:
    # ε → ε·e^{iγ·k·Φ(t)}, k = π²/Δ, Φ = ∫₀ᵗ g²; 末端驱动系帧多转 γ·k·Φ(T) (δ₀ 那份已在 ω_d 与下面的帧因子里)。
    k_gamma, phi_end = math.pi ** 2 / alpha, float(_gaussian_sq_integral(t_g, t_g, t_g / 4))

    def block(x):
        """驱动系 (ω_d = ω01 − δ₀) 里从计算空间出发的两列: U = e^{−i(Λ − ω_d·N)T}·U_I。前两行 = 2×2 计算块, 其余 = 泄漏
        (泄漏行的相位没有乘, 不影响误差)。"""
        def eps(t):                                   # ε = Ωx + iΩy ⇔ E = Ωx cos ω_d t + Ωy sin ω_d t
            g, dg = gaussian(t, t_g, t_g / 4)
            e = math.pi / n01 * x["amp"] * (g - 1j * x["beta"] / alpha * dg)
            if "gamma" in x:
                e = e * jnp.exp(1j * x["gamma"] * k_gamma * _gaussian_sq_integral(t, t_g, t_g / 4))
            return e

        u = _propagate(lam, n, eps, w01 - x["detuning"], t_g)[:, :2]
        frame = jnp.array([1.0, jnp.exp(-1j * x["detuning"] * t_g)])
        if "gamma" in x:
            frame = frame * jnp.array([1.0, jnp.exp(-1j * x["gamma"] * k_gamma * phi_end)])
        return u.at[:2].multiply(frame[:, None])

    def calibrate(x0, **fixed):
        """L-BFGS 选盆地, 再由最小二乘 (LM) 走到谷底。log₁₀(1 − F) 的谷窄而弯, 门长 ≳ 50 ns 时 L-BFGS 常停在 β 的初值附近
        (误差高 2–4 个量级, ``res.success`` 分不出来), 换起点或参数标度只是少停几次; 残差形式从停住的地方几步就到。"""
        def loss(x):                                  # 下限: 1 − F 舍入到 ≤ 0 时 log 不出 NaN
            return jnp.log10(jnp.maximum(1 - fid(target, block({**x, **fixed})[:2]), 1e-16))

        res = scipy_minimize(loss, x0, method="L-BFGS-B", options={"maxiter": 200})
        v0, unravel = ravel_pytree(res.x)

        @jax.jit
        def residual(v):                              # ‖r‖² = 1 − F (physics §15.3: 泄漏 + 计算块偏离目标门的部分)
            u = block({**unravel(v), **fixed})
            off = u[:2] - target * jnp.trace(target @ u[:2]) / 2
            r = jnp.concatenate([u[2:].ravel() / math.sqrt(2), off.ravel() / math.sqrt(3)])
            return jnp.concatenate([r.real, r.imag])

        v = least_squares(residual, v0, jac=jax.jit(jax.jacfwd(residual)), method="lm", x_scale="jac").x
        x, r = {**unravel(v), **fixed}, residual(v)
        # 误差与泄漏按平方和报, 不从 1 里减: 最优值到 1e-14 时相减会得到负数
        return x, float(r @ r), float(jnp.sum(jnp.abs(block(x)[2:]) ** 2)) / 2

    one, zero = jnp.asarray(1.0), jnp.asarray(0.0)
    extra = {}
    if spec.get("drag_gamma"):        # 误差零点孤立、曲面多盆地 (physics §15.1): 多起点 L-BFGS, 留最好的
        runs = {k: calibrate({"amp": one, "detuning": zero, **{p: jnp.asarray(v) for p, v in s.items()}})
                for k, s in _drag_starts(lam1).items()}
        start = min(runs, key=lambda k: runs[k][1])
        x, err, leak = runs[start]
        extra = {"drag_gamma": float(x["gamma"]), "drag_start": start}
    else:
        x, err, leak = calibrate({"amp": one, "beta": jnp.asarray(lam1 / 2), "detuning": zero})
    err_g = calibrate({"amp": one, "detuning": zero}, beta=zero)[1]
    return {"qubit": spec["qubit"], "f01_GHz": w01 / _TWO_PI, "anharmonicity_MHz": alpha / _TWO_PI * 1e3,
            "error": err, "leakage": leak, "gaussian_error": err_g,
            "amp": float(x["amp"]), "drag_beta": float(x["beta"]), "beta_first_order": lam1 / 2,
            "lambda1": lam1, "detuning_MHz": float(x["detuning"]) / _TWO_PI * 1e3, **extra}


def _cr(spec: dict, qc: dict, qt: dict, beta: float) -> dict:
    import jax
    import jax.numpy as jnp
    import numpy as np
    from scipy.optimize import minimize, minimize_scalar
    from supergrad.utils.fidelity import compute_fidelity_with_1q_rotation_axis

    d = spec["levels"]
    j_ghz = 8.0 * beta * math.sqrt(qc["E_C_GHz"] * qt["E_C_GHz"])
    lam, (n_c, n_t) = _dressed([("c", qc["E_C_GHz"], qc["E_J_GHz"]), ("t", qt["E_C_GHz"], qt["E_J_GHz"])],
                               j_ghz, d)
    comp = np.array([0, 1, d, d + 1])                      # |c t⟩ = 00, 01, 10, 11
    w_c, w_t = lam[d], lam[1]
    zz = lam[d + 1] - w_c - w_t
    alpha_c = lam[2 * d] - 2 * w_c
    delta = w_c - w_t
    g = j_ghz * _TWO_PI * abs(n_c[0, d]) * abs(n_t[0, 1])   # 交换耦合 (缀饰矩阵元近似裸的, 只进初值)
    t_g, ramp = spec["t_gate_ns"], spec["ramp_ns"]
    c_zx = -(g / 2) * alpha_c / (delta * (delta + alpha_c))   # 每单位 Ω 的 ZX 系数 (一阶)
    omega0 = (math.pi / 4) / (abs(c_zx) * (t_g - ramp))   # cos 斜坡平顶的面积 = (t_g − ramp)·Ω
    amp0 = omega0 / abs(n_c[0, d])
    resid = jnp.asarray(np.array([0.0, 0.0, 0.0, zz]))      # 每比特各自缀饰频率的旋转系里只剩 ZZ 相位
    zx90 = jax.scipy.linalg.expm(-1j * math.pi / 4 * jnp.kron(jnp.diag(jnp.array([1.0, -1.0])),
                                                             jnp.array([[0.0, 1.0], [1.0, 0.0]])))

    def envelope(t):
        up, down = (1 - jnp.cos(jnp.pi * t / ramp)) / 2, (1 - jnp.cos(jnp.pi * (t_g - t) / ramp)) / 2
        return jnp.where(t < ramp, up, jnp.where(t > t_g - ramp, down, 1.0))

    def block(x, steps_per_ns=None):                      # x = (幅度 / amp0, δ·t_g)
        m = _propagate(lam, n_c, lambda t: x[0] * amp0 * envelope(t), w_t - x[1] / t_g, t_g,
                       steps_per_ns)[jnp.ix_(comp, comp)]
        return jnp.exp(-1j * resid * t_g)[:, None] * m

    def infidelity(x, steps_per_ns=None):
        return 1 - compute_fidelity_with_1q_rotation_axis(
            zx90, block(x, steps_per_ns), opt_method="lbfgs", compensation_option="arbit_single")[0]

    # 误差在 (幅度, δ) 平面上有一两个谷, 谷间隔着泄漏的振荡, 只从 δ = 0 或粗扫最低的一点下降会漏掉更低的谷。粗步长: 扫 δ (每点只调幅度),
    # 从最好的 4 点各自细调; 再用正式步长从最低的那个收尾。幅度区间只含 ZX 角 π/4 那一瓣 (0 与 2×、3× 处是局域 / 另一个 CNOT 等价点)。
    (lo, hi), top = (0.4, 2.2), math.pi                   # |δ| ≤ 1/(2·t_g)

    def descend(f, start, da, dy, tol):
        a, y = start
        return minimize(lambda x: math.log10(max(float(f(jnp.asarray(x))), 1e-16)), start, method="Nelder-Mead",
                        bounds=[(lo, hi), (-top, top)],
                        options={"initial_simplex": [[a, y], [a * (1 - da), y], [a, y - math.copysign(dy, y)]],
                                 "xatol": tol, "fatol": 10 * tol, "maxfev": 100})

    rough = jax.jit(lambda x: infidelity(x, COARSE_STEPS_PER_NS))
    grid = []
    for y in np.linspace(-top, top, 9):
        r = minimize_scalar(lambda a: float(rough(jnp.array([a, y]))), bounds=(lo, hi), method="bounded",
                            options={"xatol": 1e-3})
        grid.append((r.fun, (float(r.x), float(y))))
    best = min((descend(rough, x, 0.03, 0.4, 3e-3) for _, x in sorted(grid)[:4]), key=lambda r: r.fun)
    res = descend(jax.jit(infidelity), best.x, 0.005, 0.05, 1e-3)
    ratio, y = res.x
    if not (lo * 1.01 < ratio < hi * 0.99 and abs(y) < top * 0.99):
        warnings.warn(f"gates: CR {spec['name']!r} calibration ended on its search bound (amplitude {ratio:.2f}× the "
                      f"first-order estimate in [{lo}, {hi}], drive detuning {y / _TWO_PI / t_g * 1e3:+.2f} MHz in "
                      f"±{500 / t_g:.2f}) — the reported error is not a calibrated optimum", stacklevel=3)
    m = np.asarray(block(jnp.asarray(res.x)))
    return {"control": spec["control"], "target": spec["target"], "ramp_ns": ramp,
            "error": 10.0 ** res.fun, "leakage": 1 - float(np.trace(m.conj().T @ m).real) / 4,
            "zz_static_MHz": zz / _TWO_PI * 1e3, "detuning_MHz": delta / _TWO_PI * 1e3,
            "drive_MHz": ratio * omega0 / _TWO_PI * 1e3, "drive_first_order_MHz": omega0 / _TWO_PI * 1e3,
            "drive_detuning_MHz": y / _TWO_PI / t_g * 1e3,   # (ω_t − ω_d)/2π, 与 X 门的 δ₀ 同号
            "coupling_J_MHz": j_ghz * 1e3}


def simulate_gates(hamiltonian: dict, gates) -> list[dict]:
    """results.yaml 的 ``hamiltonian`` 段 (qubits 的 E_C_GHz / E_J_GHz, couplings 的 β) + 门声明 (``load_meta`` 校验后的
    ``gates`` 条目: name, kind, t_gate_ns, levels, qubit [, drag_gamma] │ control + target [, ramp_ns][, max_error]) → 每门一条结果。
    声明了 ``max_error`` 的门另有 ``pass``, 未达标只 warn (与 targets 同: 偏差是要报的信息)。"""
    _supergrad()
    from threadpoolctl import threadpool_limits

    qubits = {q["name"]: q for q in hamiltonian.get("qubits") or []}
    betas = {frozenset((c["qubit_a"], c["qubit_b"])): c["beta"] for c in hamiltonian.get("couplings") or []}
    # OpenBLAS 多线程与 XLA 线程池争抢: jax 的 CPU expm 在 ≥ 24 维 (两比特 levels 5 = 25) 每步 12 ms,
    # 单线程 60–80 µs (实测 2026-10-28, 20 核 WSL)。小矩阵 BLAS 本来就不该开线程。
    with threadpool_limits(limits=1, user_api="blas"):
        return _simulate(qubits, betas, gates)


def _simulate(qubits, betas, gates) -> list[dict]:
    out = []
    for spec in gates:
        names = [spec["qubit"]] if spec["kind"] == "x_drag" else [spec["control"], spec["target"]]
        missing = [n for n in names if n not in qubits]
        if missing:
            raise QuantumDslError(f"gates: {spec['name']!r} names unknown qubit(s) {missing}; "
                                  f"hamiltonian has {sorted(qubits)}")
        if spec["kind"] == "x_drag":
            row = _x_drag(spec, qubits[names[0]])
        else:
            row = _cr(spec, qubits[names[0]], qubits[names[1]], betas[frozenset(names)])
        row = {"name": spec["name"], "kind": spec["kind"], "t_gate_ns": spec["t_gate_ns"],
               "levels": spec["levels"], **{k: v.item() if hasattr(v, "item") else v for k, v in row.items()}}
        if "max_error" in spec:
            row.update(max_error=spec["max_error"], **{"pass": row["error"] <= spec["max_error"]})
        out.append(row)
    missed = [r for r in out if r.get("pass") is False]
    if missed:
        warnings.warn(f"gates: {len(missed)}/{len(out)} above max_error — " + "; ".join(
            f"{r['name']} error {r['error']:.3g} > {r['max_error']:.3g}" for r in missed), stacklevel=3)
    return out
