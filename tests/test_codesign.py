# -*- coding: utf-8 -*-
"""两比特门误差与器件参数联合优化 (docs/SPEC.md「门误差闭环」, physics §15.4)。需要 .[gates]。"""
import math

import numpy as np
import pytest

pytest.importorskip("jax")
pytest.importorskip("supergrad")                      # gates.gaussian 之外不依赖它, 但 .[gates] 是一起装的

from quantum_dsl import load_meta  # noqa: E402
from quantum_dsl.circuit_model import ELEM_CHARGE, H_PLANCK, solve_circuit_model, transmon_levels_hz  # noqa: E402
from quantum_dsl.errors import QuantumDslError  # noqa: E402
import importlib  # noqa: E402
from pathlib import Path  # noqa: E402

import yaml  # noqa: E402

EXAMPLE = Path(__file__).parents[1] / "examples" / "xmon_pair_xy.meta.yaml"
C = importlib.import_module("quantum_dsl.codesign")
TWO_PI = 2 * math.pi
COH = {"Q_int": 3e6, "T_phi_ns": 2e5}
DEV = {"f": [4.8, 4.69], "r": [55.0, 62.0], "J": 0.0045, "xi": [[0, 0.1], [0.12, 0]], "gamma1": [4e-6, 4e-6]}
PULSES = {"t_x": 24.0, "t_cnot": 90.0,
          "x": [{"amp": 1.01, "beta": 0.6, "det": 1e-3}, {"amp": 0.99, "beta": 1.2, "det": 2e-3}],
          "cnot": {"ctl": 0.3, "tgt_i": -0.02, "tgt_q": 0.004, "det": -5e-4, "drag": 0.8, "phase": 0.1, "ramp": 22.0}}


@pytest.fixture(scope="module")
def static():
    return C._static(DEV, 4)


def test_transmon_table_matches_charge_basis():
    for f, r in ((4.8, 25.0), (4.7, 62.3), (5.1, 150.0)):
        e, _, ec = (np.asarray(v) for v in C._transmon(f, r, 5))
        f01, f12 = transmon_levels_hz(ec * 1e9 * H_PLANCK, r * ec * 1e9 * H_PLANCK)
        assert f01 / 1e9 == pytest.approx(f, rel=1e-9)
        assert (e[2] - e[1]) / TWO_PI == pytest.approx(f12 / 1e9, rel=1e-9)


def test_propagator_matches_independent_integrator(static):
    """kick 分裂 (每步一次常矩阵 + 对角相位) 对 DOP853 直接积分 H(t) (dense, 缀饰基之外的独立写法)。"""
    from scipy.integrate import solve_ivp

    st, t_g = static, PULSES["t_cnot"]
    u = C._cnot_pulse(st, PULSES["cnot"], t_g)
    w = np.asarray(st["w"])
    h0 = np.asarray(st["h0"])
    l0, l1 = (w @ np.diag(np.asarray(x)) @ w.T for x in st["lines"])
    d = np.asarray(st["d"]).astype(complex)
    jit = __import__("jax").jit(u)

    def rhs(t, y):
        a, b = (float(v) for v in jit(t))
        return (-1j * (h0 + a * l0 + b * l1) @ y.reshape(d.shape)).ravel()

    sol = solve_ivp(rhs, (0, t_g), d.ravel(), method="DOP853", rtol=1e-9, atol=1e-11)
    ref = d.T @ sol.y[:, -1].reshape(d.shape)
    for spn, tol in ((25, 3e-3), (100, 2e-4)):                  # 二阶收敛; 只去掉一个整体相位
        m = np.asarray(C._block(st, u, t_g, int(spn * t_g)))
        m = m * np.exp(-1j * np.angle(np.vdot(ref, m)))
        assert np.abs(m - ref).max() < tol


def test_gradient_matches_finite_difference():
    """器件参数与脉冲参数的梯度都对得上差分 (含经能谱、矩阵元与缀饰态的依赖)。"""
    import jax

    def loss(p):
        dv = {**DEV, "f": [4.8, p["f"]], "J": p["J"], "r": [p["r"], 62.0]}
        st = C._static(dv, 4)
        pu = {**PULSES, "t_cnot": p["t"], "cnot": {**PULSES["cnot"], "ctl": p["ctl"]}}
        return C._cnot(dv, st, pu, COH, 10)[0] + C._layer_1q(dv, st, pu, COH, 10)[0]

    x = {"f": 4.69, "J": 0.0045, "r": 55.0, "t": 90.0, "ctl": 0.3}
    f = jax.jit(loss)
    g = jax.grad(loss)(x)
    for k, h in (("f", 1e-6), ("J", 1e-7), ("r", 1e-4), ("t", 1e-4), ("ctl", 1e-6)):
        fd = (float(f({**x, k: x[k] + h})) - float(f({**x, k: x[k] - h}))) / (2 * h)
        assert float(g[k]) == pytest.approx(fd, rel=2e-3), k


def test_decoherence_coefficient_matches_lindblad():
    """d/(2(d+1))·T·Σ(1/T1 + 1/Tφ) 对 Lindblad 主方程空转的平均门误差 (一阶, Abad 2022 式 12)。"""
    from scipy.linalg import expm

    t, t1, tphi = 0.1, (90.0, 70.0), (200.0, 150.0)          # µs
    sm, sz, i2 = np.array([[0, 1], [0, 0.0]]), np.diag([1.0, -1.0]), np.eye(2)
    ops = []
    for k in (0, 1):
        for a, rate in ((sm, 1 / t1[k]), (sz, 1 / (2 * tphi[k]))):      # 1/T2 = 1/(2T1) + 1/Tφ
            ops.append(math.sqrt(rate) * (np.kron(a, i2) if k == 0 else np.kron(i2, a)))
    eye = np.eye(4)
    liou = sum(np.kron(a, a.conj()) - 0.5 * (np.kron(a.T @ a, eye) + np.kron(eye, (a.T @ a).T)) for a in ops)
    f_pro = np.trace(expm(t * liou)).real / 16
    want = 0.4 * t * sum(1 / t1[k] + 1 / tphi[k] for k in (0, 1))
    assert 1 - (4 * f_pro + 1) / 5 == pytest.approx(want, rel=5e-3)


def test_gate_error_virtual_z(static):
    """门后虚 Z 被完全吸收, 其他误差不被吸收。"""
    import jax.numpy as jnp

    tgt = C._targets()["CNOT"]
    z = np.kron(np.diag([1, np.exp(0.7j)]), np.diag([1, np.exp(-1.9j)]))
    assert abs(float(C._gate_error(jnp.asarray(z @ tgt), tgt)[0])) < 1e-12
    zz = np.diag([1, 1, 1, np.exp(0.2j)])                   # 条件相位: 4·sin²(0.05)·... > 0
    assert float(C._gate_error(jnp.asarray(zz @ tgt), tgt)[0]) == pytest.approx(0.2 ** 2 / 20, rel=2e-2)


def test_resonator_modes():
    """读出腔进模型: 耦合置零时与两模模型逐位一致; 打开后比特频率的 Lamb 位移 ≈ −g²/Δ − g²/Σ。"""
    n_zpf, j = 1.9, 0.02
    off = np.zeros((3, 3)).tolist()
    res = {"f": [7.2], "n_zpf": [n_zpf], "levels": 3, "J": off, "x": [[0.0, 0.0]]}
    a, b = C._static(DEV, 4), C._static({**DEV, "res": res}, 4)
    assert np.allclose(a["e"], b["e"], atol=1e-9)
    on = [[0, 0, j], [0, 0, 0], [j, 0, 0]]
    c = C._static({**DEV, "res": {**res, "J": on}}, 4)
    g = j * n_zpf * float(a["n01"][0])
    n12 = float(C._transmon(4.8, 55.0, 4)[1][1, 2]) * j * n_zpf
    al = float(a["alpha"][0]) / TWO_PI
    want = -g * g / (7.2 - 4.8) + g * g / (7.2 + 4.8) - n12 ** 2 / (7.2 + 4.8 + al)      # |1,0⟩ 下移, |0,0⟩ 与 |2,1⟩ 的反旋转项
    assert (float(c["freq"][0]) - float(a["freq"][0])) / TWO_PI == pytest.approx(want, rel=2e-2)


def test_device_from_results_signs():
    """J 与串扰来自同一张电容矩阵: 接地岛全为正; J = 4e²[C⁻¹]₁₂/h; η 的比值扣掉经 J 的静电传递后是线的直接互容。"""
    lab = ["Q1", "Q2", "X1", "X2"]
    c = np.array([[90, -0.3, -0.09, -0.012], [-0.3, 92, -0.015, -0.08], [-0.09, -0.015, 200, 0], [-0.012, -0.08, 0, 200.0]])
    r = solve_circuit_model(lab, c.tolist(), [{"name": q, "islands": [q], "E_J": 13e9 * H_PLANCK} for q in ("Q1", "Q2")],
                            ports=[{"name": "x1", "net": "X1", "R": 50.0}, {"name": "x2", "net": "X2", "R": 50.0}])
    from dataclasses import asdict
    ham = {"qubits": [asdict(q) for q in r.qubits], "network": r.network}
    d = C.device_from_results(ham, "Q1", "Q2", ["x1", "x2"])
    ci = np.linalg.inv(c[:2, :2] * 1e-15)
    assert d["J"] == pytest.approx(4 * ELEM_CHARGE ** 2 * ci[0, 1] / H_PLANCK / 1e9, rel=1e-9)
    assert d["xi"][1][0] == pytest.approx(0.015 / 0.09 * 90 / 92, rel=5e-3)
    with pytest.raises(QuantumDslError):
        C.device_from_results(ham, "Q1", "Q2", ["x1", "nope"])
    # 加一条读出腔: 主模型把腔节点接地, η 与 J 只由比特块的逆给出; J < 0 (n₂ 反号) 的器件被翻成 J > 0, J·η₁η₂ 不变
    c5 = np.zeros((5, 5))
    c5[:4, :4] = c
    c5[4, 4], c5[0, 4], c5[4, 0], c5[2, 4], c5[4, 2] = 1400, -5, -5, -0.7, -0.7
    r = solve_circuit_model(lab + ["R"], c5.tolist(), [{"name": q, "islands": [q], "E_J": 13e9 * H_PLANCK} for q in ("Q1", "Q2")],
                            resonators=[{"name": "R", "net": "R", "f_r": 7.2e9, "Z0": 51.0, "mode": "half_wave"}],
                            ports=[{"name": "x1", "net": "X1", "R": 50.0}, {"name": "x2", "net": "X2", "R": 50.0}])
    ham = {"qubits": [asdict(q) for q in r.qubits], "network": r.network, "readout": [], "resonators": [asdict(x) for x in r.resonators]}
    d = C.device_from_results(ham, "Q1", "Q2", ["x1", "x2"])
    assert np.allclose(d["eta"], np.linalg.inv(c[:2, :2]) @ -c[:2, 2:], rtol=1e-9)
    assert C.device_from_results(ham, "Q1", "Q2", ["x1", "x2"], resonators=True)["eta"][0][0] > 1.02 * d["eta"][0][0]
    sign = np.diag([1, -1, 1.0])
    ham["network"] = {**r.network, "inverse_cap_per_fF": (sign @ np.array(r.network["inverse_cap_per_fF"]) @ sign).tolist(),
                      "eta": (sign @ np.array(r.network["eta"])).tolist()}
    f = C.device_from_results(ham, "Q1", "Q2", ["x1", "x2"])
    assert f["J"] == pytest.approx(d["J"]) and np.allclose(f["xi"], d["xi"]) and np.allclose(f["eta"], d["eta"])


def test_calibration_respects_drive_limit():
    """幅度上限生效, 标定确实降低误差, 而且相干误差落到退相干之下。"""
    st = C._start({k: v for k, v in DEV.items()}, 4, 24.0, 100.0)
    before = C.error_budget(DEV, st, COH, levels=4, spn=10)
    b = C.calibrate(DEV, COH, levels=4, spn=10, start=st, restarts=False, maxiter=40, max_drive_MHz=50)
    assert abs(b["pulses"]["cnot"]["ctl"]) <= TWO_PI * 0.05 * (1 + 1e-9)
    assert b["t_x_ns"] >= math.pi * 1.868 / (TWO_PI * 0.05)
    assert b["total"] < 0.5 * before["total"]
    assert b["gates"]["CNOT"]["error"] < b["decoherence_cnot"]


def test_decoherence_follows_population_outside_qubit_space():
    """CNOT 的退相干积分对完整主方程 (Strang 分裂, 稠密超算符)。控制比特在平顶期有约 10% 在 |2⟩, 常数公式会少算。"""
    from scipy.linalg import expm

    lv, t_g, steps = 3, 90.0, 3000
    dev = {**DEV, "f": [4.8, 4.62], "r": [50.0, 56.0]}
    st = C._static(dev, lv)
    u = C._cnot_pulse(st, {**PULSES["cnot"], "ctl": 0.377}, t_g)
    m, path = C._propagate(st, u, t_g, steps, every=20)
    got = float(C._decoherence(dev, st, COH, path, t_g))
    assert got > 1.02 * float(C._rate(dev, st, COH)) * t_g
    idle = jnp_tile(st)
    assert float(C._decoherence(dev, st, COH, idle, t_g)) == pytest.approx(float(C._rate(dev, st, COH)) * t_g, rel=5e-3)

    w, h0, d = (np.asarray(st[k]) for k in ("w", "h0", "d"))
    n, eye, dt = lv * lv, np.eye(lv * lv), t_g / steps
    scale = 10.0                                             # 放大衰减率, 差值才不被相干误差的舍入淹没; 仍在一阶区
    rates = [r for k in (0, 1) for r in (float(C._gamma1(dev, st, COH, k)), 1 / COH["T_phi_ns"])]
    half, full = expm(-0.5j * dt * h0), w.T @ expm(-1j * dt * h0) @ w
    diss = np.zeros((n * n, n * n))
    for g, op in zip(rates, st["jumps"]):
        op = np.asarray(op)
        ld = op.T @ op
        diss = diss + scale * g * (np.kron(op, op) - 0.5 * (np.kron(ld, eye) + np.kron(eye, ld)))
    relax = expm(dt * diss)
    drv = __import__("jax").vmap(u)((np.arange(steps) + 0.5) * dt)
    phase = np.exp(-1j * dt * (np.outer(drv[0], st["lines"][0]) + np.outer(drv[1], st["lines"][1])))
    target = half.conj().T @ w @ (w.T @ half @ d @ np.asarray(m))      # 以相干结果为参照, 只看退相干带来的差

    def fidelity(with_noise):
        a = w.T @ half @ d
        rho = np.einsum("ai,bj->ijab", a, a.conj())
        for k in range(steps):
            rho = phase[k][:, None] * rho * phase[k].conj()
            if with_noise:
                rho = (rho.reshape(16, -1) @ relax.T).reshape(4, 4, n, n)
            rho = full @ rho @ full.conj().T
        b = w.T @ half.conj().T
        rho = (w.T @ expm(0.5j * dt * h0) @ w) @ rho @ (w.T @ expm(0.5j * dt * h0) @ w).conj().T
        v = w.T @ d @ np.asarray(m)
        pro = np.einsum("ai,ijab,bj->", v.conj(), rho, v).real / 16
        stay = np.einsum("aj,iiab,bj->", (w.T @ d).conj(), rho, w.T @ d).real / 4
        return (4 * pro + stay) / 5
    assert (fidelity(False) - fidelity(True)) / scale == pytest.approx(got, rel=0.03)


def jnp_tile(st):
    """计算态原地不动的「路径」。"""
    import jax.numpy as jnp
    return jnp.tile((st["w"].T @ st["d"]).astype(complex), (3, 1, 1))


def test_both_x_error_is_phase_average(static):
    """X⊗X 的误差随两路载波相对相位变 (串扰与本比特驱动相干叠加); 三点平均等于细分平均。"""
    import jax.numpy as jnp
    p, st = {**PULSES, "t_x": 30.0}, static
    e = []
    for ph in np.arange(12) * TWO_PI / 12:
        a, b = C._x_pulse(st, 0, p["x"][0], 30.0), C._x_pulse(st, 1, p["x"][1], 30.0, float(ph))
        e.append(float(C._gate_error(C._block(st, lambda t: (a(t), b(t)), 30.0, 800), C._targets()["XX"])[0]))
    got = float(C._layer_1q(DEV, st, p, COH, 20)[1]["XX"][0])
    assert max(e) - min(e) > 1e-5 and got == pytest.approx(np.mean(e), rel=0.01)


def test_spread_average_sees_narrow_collisions():
    """制造偏差的平均: 双光子共振的峰只有约 2 MHz 宽, 设计中心在哪里都要算得到 (取点跟着设计值走时, 峰会藏进两点之间)。"""
    s = 14.0 * math.sqrt(2)
    a = float(C._alpha(DEV["f"][0], DEV["r"][0])) * 1e3
    dc = a / 2                                               # f₀₂(1) = 2f₂ ⇔ f₁ − f₂ = −α₁/2
    assert a == pytest.approx(-C.design_targets(DEV)["anharmonicity_exact_MHz"][0], rel=1e-6)
    err = lambda d: 0.002 + 1e-7 * (d - 190) ** 2 + 0.06 / (1 + ((d - dc) / 1.0) ** 2)
    x = np.linspace(0, 400, 80001)
    d = C._nodes({**DEV, "f": [4.8, 4.8 - 0.18]}, 14.0) * a
    for centre in np.arange(180 - s, 180 + s, 2.3):
        g = np.exp(-0.5 * ((x - centre) / s) ** 2)
        w = np.asarray(C._weights(d * 1e-3, centre * 1e-3, 14.0))
        assert w.sum() == pytest.approx(1) and w @ err(d) == pytest.approx((g * err(x)).sum() / g.sum(), rel=0.06)
    assert C._nodes(DEV, 0) * a == pytest.approx([110.0])     # σ = 0: 只有设计值


def test_optimize_device_gradient_and_descent():
    """对制造偏差平均的目标: 外层拼出的梯度对得上差分 (含权重与随共振移动的取点), 走几步误差下降。"""
    kw = {"levels": 4, "spn": 8}
    dev = {**DEV, "f": [4.8, 4.64]}
    b = C.error_budget(dev, {**PULSES, "t_cnot": 100.0}, COH, **kw)
    d = C._nodes(dev, 6.0) * float(C._alpha(4.8, 55.0))
    rows = [(float(x), b) for x in d]
    rows[3] = (rows[3][0], None)                             # 标不出计算态的情形按 UNUSABLE 计, 不中断
    bounds = {"detuning": (0.01, 0.3), "r": (50.0, 100.0), "J": (1e-3, 8e-3)}
    seen = {}
    real = C._minimize

    def spy(loss, x0, lim, maxiter, grad=False):
        seen.update(loss=loss, x0=x0)
        v, g = loss(x0)
        for path, h in ((("dev", "q"), 1e-5), (("dev", "J"), 1e-7), (("dev", "r", 0), 1e-4)):
            def at(dx):
                import copy
                x = copy.deepcopy(x0)
                node = x
                for k in path[:-1]:
                    node = node[k]
                node[path[-1]] += dx
                return loss(x)[0]
            want, got = (at(h) - at(-h)) / (2 * h), g
            for k in path:
                got = got[k]
            assert float(got) == pytest.approx(want, rel=1e-2), path
        return real(loss, x0, lim, maxiter, grad)
    C._minimize, keep = spy, C._minimize
    try:
        new, mean, out = C.optimize_device(dev, COH, rows, bounds=bounds, sigma_mhz=6.0, maxiter=4, **kw)
    finally:
        C._minimize = keep
    assert mean < seen["loss"](seen["x0"])[0] and len(out) == len(rows) and out[3][1] is None
    assert bounds["detuning"][0] < new["f"][0] - new["f"][1] < bounds["detuning"][1]


def test_valleys_are_local_minima():
    e = np.array([[3, 1, 4], [2, 5, 9], [1.5, 6, 0.5]])
    assert [e[i] for i in C._valleys(e)] == [0.5, 1, 1.5]


def test_design_targets_round_trip():
    """器件参数 → 设计指标里的 g 与 circuit_model 同一口径。"""
    t = C.design_targets(DEV)
    assert t["f01_exact_GHz"] == DEV["f"] and -290 < t["anharmonicity_exact_MHz"][0] < -260
    ec = [float(C._transmon(DEV["f"][k], DEV["r"][k], 5)[2]) for k in (0, 1)]
    beta = DEV["J"] / (8 * math.sqrt(ec[0] * ec[1]))
    f = [ec[k] * (math.sqrt(8 * DEV["r"][k]) - 1) for k in (0, 1)]
    assert t["g_MHz"] == pytest.approx(500 * beta * math.sqrt(f[0] * f[1]), rel=1e-9)


def test_meta_codesign_block(tmp_path):
    m = load_meta(EXAMPLE)
    assert m.codesign["coherence"] == {"Q_int": 3e6, "T_phi_ns": pytest.approx(2e5)} and m.codesign["max_drive_MHz"] == 60
    doc = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    doc["layout"] = str(EXAMPLE.parent / doc["layout"])
    for edit in (lambda d: d["codesign"].pop("max_drive_MHz"), lambda d: d["codesign"].update(J_MHz=[8, 1]),
                 lambda d: d["codesign"].update(coherence={"Q_int": 3e6}), lambda d: d["codesign"].update(oops=1),
                 lambda d: d["targets"].pop("couplings") and d["tune"]["knobs"].pop(10)):
        bad = yaml.safe_load(yaml.safe_dump(doc))
        edit(bad)
        (tmp_path / "bad.meta.yaml").write_text(yaml.safe_dump(bad), encoding="utf-8")
        with pytest.raises(QuantumDslError):
            load_meta(tmp_path / "bad.meta.yaml")


def test_retarget_rewrites_only_design_targets(tmp_path):
    want = {"f01_exact_GHz": [4.8, 4.7], "anharmonicity_exact_MHz": [-290.0, -255.0], "g_MHz": 5.0}
    dst = C._retarget(EXAMPLE, ["Q1", "Q2"], want, tmp_path / "x.yaml")
    a, b = (yaml.safe_load(Path(p).read_text(encoding="utf-8")) for p in (EXAMPLE, dst))
    assert b["targets"]["qubits"]["Q2"]["f01_exact_GHz"] == 4.7 and b["targets"]["couplings"][0]["g_MHz"] == 5.0
    assert b["targets"]["qubits"]["Q1"]["T1_port_us"] == a["targets"]["qubits"]["Q1"]["T1_port_us"]
    assert {k: v for k, v in a.items() if k != "targets"} == {k: v for k, v in b.items() if k != "targets"}


def test_dense_average_escapes_bad_calibrations(monkeypatch):
    """codesign_check 的密网格: 有些点单独标定时停在差得多的 CNOT 极小里, 用邻近取点的脉冲重标后要能出来; 单比特层不受影响。"""
    monkeypatch.syspath_prepend(str(EXAMPLE.parents[1] / "tools"))
    K = importlib.import_module("codesign_check")

    def budget(dev, p, coh=None, spn=25):
        return {"layer_1q": p["t_x"], "cnot": p["t_cnot"], "total": p["t_x"] + p["t_cnot"], "t_cnot_ns": p["t_cnot"], "pulses": p}

    def calibrate(dev, coh, start=None, restarts=True, **kw):
        d = (dev["f"][0] - dev["f"][1]) * 1e3
        if start:                                          # 从邻点出发: CNOT 留在邻点的极小, 单比特层这次反而差
            return budget(dev, {"x": 0, "t_x": 9e-3, "cnot": 0, "t_cnot": start["t_cnot"]})
        return budget(dev, {"x": 0, "t_x": 1e-3, "cnot": 0, "t_cnot": 8e-2 if 200 <= d < 206 else 2e-3})      # 连着 6 个坏点
    monkeypatch.setattr(K, "calibrate", calibrate)
    monkeypatch.setattr(K, "error_budget", budget)
    monkeypatch.setattr(K, "scan", lambda devs, coh, workers=1, **kw: [calibrate(d, coh) for d in devs])
    mean, centre, curve = K.dense({"f": [4.8, 4.6]}, COH, 14.0)
    assert len(curve) == 139 and curve[69]["detuning_MHz"] == pytest.approx(200)
    assert mean == pytest.approx(3e-3) and centre["total"] == pytest.approx(3e-3)
    assert all(r["total"] == pytest.approx(3e-3) for r in curve)
