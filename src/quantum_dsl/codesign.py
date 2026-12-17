# -*- coding: utf-8 -*-
"""两比特芯片的门误差与器件参数联合优化 (docs/physics.md §15.4)。

模型: 两个 transmon (电荷基精确本征态, 各取 ``levels`` 能级) + 有符号电容耦合 J·n₁n₂, 由两条控制线上的电压驱动:

    H(t) = H₁ + H₂ + J·n₁n₂ + u₁(t)·(n₁ + x₂₁n₂) + u₂(t)·(n₂ + x₁₂n₁),   u_p = 2e·η_pp·V_p/ħ,  x_kp = η_kp/η_pp。

η 与 J 都来自同一张电容矩阵 (results.yaml 的 ``hamiltonian.network``), x 就是经典微波串扰。不做旋转波近似。

门与误差:

* 单比特层: 每个比特一套 DRAG 脉冲 (幅度, 导数系数, 失谐), **同一套**脉冲用于 X⊗I、I⊗X、X⊗X, 取三者平均。两条线不同频,
  X⊗X 的误差随两路载波的相对相位 (= 起始时刻) 变, 对相位取平均。
* CNOT: 控制线加目标比特频率的平顶脉冲 (交叉共振), 目标线同时加同频的补偿音 (Kandala 2021 的直接 CNOT, 无 echo)。
* 误差 = 含泄漏的平均门误差, 只允许门后各加一个虚 Z; 退相干按一阶公式相加: 单比特层 d/(2(d+1))·T·Σ_k(1/T1 + 1/Tφ), d = 4;
  CNOT 的控制比特在平顶期有约 10% 布居在 |2⟩, 同一公式沿脉冲积分 (``_decoherence``)。

读出腔不进主模型: 比特频率低于腔频, 腔节点近似接地, J、η 都取接地后的约化值 (``device_from_results``)。

传播: n₁ 与 n₂ 对易, 在二者共同的本征基里耦合与驱动都是对角的。每步 = 常矩阵 e^{−iH₀dt} 乘一次 + 对角相位一次 (Strang 分裂),
只传播 4 列。整段可由 jax 反向求导, 对脉冲参数与器件参数 (E_J/E_C, 频率, J) 同时给出梯度。

闭环 ``codesign(meta, out)`` (meta 的 ``codesign:`` 段): 每轮 ① ``tune`` 把设计指标落到版图 (FEM 在环) → ② 用得到的电容矩阵标定脉冲、
算总误差 → ③ 以这个器件为起点优化器件参数, 得到新的设计指标 → 回到 ①。预计的改善小于 ``tol`` 时停。
"""

from __future__ import annotations

import contextlib
import functools
import math

from .errors import QuantumDslError

__all__ = ["codesign", "device_from_results", "error_budget", "calibrate", "scan", "optimize_device"]

TWO_PI = 2 * math.pi
R_RANGE = (20.0, 200.0)          # transmon 多项式的 E_J/E_C 范围
DIM = 4                          # 计算空间维数
T_RANGE = {"t_x": (8.0, 40.0), "t_cnot": (60.0, 400.0)}      # 门时长范围 (ns); 传播步数按上界取, 步数因此与被优化的时长无关


def _x64():
    """误差在 1e-5 量级, 单精度不够。每个入口都先调 (SuperGrad 的 import 也会打开, 但本模块不依赖它)。"""
    import jax
    jax.config.update("jax_enable_x64", True)


# ------------------------------------------------------------------ 器件

@functools.lru_cache(maxsize=None)
def _transmon_table(levels: int, degree: int = 20):
    """能级 ε_k(r) = E_k/E_C 与矩阵元 n_jk(r) 对 ln r 的 Chebyshev 系数, r = E_J/E_C。

    电荷基在 n_g = 0 处高能级近简并, 直接对 eigh 求导会发散; 这里先在节点上精确对角化, 再拟合成光滑函数。"""
    import numpy as np
    from numpy.polynomial import chebyshev as C

    lo, hi = np.log(R_RANGE)
    z = np.cos(np.pi * (np.arange(degree + 1) + 0.5) / (degree + 1))
    n = np.arange(-30, 31.0)
    rows = []
    for r in np.exp(lo + (z + 1) / 2 * (hi - lo)):
        e, v = np.linalg.eigh(np.diag(4 * n * n) - r / 2 * (np.eye(61, k=1) + np.eye(61, k=-1)))
        v = v[:, :levels]
        nm = v.T @ (n[:, None] * v)
        s = np.cumprod(np.concatenate([[1.0], np.sign(np.diag(nm, 1))]))      # 规范: n_{j,j+1} > 0
        rows.append(np.concatenate([e[:levels] - e[0], (s[:, None] * nm * s).ravel()]))
    return C.chebfit(z, np.array(rows), degree)


def _transmon(f01, r, levels):
    """(f01 GHz, r = E_J/E_C) → (能级 rad/ns, n 矩阵, E_C GHz)。f01 与 r 定下后 E_C = f01/ε₁(r)。"""
    import jax.numpy as jnp

    lo, hi = math.log(R_RANGE[0]), math.log(R_RANGE[1])
    z = 2 * (jnp.log(r) - lo) / (hi - lo) - 1
    c = jnp.asarray(_transmon_table(levels))
    t = jnp.cos(jnp.arange(len(c)) * jnp.arccos(z))
    y = t @ c
    e, n = y[:levels], y[levels:].reshape(levels, levels)
    return TWO_PI * f01 * e / e[1], n, f01 / e[1]


def device_from_results(hamiltonian: dict, control: str, target: str, lines, *, resonators=False) -> dict:
    """results.yaml 的 ``hamiltonian`` 段 → 器件参数。``lines`` = (控制比特的控制线 port 名, 目标比特的)。

    返回 f (裸 f01, GHz)、r (E_J/E_C)、J (GHz, 取正: 必要时把一个比特的 n 反号)、xi (串扰的几何部分, 2×2)、gamma1 (经全部 port
    与读出腔的衰减, 1/ns)、eta (2×2, 电压系数)。下标 0 = 控制比特, 1 = 目标比特。

    ``inverse_cap`` 的 2×2 子块相当于令腔上的电荷为零, 而 ω < ω_r 时腔经自身电感近似接地, 控制线靠近腔时两者给出的 η 能差 6–7%, 所以先把腔节点接地
    再求逆。``resonators=True`` 时改为把全部读出腔 (各取 3 能级) 留在模型里, 用于核对。"""
    import numpy as np

    net = hamiltonian.get("network") or {}
    names = [control, target]
    missing = [n for n in names if n not in net.get("modes", ())] + [p for p in lines if p not in net.get("ports", ())]
    if missing:
        raise QuantumDslError(f"codesign: {missing} not in hamiltonian.network (modes {net.get('modes')}, "
                              f"ports {net.get('ports')})")
    k = [net["modes"].index(n) for n in names]
    p = [net["ports"].index(n) for n in lines]
    kinv, eta = np.array(net["inverse_cap_per_fF"]), np.array(net["eta"])[:, p]
    per = next(x["E_C_GHz"] for x in hamiltonian["qubits"] if x["name"] == control) / kinv[k[0], k[0]]      # e²/2h: E_C = per·[C⁻¹]_kk
    rs = hamiltonian.get("resonators") or []
    if not resonators and rs:
        live = [i for i, n in enumerate(net["modes"]) if n not in {r["name"] for r in rs}]
        c = np.linalg.inv(kinv)
        kinv, eta, k = np.linalg.inv(c[np.ix_(live, live)]), (c @ eta)[live], [live.index(i) for i in k]
        eta = kinv @ eta
    flip = np.ones(len(kinv))
    flip[k[1]] = np.sign(kinv[k[0], k[1]]) or 1.0             # 宇称变换 n₂ → −n₂: J 与 η 的这一行同时变号
    kinv, eta = flip[:, None] * kinv * flip, flip[:, None] * eta
    q = {x["name"]: x for x in hamiltonian["qubits"]}
    e_c = np.array([q[n]["E_C_GHz"] for n in names])
    j = float(8 * per * kinv[k[0], k[1]])                     # 4e²[C⁻¹]₀₁ / h
    g1 = [1e-3 / q[n]["T1_port_us"] + sum(1e-3 / x["T1_purcell_us"] for x in hamiltonian.get("readout") or []
                                          if x["qubit"] == n) for n in names]
    diag = np.diag(eta[k])
    x = eta[k] / diag                                         # x[k, p]: 线 p 加在比特 k 上的相对幅度
    dev = {"f": [q[n]["f01_exact_GHz"] for n in names], "r": [q[n]["EJ_over_EC"] for n in names], "J": j}
    out = {**dev, "xi": _split_crosstalk(x, j, e_c), "gamma1": g1, "eta": eta[k].tolist()}
    if resonators:
        ks = k + [net["modes"].index(r["name"]) for r in rs]
        c = kinv[np.ix_(ks, ks)]
        out["res"] = {"f": [r["f_r_GHz"] for r in rs], "levels": 3, "J": (8 * per * c).tolist(),
                      "n_zpf": [math.sqrt(r["f_r_GHz"] / (16 * per * c[2 + i, 2 + i])) for i, r in enumerate(rs)],
                      "x": (eta[ks[2:]] / diag).tolist()}
    return out


def _split_crosstalk(x, j, e_c):
    """x_kp = J/(8E_C,p) + ξ_kp: 第一项是经比特间耦合电容的静电传递, 随 J 变; ξ ≈ (c_kp/c_pp)·E_C,k/E_C,p 来自线到另一比特的
    直接互容, 主要随走线变。优化时当常数, 每轮由新版图重读。"""
    return [[0.0, float(x[0, 1] - j / (8 * e_c[1]))], [float(x[1, 0] - j / (8 * e_c[0])), 0.0]]


def _static(dev, levels):
    """→ 裸积基的 H₀ (rad/ns), 4 个缀饰计算态 (列) 与能量, n 的本征基, 每条线在该基上的对角驱动算符, 标量参数。

    ``dev["res"]`` (``device_from_results(..., resonators=True)``) 给出时把读出腔作为谐振子一起放进来, 计算态取腔的真空。"""
    import jax
    import jax.numpy as jnp

    f, r, j, res = dev["f"], dev["r"], dev["J"], dev.get("res")
    (e0, n0, ec0), (e1, n1, ec1) = _transmon(f[0], r[0], levels), _transmon(f[1], r[1], levels)
    modes = [(e0, n0), (e1, n1)]
    pairs = {(0, 1): j}
    x = [[1.0, j / (8 * ec1) + dev["xi"][0][1]], [j / (8 * ec0) + dev["xi"][1][0], 1.0]]      # x[模][线]
    if res:
        m = res["levels"]
        ladder = jnp.diag(jnp.sqrt(jnp.arange(1.0, m)), 1)
        modes += [(TWO_PI * fr * jnp.arange(m), z * (ladder + ladder.T)) for fr, z in zip(res["f"], res["n_zpf"])]
        pairs |= {(a, b): res["J"][a][b] for b in range(2, len(modes)) for a in range(b)}
        x += res["x"]
    dims = [len(e) for e, _ in modes]

    def spread(v, k):                                      # 模 k 的对角量铺到积空间
        return jnp.kron(jnp.kron(jnp.ones(math.prod(dims[:k])), v), jnp.ones(math.prod(dims[k + 1:])))

    w, q = jnp.ones((1, 1)), []
    for k, (_, n) in enumerate(modes):
        qk, wk = jnp.linalg.eigh(n)
        q.append(spread(qk, k))
        w = jnp.kron(w, wk)
    # 各模的 n 互相对易, 全部耦合在它们共同的本征基里是对角的
    h0 = jnp.diag(sum(spread(e, k) for k, (e, _) in enumerate(modes)))
    h0 = h0 + TWO_PI * (w * sum(g * q[a] * q[b] for (a, b), g in pairs.items())) @ w.T
    lam, v = jnp.linalg.eigh((h0 + h0.T) / 2)
    bare = jnp.array([0, 1, levels, levels + 1]) * math.prod(dims[2:])
    idx = jnp.argmax(jnp.abs(v[bare]) ** 2, axis=1)
    d = v[:, idx] * jnp.sign(v[bare, idx])
    e = lam[idx] - lam[idx[0]]
    # 退相干的跳跃算符 (在 n 的共同本征基里): 每个比特的衰减 (n 的下降部分, 按 n₀₁ 归一) 与纯退相位 √2·(激发数)
    def lift(op, k):
        return w.T @ jnp.kron(jnp.kron(jnp.eye(math.prod(dims[:k])), op), jnp.eye(math.prod(dims[k + 1:]))) @ w

    jumps = tuple(lift(a, k) for k, (_, n) in enumerate(modes[:2])
                  for a in (jnp.triu(n, 1) / n[0, 1], math.sqrt(2) * jnp.diag(jnp.arange(float(levels)))))
    return {"h0": h0 - lam[idx[0]] * jnp.eye(len(lam)), "d": d, "e": e, "w": w,
            "lines": tuple(sum(x[k][p] * q[k] for k in range(len(modes))) for p in (0, 1)), "n01": (n0[0, 1], n1[0, 1]),
            "freq": (e[2], e[1]), "alpha": (e0[2] - 2 * e0[1], e1[2] - 2 * e1[1]), "zz": e[3] - e[1] - e[2],
            "ec": (ec0, ec1), "idx": idx, "jumps": jumps}


# ------------------------------------------------------------------ 传播与误差

def _propagate(st, drives, t_g, steps, every=0):
    """``drives(t)`` → (u₁, u₂) rad/ns。返回 (4 个计算态演化后的列在缀饰计算基里的块, 途中每 ``every`` 步的列)。kick 放在每步中点。"""
    import jax
    import jax.numpy as jnp

    dt = t_g / steps
    w, (l0, l1) = st["w"], st["lines"]
    a = w.T @ jax.scipy.linalg.expm(-1j * dt * st["h0"]) @ w
    u0, u1 = jax.vmap(drives)((jnp.arange(steps) + 0.5) * dt)

    def step(psi, u):
        psi = a @ (jnp.exp(-1j * dt * (u[0] * l0 + u[1] * l1))[:, None] * psi)
        return psi, (psi if every else None)

    psi, path = jax.lax.scan(step, (w.T @ st["d"]).astype(complex), (u0, u1))
    # 首尾各半步自由演化: 初态是 H₀ 本征态, 只差相位
    half = jnp.exp(0.5j * dt * st["e"])
    return half[:, None] * (st["d"].T @ (w @ psi)) * jnp.conj(half)[None, :], (path[::every] if every else None)


def _block(st, drives, t_g, steps):
    return _propagate(st, drives, t_g, steps)[0]


def _decoherence(dev, st, coh, path, t_g):
    """沿脉冲的一阶退相干误差 Σ_L γ_L ∫dt [tr(ψ†L†Lψ) − |tr(ψ†Lψ)|²/d]/(d+1), ψ(t) = 4 个计算态的瞬时列。

    计算态不离开计算空间时等于 ``_rate``·t_g。差别来自控制比特在平顶期的 |2⟩ 布居: 衰减约快一倍, 退相位快四倍 (白噪声)。
    忽略的项: 跳跃后停在计算空间外的部分权重是 1/d 而不是 1/(d+1) (终版器件上约 1%)。"""
    import jax
    import jax.numpy as jnp

    def one(op):
        y = jnp.einsum("ab,tbc->tac", op, path)
        return jnp.mean(jnp.sum(jnp.abs(y) ** 2, (1, 2)) - jnp.abs(jnp.sum(jnp.conj(path) * y, (1, 2))) ** 2 / DIM)

    rates = [r for k in (0, 1) for r in (_gamma1(dev, st, coh, k), 1.0 / coh["T_phi_ns"])]
    return t_g / (DIM + 1) * sum(g * one(op) for g, op in zip(rates, st["jumps"]))


def _gate_error(m, target):
    """含泄漏的平均门误差, 对门后两个虚 Z 角取最优。角度由交替最大化求出并停止求导 (最优点处包络定理成立)。"""
    import jax
    import jax.numpy as jnp

    c = jnp.sum(m * jnp.conj(target), axis=1)             # (M U†)_jj, 行 = 00, 01, 10, 11
    cs = jax.lax.stop_gradient(c)

    def sweep(phi, _):
        a = jnp.angle(cs[0] + cs[2] * jnp.exp(1j * phi[0])) - jnp.angle(cs[1] + cs[3] * jnp.exp(1j * phi[0]))
        b = jnp.angle(cs[0] + cs[1] * jnp.exp(1j * a)) - jnp.angle(cs[2] + cs[3] * jnp.exp(1j * a))
        return jnp.array([b, a]), None

    start = jnp.array([jnp.angle(cs[0]) - jnp.angle(cs[2]), 0.0])
    phi = jax.lax.scan(sweep, start, None, length=30)[0]
    tr = c[0] + c[1] * jnp.exp(1j * phi[1]) + c[2] * jnp.exp(1j * phi[0]) + c[3] * jnp.exp(1j * (phi[0] + phi[1]))
    norm = jnp.sum(jnp.abs(m) ** 2)
    return 1 - (norm + jnp.abs(tr) ** 2) / (DIM * (DIM + 1)), 1 - norm / DIM


def _gaussian(t, t_g):
    """单位面积截断高斯 (σ = t_g/4) 与导数, 同 ``gates.gaussian``。"""
    from .gates import gaussian
    return gaussian(t, t_g, t_g / 4)


def _x_pulse(st, k, x, t_g, phase=0.0):
    """比特 k 的 DRAG 脉冲 → u(t)。幅度按 π/n₀₁ 归一, 导数系数按 1/α 归一。``phase`` = 载波初相。"""
    import jax.numpy as jnp

    amp = math.pi / st["n01"][k] * x["amp"]
    w = st["freq"][k] - TWO_PI * x["det"]

    def u(t):
        g, dg = _gaussian(t, t_g)
        return amp * (g * jnp.cos(w * t + phase) - x["beta"] / st["alpha"][k] * dg * jnp.sin(w * t + phase))
    return u


def _cnot_pulse(st, x, t_g):
    """控制线与目标线同频 (目标比特频率 − det) 的平顶脉冲, cos 斜坡长 ramp。幅度是各自比特 0–1 跃迁的 Rabi 频率
    (rad/ns), 目标线写成同相 / 正交两分量;
    phase 是两条线共同的载波相位, 等价于目标比特门前的虚 Z。"""
    import jax.numpy as jnp

    w = st["freq"][1] - TWO_PI * x["det"]
    ramp, (a0, a1) = x["ramp"], st["n01"]

    def u(t):
        s = jnp.minimum(jnp.minimum(t, t_g - t) / ramp, 1.0)
        env = (1 - jnp.cos(math.pi * s)) / 2
        denv = jnp.where(s < 1, math.pi / (2 * ramp) * jnp.sin(math.pi * s), 0.0) * jnp.sign(t_g / 2 - t)
        c, sn = jnp.cos(w * t + x["phase"]), jnp.sin(w * t + x["phase"])
        ctl = x["ctl"] / a0 * (env * c + x["drag"] * denv * sn)
        tgt = env / a1 * (x["tgt_i"] * c + x["tgt_q"] * sn)
        return ctl, tgt
    return u


def _targets():
    import numpy as np
    x, i = np.array([[0, 1], [1, 0.0]]), np.eye(2)
    return {"XI": np.kron(x, i), "IX": np.kron(i, x), "XX": np.kron(x, x),
            "CNOT": np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0.0]])}


def _gamma1(dev, st, coh, k):
    """1/T1 (1/ns) = 控制线、馈线与读出腔的衰减 (版图给出) + ω/Q_int (材料假设)。"""
    return dev["gamma1"][k] + st["freq"][k] / coh["Q_int"]


def _rate(dev, st, coh):
    """4 维平均门误差的退相干系数 (1/ns): d/(2(d+1))·Σ_k(1/T1 + 1/Tφ)。"""
    return DIM / (2 * (DIM + 1)) * sum(_gamma1(dev, st, coh, k) + 1.0 / coh["T_phi_ns"] for k in (0, 1))


def _layer_1q(dev, st, p, coh, spn):
    """单比特层: 同一套脉冲的 X⊗I / I⊗X / X⊗X。→ (总误差, {门: (相干误差, 泄漏)}, 退相干误差)。
    X⊗X 的误差含载波相对相位的一、二次谐波, 取三个等距相位平均正好消去。"""
    import jax
    import jax.numpy as jnp

    zero = lambda t: 0.0 * t
    tgt, steps = _targets(), int(round(spn * T_RANGE["t_x"][1]))

    def gate(name, on0, on1, phase=0.0):
        a = _x_pulse(st, 0, p["x"][0], p["t_x"]) if on0 else zero
        b = _x_pulse(st, 1, p["x"][1], p["t_x"], phase) if on1 else zero
        return _gate_error(_block(st, lambda t: (a(t), b(t)), p["t_x"], steps), tgt[name])

    both = jax.vmap(lambda ph: jnp.stack(gate("XX", 1, 1, ph)))(TWO_PI / 3 * jnp.arange(3)).mean(axis=0)
    out = {"XI": gate("XI", 1, 0), "IX": gate("IX", 0, 1), "XX": (both[0], both[1])}
    dec = _rate(dev, st, coh) * p["t_x"]
    return sum(v[0] for v in out.values()) / 3 + dec, out, dec


def _cnot(dev, st, p, coh, spn, t_max=T_RANGE["t_cnot"][1]):
    m, path = _propagate(st, _cnot_pulse(st, p["cnot"], p["t_cnot"]), p["t_cnot"], int(round(spn * t_max)), every=spn)
    out, dec = _gate_error(m, _targets()["CNOT"]), _decoherence(dev, st, coh, path, p["t_cnot"])
    return out[0] + dec, {"CNOT": out}, dec


# ------------------------------------------------------------------ 标定与优化

def _start(dev, levels, t_x, t_cnot, ramp=20.0):
    """脉冲初值。X: 一阶 DRAG。CNOT: 在缀饰基里解 2×2 线性方程, 使控制比特在 |0⟩ / |1⟩ 时目标比特分别转 0 / π。"""
    import numpy as np

    st = {k: np.asarray(v) if not isinstance(v, tuple) else [np.asarray(a) for a in v] for k, v in _static(dev, levels).items()}
    w, d = st["w"], st["d"]
    n0, n1 = (d.T @ (w * ln) @ w.T @ d for ln in st["lines"])
    a = np.array([[n0[0, 1], n1[0, 1]], [n0[2, 3], n1[2, 3]]])
    ctl, tgt = np.linalg.solve(a, [0.0, math.pi / (t_cnot - ramp)])
    xs = [{"amp": 1.0, "beta": 0.7, "det": 0.0} for _ in (0, 1)]
    return {"t_x": t_x, "t_cnot": t_cnot, "x": xs,
            "cnot": {"ctl": float(ctl * st["n01"][0]), "tgt_i": float(tgt * st["n01"][1]), "tgt_q": 0.0, "det": 0.0, "drag": 0.0, "phase": 0.0,
                     "ramp": ramp}}


_SCALE = {"amp": 0.03, "beta": 0.3, "det": 1e-3, "ctl": 0.01, "tgt_i": 1e-3, "tgt_q": 1e-3, "drag": 0.5, "phase": 0.1,
          "ramp": 5.0, "t_x": 3.0, "t_cnot": 20.0, "q": 0.07, "r": 5.0, "J": 5e-4}
_BOUNDS = {**T_RANGE, "amp": (0.5, 1.6), "beta": (-3, 5), "det": (-0.05, 0.05), "ctl": (-3.0, 3.0), "tgt_i": (-0.5, 0.5),
           "tgt_q": (-0.5, 0.5), "drag": (-5, 5), "phase": (-4, 4), "ramp": (5.0, 60.0)}


def _drive_bounds(max_drive_mhz):
    """驱动幅度上限 (Rabi 频率, MHz) → 参数边界: CNOT 两条线的平顶幅度, 以及 X 门的最短时长 (截断高斯的峰值 = π·1.869/t_g)。"""
    if max_drive_mhz is None:
        return {}
    w = TWO_PI * max_drive_mhz * 1e-3
    return {"ctl": (-w, w), "tgt_i": (-w, w), "tgt_q": (-w, w), "t_x": (min(math.pi * 1.869 / w, 39.0), T_RANGE["t_x"][1])}


def _minimize(loss, x0, bounds, maxiter, grad=False):
    """有界 L-BFGS, 目标取对数: ``x0`` 是嵌套 dict / list, 每个标量按所在键名取尺度与边界 (``bounds`` 优先, 可逐元素给)。
    ``grad=True`` 时 ``loss(x)`` 自己返回 (值, 同结构的梯度), 否则由 jax 求导。"""
    import jax
    import jax.numpy as jnp
    import numpy as np
    from scipy.optimize import minimize

    leaves, tree = jax.tree_util.tree_flatten_with_path(x0)
    key = [next(p.key for p in reversed(path) if hasattr(p, "key")) for path, _ in leaves]
    shape = [np.shape(v) for _, v in leaves]
    size = [int(np.prod(s)) for s in shape]
    scale = np.concatenate([np.full(n, _SCALE[k]) for k, n in zip(key, size)])
    lim = np.concatenate([np.stack([np.broadcast_to(v, n) for v in {**_BOUNDS, **bounds}[k]], 1) for k, n in zip(key, size)]).astype(float)
    cut = np.cumsum(size)[:-1]

    def unpack(y):
        return jax.tree_util.tree_unflatten(tree, [p.reshape(s) for p, s in zip(jnp.split(y * scale, cut), shape)])

    def given(y):
        v, g = loss(unpack(y))
        return math.log(v), np.concatenate([np.ravel(a) for a in jax.tree_util.tree_leaves(g)]) * scale / v

    fun = given if grad else jax.jit(jax.value_and_grad(lambda y: jnp.log(loss(unpack(y)))))
    y0 = np.concatenate([np.ravel(v) for _, v in leaves]).astype(float) / scale

    def f(y):
        v, g = fun(y)
        v, g = float(v), np.asarray(g, float)
        return (v, g) if np.isfinite(v) and np.isfinite(g).all() else (1e3, np.zeros_like(g))

    res = minimize(f, np.clip(y0, *(lim.T / scale)), jac=True, method="L-BFGS-B", bounds=lim / scale[:, None],
                   options={"maxiter": maxiter, "maxcor": 30, "ftol": 1e-9, "gtol": 1e-7})
    return jax.tree_util.tree_map(np.asarray, unpack(jnp.asarray(res.x))), float(np.exp(res.fun)), res


def calibrate(dev, coh, *, levels=5, spn=25, start=None, restarts=True, maxiter=150,
              max_drive_MHz=None) -> dict:
    """固定器件, 标定全部脉冲 (含门时长) → 误差分解 (含 ``pulses``)。单比特层与 CNOT 的参数互不相关, 分开优化。
    CNOT 的误差对门时长有多个局部极小: 没有 ``start`` 时从几个时长各走几十步, 取最好的继续; 有 ``start`` 时把它也列入起点
    (``restarts=False`` 则只从它出发)。"""
    import numpy as np

    _x64()
    st = _static(dev, levels)                              # 常量: 器件不动时只算一次
    if len(set(np.asarray(st["idx"]).tolist())) < 4:
        raise QuantumDslError("codesign: |11> and |02>-like states are too strongly mixed to label")

    lim = _drive_bounds(max_drive_MHz)

    def best(loss, starts):
        if start and not restarts:
            starts = starts[:1]
        trial = [_minimize(loss, x, lim, maxiter // 4)[:2] for x in starts]
        return _minimize(loss, min(trial, key=lambda r: r[1])[0], lim, maxiter)[0]

    def part(p, *keys):
        return {k: p[k] for k in keys}

    given = [start] if start else []
    x = best(lambda p: _layer_1q(dev, st, p, coh, spn)[0],
             [part(p, "x", "t_x") for p in given + [_start(dev, levels, t, 200.0) for t in (20.0, 30.0)]])
    c = best(lambda p: _cnot(dev, st, p, coh, spn)[0],
             [part(p, "cnot", "t_cnot") for p in given + [_start(dev, levels, 20.0, t) for t in (80.0, 120.0, 180.0, 280.0)]])
    return error_budget(dev, {**x, **c}, coh, levels=levels, spn=spn)


def error_budget(dev, pulses, coh, *, levels=5, spn=50) -> dict:
    """给定器件与脉冲, 前向算一遍误差分解 (不优化)。"""
    import jax
    import numpy as np

    _x64()

    def run(p):
        st = _static(dev, levels)
        return _layer_1q(dev, st, p, coh, spn), _cnot(dev, st, p, coh, spn), st["zz"], st["freq"], st["alpha"], st["n01"]

    (e1, g1, d1), (e2, g2, d2), zz, freq, alpha, n01 = jax.device_get(jax.jit(run)(pulses))
    return {"total": float(e1 + e2), "layer_1q": float(e1), "cnot": float(e2),
            "decoherence_1q": float(d1), "decoherence_cnot": float(d2),
            "gates": {k: {"error": float(v[0]), "leakage": float(v[1])} for k, v in {**g1, **g2}.items()},
            "t_x_ns": float(pulses["t_x"]), "t_cnot_ns": float(pulses["t_cnot"]), "zz_MHz": float(zz) / TWO_PI * 1e3,
            "freq_GHz": [float(f) / TWO_PI for f in freq], "alpha_MHz": [float(a) / TWO_PI * 1e3 for a in alpha],
            "n01": [float(n) for n in n01],
            "pulses": jax.tree_util.tree_map(lambda v: np.asarray(v).tolist(), pulses)}


UNUSABLE = 0.5                   # 标不出计算态的器件 (频率碰撞点上态混合过强) 按这个误差计入平均
PEAK = (-6.0, -3.0, -1.5, -0.7, 0.0, 0.7, 1.5, 3.0, 6.0)      # 双光子共振附近的加密取点 (MHz, 相对峰中心)


def _alpha(f0, r0):
    """控制比特的 |α₁| (GHz)。"""
    e, _, _ = _transmon(f0, r0, 5)
    return -(e[2] - 2 * e[1]) / TWO_PI


def _nodes(dev, sigma_mhz):
    """制造偏差的取点, 以频率差与 |α₁| 之比 q = (f₁ − f₂)/|α₁| 给出。σ = 0 时只有设计值一点。

    频率差服从标准差 s = √2σ 的正态分布。一组取点覆盖设计值 ±4s, 间距 s/2; 驱动在目标比特频率上, q = 1/2 时控制比特发生双光子共振
    f₀₂(1) = 2f₂, 误差峰半高全宽只有约 2 MHz, 在峰上另加 ``PEAK``。取点钉在 q 上而不是跟着设计值走, 否则优化会把窄峰藏进两个取点
    之间; 频率碰撞的位置都随 α₁ 缩放, 用 q 而不用频率差, 改变 α₁ 时各取点与碰撞的相对位置不变。"""
    import numpy as np

    a = float(_alpha(dev["f"][0], dev["r"][0]))
    q = (dev["f"][0] - dev["f"][1]) / a
    if not sigma_mhz:
        return np.array([q])
    s = math.sqrt(2) * sigma_mhz * 1e-3 / a
    return np.concatenate([q + s * np.arange(-8, 9) / 2, 0.5 + np.array(PEAK) * 1e-3 / a])


def _weights(d, centre, sigma_mhz):
    """取点 ``d`` (GHz, 不必有序) 对中心 ``centre``、标准差 √2σ 的正态分布的归一权重: 梯形格宽 × 密度。格宽不超过 0.6s (取点范围的外沿)。"""
    import jax.numpy as jnp

    if not sigma_mhz:
        return jnp.ones(len(d))
    s = math.sqrt(2) * sigma_mhz * 1e-3
    order = jnp.argsort(d)
    gap = jnp.minimum(jnp.diff(d[order]), 0.6 * s)
    cell = (jnp.append(gap, s / 2) + jnp.insert(gap, 0, s / 2)) / 2
    w = jnp.zeros(len(d)).at[order].set(cell) * jnp.exp(-0.5 * ((d - centre) / s) ** 2)
    return w / w.sum()


def _at(dev, d):
    """频率差为 ``d`` (GHz) 的同一器件。两个比特一起偏移对误差几乎没有影响 (< 0.1%), 所以只移目标比特。"""
    return {**dev, "f": [dev["f"][0], dev["f"][0] - d]}


def _task(args):                                                     # 进程池入口 (spawn)
    dev, coh, kw = args
    try:
        return calibrate(dev, coh, **kw)
    except QuantumDslError:
        return None


def _pin_one_core():
    """进程池初始化, 先于 jax 的 import 执行: 绑到一个核上, XLA 的线程池大小随之为 1 (否则 N 进程 × N 核的线程数会超系统上限)。"""
    import multiprocessing as mp
    import os

    if hasattr(os, "sched_setaffinity"):                              # 仅 Linux
        cpus = sorted(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {cpus[(mp.current_process()._identity[0] - 1) % len(cpus)]})


@contextlib.contextmanager
def _pool(workers):
    """→ run(fn, jobs): 进程池里的有序 map; ``workers=1`` 时就在本进程里跑。"""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor

    if workers <= 1:
        yield lambda fn, jobs: [fn(j) for j in jobs]
        return
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn"),      # jax 不能 fork
                             initializer=_pin_one_core) as ex:
        yield lambda fn, jobs: list(ex.map(fn, jobs))


def scan(devs, coh, *, workers=1, **kw) -> list:
    """一批器件各自标定 → [calibrate 结果 | None (标不出计算态)]。"""
    with _pool(min(workers, len(devs))) as run:
        return run(_task, [(d, coh, kw) for d in devs])


def scan_spread(dev, coh, sigma_mhz, **kw) -> list:
    """一个器件在全部制造偏差情形下各自重新标定 (流片后按实测频率重标) → [(频率差 GHz, calibrate 结果 | None)]。"""
    _x64()
    d = _nodes(dev, sigma_mhz) * float(_alpha(dev["f"][0], dev["r"][0]))
    return list(zip(d.tolist(), scan([_at(dev, x) for x in d.tolist()], coh, **kw)))


def mean_total(dev, rows, sigma_mhz) -> float:
    """``scan_spread`` 的结果 → 误差对制造偏差的平均。"""
    import numpy as np

    w = np.asarray(_weights(np.array([d for d, _ in rows]), dev["f"][0] - dev["f"][1], sigma_mhz))
    return float(sum(x * (UNUSABLE if b is None else b["total"]) for x, (_, b) in zip(w, rows)))


def _valleys(e, n=3) -> list:
    """误差图上的局部极小 (四邻域), 从低到高取前 n 个 → [(i, j)]。"""
    import numpy as np

    p = np.pad(e, 1, constant_values=math.inf)
    low = e <= np.minimum.reduce([p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]])
    return [np.unravel_index(i, e.shape) for i in sorted(np.flatnonzero(low), key=lambda i: e.flat[i])[:n]]


@functools.lru_cache(maxsize=None)
def _node_fun(levels, spn, t_max):
    """一个偏差情形的误差与梯度 (对频率差、E_J/E_C、J 与脉冲), 已编译。"""
    import jax

    def e(x, pu, fixed, coh):
        dv = {**_at(fixed, x["d"]), "r": x["r"], "J": x["J"]}
        st = _static(dv, levels)
        return _layer_1q(dv, st, pu, coh, spn)[0] + _cnot(dv, st, pu, coh, spn, t_max)[0]
    return jax.jit(jax.value_and_grad(e, (0, 1)))


def _node_task(args):
    import jax
    _x64()
    key, x, pu, fixed, coh = args
    v, g = _node_fun(*key)(x, pu, fixed, coh)
    return jax.device_get((v, g))


def _budget_task(args):
    dev, pu, coh, levels = args
    return error_budget(dev, pu, coh, levels=levels)


def optimize_device(dev, coh, rows, *, bounds, sigma_mhz=0.0, levels=5, spn=25, maxiter=250,
                    max_drive_MHz=None, workers=1) -> tuple[dict, float, list]:
    """器件参数 (目标比特频率 f[1], 两个 E_J/E_C, J) 与全部脉冲参数一起做梯度优化, 目标 = 单比特层 + CNOT 的总误差,
    对制造偏差取平均 (每个偏差情形有自己的一套脉冲, 即流片后重新标定)。``rows`` = 起点器件的 ``scan_spread`` 结果。
    控制比特频率固定 (误差几乎只依赖频率差)。频率差以 q = (f₁ − f₂)/|α₁| 为变量 (见 ``_nodes``), 一次最多移动一个标准差 (取点范围
    所限), 更远的由 ``_settle`` 重复调用。``bounds``: detuning (GHz)、r、J。
    → (新器件, 平均误差, 各情形 [(频率差, 误差分解 | None)])。"""
    import jax
    import jax.numpy as jnp
    import numpy as np

    _x64()
    f0, n = dev["f"][0], len(rows)
    q = _nodes(dev, sigma_mhz)
    live = [i for i, (_, b) in enumerate(rows) if b is not None]
    if not live:
        raise QuantumDslError("optimize_device: no start point has identifiable computational states")
    start = [rows[min(live, key=lambda k: abs(k - i))][1] for i in range(n)]                # 标不出的情形借相邻情形的脉冲占位
    t_max = [next(t for t in (100.0, 150.0, 200.0, 300.0, 400.0) if t >= min(1.25 * b["t_cnot_ns"], 400.0)) for b in start]
    fixed = {"f": [f0, 0.0], "xi": dev["xi"], "gamma1": dev["gamma1"]}

    def nodes(x):
        a = _alpha(f0, x["r"][0])
        return a * (jnp.asarray(q) if sigma_mhz else x["q"] + jnp.zeros(1)), a * x["q"]      # 各取点与设计值的频率差

    def outer(x, v, g, x0):
        """Σ w_i·E_i: 各情形的误差在当前点线性化, 于是对器件参数的梯度 (含权重与取点位置的变化) 是准确的。"""
        d, centre = nodes(x)
        w = _weights(d, centre, sigma_mhz)
        lin = v + g["d"] * (d - jax.lax.stop_gradient(d)) + g["J"] * (x["J"] - x0["J"]) + sum(
            g["r"][k] * (x["r"][k] - x0["r"][k]) for k in (0, 1))
        return jnp.dot(w, lin), w
    outer = jax.jit(jax.value_and_grad(outer, has_aux=True))
    pick = lambda tree, i: jax.tree_util.tree_map(lambda v: np.asarray(v)[i], tree)

    with _pool(min(workers, len(live))) as run:
        def loss(p):
            x = p["dev"]
            d = np.asarray(nodes(x)[0])
            got = dict(zip(live, run(_node_task, [((levels, spn, t_max[i]), {"d": d[i], "r": x["r"], "J": x["J"]}, pick(p["pulses"], i),
                                                   fixed, coh) for i in live])))
            dead = (UNUSABLE, jax.tree_util.tree_map(np.zeros_like, got[live[0]][1]))
            got = [got.get(i, dead) for i in range(n)]
            stack = jax.tree_util.tree_map(lambda *v: np.array(v), *[(v, *g) for v, g in got])
            (v, w), gx = outer(x, stack[0], stack[1], x)
            return float(v), {"dev": gx, "pulses": jax.tree_util.tree_map(lambda a: np.asarray(w) * a, stack[2])}

        a0, top = float(_alpha(f0, dev["r"][0])), float(_alpha(f0, bounds["r"][0]))           # top = 允许范围内最大的 |α₁|
        x0 = {"dev": {"q": (f0 - dev["f"][1]) / a0, "r": list(dev["r"]), "J": dev["J"]},
              "pulses": jax.tree_util.tree_map(lambda *v: np.array(v, float), *[b["pulses"] for b in start])}
        s = math.sqrt(2) * sigma_mhz * 1e-3 / a0 or math.inf
        lim = {**_drive_bounds(max_drive_MHz), "r": bounds["r"], "J": bounds["J"], "t_cnot": (T_RANGE["t_cnot"][0], np.array(t_max)),
               "q": (max(bounds["detuning"][0] / top, x0["dev"]["q"] - s), min(bounds["detuning"][1] / top, x0["dev"]["q"] + s))}
        x, mean, _ = _minimize(loss, x0, lim, maxiter, grad=True)
        d, centre = nodes(x["dev"])
        new = {**dev, "f": [f0, f0 - float(centre)], "r": [float(v) for v in x["dev"]["r"]], "J": float(x["dev"]["J"])}
        d = np.asarray(d).tolist()
        got = dict(zip(live, run(_budget_task, [(_at(new, d[i]), jax.tree_util.tree_map(float, pick(x["pulses"], i)), coh, levels)
                                                for i in live])))
    return new, mean, [(d[i], got.get(i)) for i in range(n)]


def _settle(dev, rows, coh, *, sigma_mhz, tol, **kw) -> tuple[dict, float, list]:
    """反复 ``optimize_device``, 每次以新器件为中心重新取点, 直到改善小于 ``tol`` (至多 4 次)。返回同 ``optimize_device``。"""
    best = None
    for _ in range(4):
        got = optimize_device(dev, coh, rows, sigma_mhz=sigma_mhz, **kw)
        if best and got[1] > (1 - tol) * best[1]:
            return min(best, got, key=lambda t: t[1])
        best, dev = got, got[0]
        rows = scan_spread(dev, coh, sigma_mhz, workers=kw.get("workers", 1), max_drive_MHz=kw.get("max_drive_MHz"))
    return best


# ------------------------------------------------------------------ 闭环

def design_targets(dev) -> dict:
    """器件参数 → 版图的设计指标 (``targets:`` 的字段): 精确 f01 与非谐性, 以及 g = ½β√(f01_a·f01_b) (近似 f01, 同 circuit_model)。"""
    import numpy as np

    _x64()
    f, al, ec = [], [], []
    for k in (0, 1):
        e, _, c = (np.asarray(v) for v in _transmon(dev["f"][k], dev["r"][k], 5))
        al.append(float(e[2] - 2 * e[1]) / TWO_PI * 1e3)
        ec.append(float(c))
        f.append(ec[k] * (math.sqrt(8 * dev["r"][k]) - 1))
    g = 0.5 * abs(dev["J"]) / (8 * math.sqrt(ec[0] * ec[1])) * math.sqrt(f[0] * f[1]) * 1e3
    return {"f01_exact_GHz": list(dev["f"]), "anharmonicity_exact_MHz": al, "g_MHz": g}


def codesign(meta, out_dir, workers: int = 1, resume: bool = False) -> dict:
    """meta (须有 ``layout`` / ``targets`` / ``tune`` / ``codesign``) → 迭代到门误差不再改善。

    产物: ``out/round_<k>/`` = 每轮 ``tune`` 的全部产物 + ``gates.yaml`` (标定后的误差分解与脉冲); ``out/scan.yaml`` = 首轮的
    (频率差, J) 误差图; ``out/codesign.yaml`` = 逐轮指标、预计误差与版图实现后的误差。返回 ``out/codesign.yaml`` 的内容。
    ``workers`` = 粗扫用的进程数; ``resume=True`` 时已有 ``tune.yaml`` 的轮次不重跑 FEM (中断后续跑, 调用方保证输入没变)。"""
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    import numpy as np
    import yaml

    from .meta import Meta, load_meta
    from .tune import tune

    m = meta if isinstance(meta, Meta) else load_meta(meta)
    if not m.codesign or not m.tune:
        raise QuantumDslError(f"codesign: {m.path} needs both codesign: and tune: blocks")
    c = m.codesign
    names, coh, sig = [c["control"], c["target"]], c["coherence"], c["sigma_f_MHz"]
    drive = c["max_drive_MHz"]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    dump = lambda name, doc: (out / name).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    log: dict = {"source": str(m.path), "rounds": []}
    path, predicted = m.path, None
    for k in range(c["max_rounds"]):
        rd = out / f"round_{k}"
        if resume and (rd / "tune.yaml").exists():
            t = yaml.safe_load((rd / "tune.yaml").read_text(encoding="utf-8"))
            r = {"converged": t["converged"], "iterations": t["iterations"], "results": rd / "results.yaml",
                 "meta": rd / path.name}
        else:
            r = tune(path, rd)
        ham = yaml.safe_load(Path(r["results"]).read_text(encoding="utf-8"))["hamiltonian"]
        dev = device_from_results(ham, *names, c["lines"])
        par = {"workers": workers, "max_drive_MHz": drive}
        rows = scan_spread(dev, coh, sig, **par)
        nominal = _task((dev, coh, {"max_drive_MHz": drive}))
        if nominal is None:
            raise QuantumDslError("codesign: the tuned device has no identifiable two-qubit computational states")
        dump(f"round_{k}/gates.yaml", {"device": dev, "nominal": nominal, "spread": [
            {"detuning_MHz": d * 1e3, "budget": b} for d, b in rows]})
        rec = {"round": k, "targets": design_targets(dev), "fem_runs": r["iterations"], "tune_converged": r["converged"],
               "predicted": predicted, "realized": mean_total(dev, rows, sig), "nominal": nominal["total"]}
        log["rounds"].append(rec)
        dump("codesign.yaml", log)

        lo, hi = c["detuning_MHz"]
        bounds = {"detuning": (lo * 1e-3, hi * 1e-3), "r": tuple(c["EJ_over_EC"]),
                  "J": tuple(v * 1e-3 for v in c["J_MHz"])}
        starts = [(dev, rows)]
        if k == 0:                                         # 首轮先在 (频率差, J) 平面上粗扫: 误差图有多个被频率碰撞隔开的谷
            ds, js = (np.linspace(*v, n) for v, n in zip((c["detuning_MHz"], c["J_MHz"]), c["grid"]))
            at = np.concatenate([ds, float(_alpha(dev["f"][0], dev["r"][0])) * 500 + np.array(PEAK)]) if sig else ds
            grid = [{**_at(dev, d * 1e-3), "J": j * 1e-3} for d in at.tolist() for j in js.tolist()]
            res = scan(grid, coh, **par)
            raw = np.array([UNUSABLE if b is None else b["total"] for b in res]).reshape(len(at), len(js))
            e = np.stack([np.asarray(_weights(at * 1e-3, d * 1e-3, sig)) @ raw for d in ds]) if sig else raw      # 每个设计点对制造偏差的平均
            dump("scan.yaml", {"detuning_MHz": ds.tolist(), "J_MHz": js.tolist(), "mean": e.tolist(), "points": [
                {"detuning_MHz": float(at[i // len(js)]), "J_MHz": float(js[i % len(js)]),
                 **({} if b is None else {q: b[q] for q in ("total", "layer_1q", "cnot", "zz_MHz", "t_x_ns", "t_cnot_ns")})}
                for i, b in enumerate(res)]})
            low = [{**_at(dev, float(ds[i]) * 1e-3), "J": float(js[j]) * 1e-3} for i, j in _valleys(e)]
            starts = [(d, scan_spread(d, coh, sig, **par)) for d in low]
        kw = {"bounds": bounds, "sigma_mhz": sig, "max_drive_MHz": drive, "tol": c["tol"], "workers": max(1, workers // len(starts))}
        with ThreadPoolExecutor(len(starts) if workers > 1 else 1) as ex:              # 各候选谷同时优化, 重活在各自的进程池里
            tried = list(ex.map(lambda t: _settle(*t, coh, **kw), starts))
        new, predicted, _ = min(tried, key=lambda t: t[1])
        if k == 0:
            dump("valleys.yaml", [{"targets": design_targets(d), "mean": v, "device": d, "budget": [
                {"detuning_MHz": x * 1e3, "budget": b} for x, b in rows_]} for d, v, rows_ in tried])
        rec["next_predicted"], rec["next_targets"] = predicted, design_targets(new)
        dump("codesign.yaml", log)
        if predicted > (1 - c["tol"]) * rec["realized"]:
            log["converged"] = True
            break
        path = _retarget(r["meta"], names, rec["next_targets"], rd / f"target_{k + 1}.meta.yaml")
    log.setdefault("converged", False)
    dump("codesign.yaml", log)
    return log


def _retarget(meta_path, names, want, dst):
    """把新指标写进上一轮终版 meta 的副本 (版图从上一轮的结果出发)。读出与控制线的指标不动。"""
    import yaml

    doc = yaml.safe_load(meta_path.read_text(encoding="utf-8"))
    for i, n in enumerate(names):
        q = doc["targets"]["qubits"][n]
        q["f01_exact_GHz"], q["anharmonicity_exact_MHz"] = want["f01_exact_GHz"][i], want["anharmonicity_exact_MHz"][i]
    pair = next(p for p in doc["targets"]["couplings"] if set(p["pair"]) == set(names))
    pair["g_MHz"] = want["g_MHz"]
    dst.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return dst
