# -*- coding: utf-8 -*-
"""物理内核 (纯数学, 不依赖 gmsh/Palace): 逆电容 LOM、拼装、
CPW 解析、子系统。所有 golden 为闭式手验值, 出处见各 docstring。"""
from __future__ import annotations

import math

import pytest

from conftest import N8_MAXWELL


# ---------------------------------------------------------------- 电路模型
def _two_pads():
    from quantum_dsl import solve_circuit_model
    return solve_circuit_model(
        labels=("A", "B"), maxwell_fF=N8_MAXWELL,
        junctions=[{"name": "A", "islands": ["A"], "L_J": 10e-9},
                   {"name": "B", "islands": ["B"], "L_J": 10e-9}])


def test_single_island_closed_form():
    """契约「电路模型」: 1×1 时必须精确退化为 E_C = e²/2C (闭式验证过的 golden)。"""
    from quantum_dsl import solve_circuit_model
    r = solve_circuit_model(
        labels=("Q",), maxwell_fF=[[135.0]],
        junctions=[{"name": "Q", "islands": ["Q"], "L_J": 10e-9}])
    (q,) = r.qubits
    assert q.C_sigma_fF == pytest.approx(135.0, rel=1e-12)
    assert q.E_C_GHz == pytest.approx(0.14348318018266015, rel=1e-9)
    assert q.E_J_GHz == pytest.approx(16.34615128067812, rel=1e-9)
    assert q.f01_GHz == pytest.approx(4.188165715559985, rel=1e-9)
    assert q.anharmonicity_MHz == pytest.approx(-143.48318018266016, rel=1e-9)
    assert q.EJ_over_EC == pytest.approx(113.92381504137822, rel=1e-9)


def test_two_pads_inverse_capacitance_not_raw_diagonal():
    """契约「电路模型」: C_Σ = 1/[C⁻¹]_ii —— 不是 Maxwell 对角 24.73, 也不是对地 22.75;
    α = −E_C 精确成立。"""
    a, b = _two_pads().qubits
    assert a.C_sigma_fF == pytest.approx(24.57140776699029, rel=1e-9)
    assert b.C_sigma_fF == pytest.approx(24.561471896482004, rel=1e-9)
    assert a.E_C_GHz == pytest.approx(0.7883239539364719, rel=1e-9)
    assert a.f01_GHz == pytest.approx(9.364926800074445, rel=1e-9)
    assert a.EJ_over_EC == pytest.approx(20.735322324095453, rel=1e-9)
    assert a.anharmonicity_MHz == pytest.approx(-a.E_C_GHz * 1e3, rel=1e-12)


def test_floating_two_island_closed_form():
    """契约「电路模型」: 浮动双岛 —— 结桥接两岛, 都不接地 (sung 例子依赖的数学)。

    手算: 岛 a,b 对地 50/40 fF, 岛间 30 fF → Maxwell = [[80,-30],[-30,70]] fF。
    结支路差模的有效电容 (完整求逆取 θθ 块, Yanay et al. npj QI 2020
    Eq. 56 同款闭式): C_eff = C_ab + C_ag·C_bg/(C_ag+C_bg) = 30 + 50·40/90
    = 52.2222… fF。
    错误口径参照: 把 b 静默接地 → 50 + 30 = 80 fF; b 悬浮、结错接在 a 与地之间 →
    1/[C⁻¹]_aa = 67.14 fF (v3 实测这类错误在 sung 上放大成 1.70×); "删共模行列再求逆" = A⁻¹, 亦错。
    """
    from quantum_dsl import solve_circuit_model
    r = solve_circuit_model(
        labels=("a", "b"), maxwell_fF=[[80.0, -30.0], [-30.0, 70.0]],
        junctions=[{"name": "Q", "islands": ["a", "b"], "L_J": 10e-9}])
    (q,) = r.qubits
    assert q.C_sigma_fF == pytest.approx(52.22222222222223, rel=1e-9)
    assert q.E_C_GHz == pytest.approx(0.37091928494028104, rel=1e-9)
    assert q.f01_GHz == pytest.approx(6.593621041343882, rel=1e-9)
    assert q.EJ_over_EC == pytest.approx(44.06929470736441, rel=1e-9)


def test_two_pads_coupling_g():
    """契约「电路模型」: β 是与磁通/E_J 无关的纯几何耦合度量 (sung 对论文断言的就是它);
    g = ½·β·√(f01_a·f01_b) —— 两条 golden 互为闭式一致性校验。"""
    (c,) = _two_pads().couplings
    assert {c.qubit_a, c.qubit_b} == {"A", "B"}
    assert c.beta == pytest.approx(0.08008089142510777, rel=1e-9)
    assert c.g_MHz == pytest.approx(375.0105674523576, rel=1e-6)


def test_squid_flux_tuning_singularity_free():
    """契约「电路模型」: 非对称 SQUID 用无奇点形式 E_JΣ·√(cos²(πφ)+d²sin²(πφ)):
    φ=0 → E_J1+E_J2; φ=0.5 → |E_J1−E_J2| (教科书 tan 写法在这里发散)。"""
    from quantum_dsl import H_PLANCK, solve_circuit_model
    e1, e2 = 12e9 * H_PLANCK, 8e9 * H_PLANCK

    def f(flux):
        r = solve_circuit_model(
            labels=("Q",), maxwell_fF=[[100.0]],
            junctions=[{"name": "Q", "islands": ["Q"],
                        "squid": {"E_J1": e1, "E_J2": e2, "flux": flux}}])
        return r.qubits[0].E_J_GHz

    assert f(0.0) == pytest.approx(20.0, rel=1e-12)
    assert f(0.5) == pytest.approx(4.0, rel=1e-9)   # 甜点有限, 不是 nan/0


def test_lj_nan_inf_nonpositive_rejected():
    """契约「电路模型」: L_J 拒 nan/inf/0/负 (nan 能穿过 `<= 0`, 必须 isfinite)。"""
    from quantum_dsl import QuantumDslError, solve_circuit_model
    for bad in (float("nan"), float("inf"), 0.0, -1e-9):
        with pytest.raises(QuantumDslError):
            solve_circuit_model(
                labels=("Q",), maxwell_fF=[[100.0]],
                junctions=[{"name": "Q", "islands": ["Q"], "L_J": bad}])


# ---------------------------------------------------------------- 拼装
def test_assemble_shared_node_accumulation():
    """契约「拼装」: 块 1 (a,s) + 块 2 (s,b) → (a,s,b); 共享节点 s 的对角相加。"""
    from quantum_dsl import assemble
    out = assemble(
        cells=[{"name": "b1", "labels": ("a", "s"),
                "maxwell_fF": [[5.0, -1.0], [-1.0, 4.0]]},
               {"name": "b2", "labels": ("s", "b"),
                "maxwell_fF": [[3.0, -2.0], [-2.0, 6.0]]}],
        keep=("a", "s", "b"))
    assert out.labels == ("a", "s", "b")
    # pytest.approx 不支持嵌套 list → 逐行比较。
    expected = [[5.0, -1.0, 0.0], [-1.0, 7.0, -2.0], [0.0, -2.0, 6.0]]
    for row, exp in zip(out.maxwell_fF, expected, strict=True):
        assert row == pytest.approx(exp)


def test_assemble_schur_elimination():
    """契约「拼装」: 消掉未保留节点 g: C' = C_AA − C_AB·C_BB⁻¹·C_BA (手算可验)。"""
    from quantum_dsl import assemble
    out = assemble(
        cells=[{"name": "b1", "labels": ("a", "b", "g"),
                "maxwell_fF": [[10.0, -2.0, -3.0],
                               [-2.0, 8.0, -1.0],
                               [-3.0, -1.0, 12.0]]}],
        keep=("a", "b"))
    assert out.labels == ("a", "b")
    expected = [[10.0 - 9.0 / 12.0, -2.0 - 3.0 / 12.0],
                [-2.0 - 3.0 / 12.0, 8.0 - 1.0 / 12.0]]
    for row, exp in zip(out.maxwell_fF, expected, strict=True):
        assert row == pytest.approx(exp)


def test_assemble_unknown_keep_label_raises():
    """契约「拼装」: keep 里写错的名字必须 raise —— 拼错 = 静默接地是 v3 踩过的坑。"""
    from quantum_dsl import QuantumDslError, assemble
    with pytest.raises(QuantumDslError):
        assemble(cells=[{"name": "b1", "labels": ("a",), "maxwell_fF": [[5.0]]}],
                 keep=("a", "typo"))


# ---------------------------------------------------------------- CPW
_CPW_TYPICAL = dict(freq=5e9, line_width=10e-6, line_gap=6e-6,
                    substrate_thickness=760e-6, film_thickness=200e-9)
# 自洽物理集的手验值 (Göppl Eq.2–5 零厚度准静态 + Simons sinh 有限衬底
# + Mohebbi&Majedi Lk; Z0 与 λ_g 由总 L′=Lext+Lk 导出 — Clem Eq.35)。
# 对 qiskit-metal 参考实现的翻案 (其 Z0 −1.08% / λ_g −1.56% / ε_eff +2.63%
# 系统偏差) 见 docs/physics.md「CPW 解析」。
# 常数: c=299792458 精确, μ0=4πe-7, ε0=1/(μ0c²)。
_CPW_GOLDEN = dict(Lk=2.368128738137757e-09, Lext=4.236292014318449e-07,
                   C=1.6349287600947502e-10, Z0=51.04509563807205,
                   eps_eff=6.22481040888492, lambda_g=0.023964983826402806)


def test_cpw_golden_and_self_consistency():
    """契约「CPW」: lumped_cpw / guided_wavelength 对自洽集 golden 逐位; 且
    λ_g·f·√(L′C′) ≡ 1、Z0 = √(L′/C′) —— Z0/λ_g 必须含 Lk, 不许退回 c/√ε_eff
    (ε_eff 是介质填充值, 不含 Lk)。"""
    from quantum_dsl import guided_wavelength, lumped_cpw
    r = lumped_cpw(**_CPW_TYPICAL)
    for key in ("Lk", "Lext", "C", "Z0", "eps_eff", "lambda_g"):
        assert getattr(r, key) == pytest.approx(_CPW_GOLDEN[key], rel=1e-9), key
    assert r.lambda_g * _CPW_TYPICAL["freq"] * math.sqrt(
        (r.Lext + r.Lk) * r.C) == pytest.approx(1.0, rel=1e-12)
    assert r.Z0 == pytest.approx(math.sqrt((r.Lext + r.Lk) / r.C), rel=1e-12)
    g = guided_wavelength(**_CPW_TYPICAL)
    assert g.lambda_g == pytest.approx(_CPW_GOLDEN["lambda_g"], rel=1e-9)
    assert g.eps_eff == pytest.approx(_CPW_GOLDEN["eps_eff"], rel=1e-9)


def test_cpw_kinetic_inductance_can_dominate():
    """契约「CPW」: 窄线 + 薄膜 + 大 λ_L → Lk > Lext (动力学电感不是修正项, 是主项)。"""
    from quantum_dsl import lumped_cpw
    r = lumped_cpw(freq=5e9, line_width=1e-6, line_gap=0.5e-6,
                   substrate_thickness=500e-6, film_thickness=20e-9,
                   london_penetration_depth=90e-9)
    assert r.Lk > r.Lext


# ---------------------------------------------------------------- 子系统
def test_resonator_lumped_lc_half_and_quarter_wave():
    """契约「子系统」: λ/2: C_r = π/(2ωZ0), L_r = 1/(ω²C_r); λ/4 同频下 C 减半、
    L 加倍 (方向别记反), 共振频率不变。"""
    from quantum_dsl import resonator_lumped_lc
    omega = 2 * math.pi * 7.0e9
    c_h, l_h = resonator_lumped_lc(7.0e9, 50.0, mode="half_wave")
    assert c_h == pytest.approx(math.pi / (2 * omega * 50.0), rel=1e-12)
    assert l_h == pytest.approx(1.0 / (omega ** 2 * c_h), rel=1e-12)
    c_q, l_q = resonator_lumped_lc(7.0e9, 50.0, mode="quarter_wave")
    assert c_q == pytest.approx(c_h / 2, rel=1e-12)
    assert l_q == pytest.approx(l_h * 2, rel=1e-12)
    assert 1 / (2 * math.pi * math.sqrt(l_q * c_q)) == pytest.approx(7.0e9)


def test_dispersive_shift_matches_diagonalisation():
    """契约「子系统」: χ 的二阶式 (精确能级与电荷矩阵元, 非 RWA) 对 transmon ⊗ 谐振子的精确对角化。
    取谐振子近似 n₁₂² = 2n₀₁² 时这里会差约 30%, 所以 2% 的容差能把它挡住。"""
    import numpy as np
    from quantum_dsl import H_PLANCK, dispersive_shift_hz
    ec, ej, f_r, g, m = 0.253, 12.69, 7.2, 0.03, 8                                  # GHz; g/Δ ≈ 1/80
    n = np.arange(-30, 31.0)
    e, v = np.linalg.eigh(np.diag(4 * ec * n * n) - ej / 2 * (np.eye(61, k=1) + np.eye(61, k=-1)))
    q = v[:, :8].T @ (n[:, None] * v[:, :8])
    a = np.diag(np.sqrt(np.arange(1.0, m)), 1)
    w, u = np.linalg.eigh(np.kron(np.diag(e[:8]), np.eye(m)) + f_r * np.kron(np.eye(8), np.diag(np.arange(m)))
                          + g / q[0, 1] * np.kron(q, a + a.T))
    lab = lambda i, k: w[np.argmax(np.abs(u[i * m + k]))]
    want = ((lab(1, 1) - lab(1, 0)) - (lab(0, 1) - lab(0, 0))) / 2 * 1e9
    got = dispersive_shift_hz(g * 1e9, f_r * 1e9, ec * 1e9 * H_PLANCK, ej * 1e9 * H_PLANCK)
    assert got < 0 and got == pytest.approx(want, rel=0.02)


@pytest.mark.parametrize("mode", ["half_wave", "quarter_wave"])
def test_purcell_rate_matches_transmission_line(mode):
    """Purcell 衰减率对「LC 比特 — C_g — 传输线 — C_κ — R」的复本征频率; 远失谐处旧式 κ(g/Δ)² 偏大 2 倍以上。"""
    import numpy as np
    from scipy.optimize import root
    from quantum_dsl.circuit_model import purcell_rate
    z0, r, cq, cg, ck, wr, wq = 51.0, 25.5, 75e-15, 5e-15, 5e-15, 2 * math.pi * 7.2e9, 2 * math.pi * 4.8e9
    half = mode == "half_wave"
    lq = 1 / (wq ** 2 * (cq + cg))

    def line(w):                                            # 从比特端看进去的导纳
        th, yk = math.pi * w / wr * (1 if half else 0.5), 1 / (1 / (1j * w * ck) + r)
        if half:                                            # 馈线在远端
            return (yk * np.cos(th) + 1j * np.sin(th) / z0) / (np.cos(th) + 1j * z0 * yk * np.sin(th))
        return 1 / (1j * z0 * np.tan(th)) + yk              # 远端短路, 馈线也在开路端

    def mode_of(y, w0):
        f = lambda v: [getattr(y(v[0] * 1e9 + 1j * v[1] * 1e6), c) * 1e6 for c in ("real", "imag")]
        x = root(f, [w0 / 1e9, 1.0], tol=1e-12).x
        return x[0] * 1e9, 2 * abs(x[1]) * 1e6
    w_q, want = mode_of(lambda w: 1j * w * cq + 1 / (1j * w * lq) + 1 / (1 / (1j * w * cg) + 1 / line(w)), wq * 0.999)
    w_r, kappa = mode_of(lambda w: line(w) + 1j * w * cg, wr * 0.99)
    c_r = math.pi / (2 * wr * z0) / (1 if half else 2)
    g = 0.5 * cg / math.sqrt((cq + cg) * (c_r + cg + ck)) * math.sqrt(w_q * w_r) / (2 * math.pi)
    args = (kappa, g, w_q / (2 * math.pi), w_r / (2 * math.pi))
    assert purcell_rate(*args, mode) == pytest.approx(want, rel=0.02)
    assert kappa * (g / (args[2] - args[3])) ** 2 > 2 * want
    near = (kappa, g, 0.999 * args[3], args[3])              # 近共振回到 κ(g/Δ)²
    assert purcell_rate(*near, mode) == pytest.approx(kappa * (g / (near[2] - near[3])) ** 2, rel=0.01)


def test_transmon_exact_levels_limits():
    """契约「读出链路」: 电荷基精确能级 (Koch 2007 Eq. 2.1, n_g = 0)。闭式锚: E_J = 0 → 能级 0, 4E_C, 4E_C
    (n = ±1 简并) ⇒ f01 = 4E_C, f12 = 0; 深 transmon 区回到渐近式 (f01 差 < 0.2%, α/E_C 介于 −1.2 与 −1),
    且 α = −E_C 只是领头阶 (E_J/E_C = 50 时 α_exact/E_C ≈ −1.149, 偏 ~15%)。N = 30 已截断收敛。"""
    from quantum_dsl import H_PLANCK
    from quantum_dsl.circuit_model import transmon_levels_hz
    ec = 0.2e9 * H_PLANCK
    f01, f12 = transmon_levels_hz(ec, 0.0)
    assert f01 == pytest.approx(0.8e9, rel=1e-12) and f12 == pytest.approx(0.0, abs=1.0)
    for ratio, alpha_over_ec in ((50, -1.1492), (100, -1.0955)):
        f01, f12 = transmon_levels_hz(ec, ratio * ec)
        asym = (math.sqrt(8 * ratio) - 1) * 0.2e9
        assert asym / f01 - 1 == pytest.approx(0.0, abs=4e-3)
        assert (f12 - f01) / 0.2e9 == pytest.approx(alpha_over_ec, abs=1e-3)
        assert transmon_levels_hz(ec, ratio * ec, n_cut=40) == pytest.approx((f01, f12), rel=1e-12)


def test_static_zz_exact_diagonalization():
    """契约「电路模型」: couplings.zz_MHz = 两 transmon J·n·n (J = 4e²C'⁻¹_ab = 8β√(E_Ca E_Cb)) 精确对角化的
    E₁₁ − E₁₀ − E₀₁ + E₀₀。闭式锚 (远失谐, 四阶余项 ~3e-4): 非 RWA 二阶微扰 + 精确 λ = n₁₂/n₀₁ (physics §8.2)
    ``g²[λ_b²/(Δ−α_b) − λ_a²/(Δ+α_a) + λ_a²/(Σ+α_a) + λ_b²/(Σ+α_b) − λ_a²λ_b²/(Σ+α_a+α_b)]``;
    J 变号不变 (宇称); 两比特完全简并 (|01⟩/|10⟩ 各半) 时连续 (取双重态之和); solve_circuit_model 接线一致。"""
    import numpy as np

    from quantum_dsl import H_PLANCK
    from quantum_dsl.circuit_model import _charge_h, static_zz_hz
    h = 1e9 * H_PLANCK                                        # GHz → J
    qa, qb, j = (0.2215, 14.29), (0.2, 19.0), 0.0035          # (E_C, E_J) GHz, J GHz: f01 ≈ 4.80 / 5.33 GHz

    def bare(e_c, e_j):
        ham, n = _charge_h(e_c * h, e_j * h, 30)
        e, v = np.linalg.eigh(ham)
        n01, n12 = abs(v[:, 0] @ (n * v[:, 1])), abs(v[:, 1] @ (n * v[:, 2]))
        return e[1] - e[0], e[2] - 2 * e[1] + e[0], n01, (n12 / n01) ** 2

    (wa, aa, na, la), (wb, ab, nb, lb) = bare(*qa), bare(*qb)
    g, d, s = j * 1e9 * na * nb, wa - wb, wa + wb
    pert = g ** 2 * (lb / (d - ab) - la / (d + aa) + la / (s + aa) + lb / (s + ab) - la * lb / (s + aa + ab))
    zz = static_zz_hz(qa[0] * h, qa[1] * h, qb[0] * h, qb[1] * h, j * h)
    assert zz == pytest.approx(pert, rel=2e-3)
    assert static_zz_hz(qa[0] * h, qa[1] * h, qb[0] * h, qb[1] * h, -j * h) == pytest.approx(zz, rel=1e-9)
    same = static_zz_hz(qa[0] * h, qa[1] * h, qa[0] * h, qa[1] * h, j * h)
    assert static_zz_hz(qa[0] * h, qa[1] * h, qa[0] * h, qa[1] * h * (1 + 1e-9), j * h) == pytest.approx(same, rel=1e-6)

    (c,) = _two_pads().couplings
    a, b = _two_pads().qubits
    j2 = 8 * c.beta * math.sqrt(a.E_C_GHz * b.E_C_GHz) * h
    assert c.zz_MHz * 1e6 == pytest.approx(
        static_zz_hz(a.E_C_GHz * h, a.E_J_GHz * h, b.E_C_GHz * h, b.E_J_GHz * h, j2), rel=1e-9)


def test_transmon_from_spectrum_inverts_exact_levels():
    """契约「读出链路」: ``transmon_from_spectrum`` 是精确能级的逆 —— (E_C, E_J) → transmon_levels_hz → 反推回原值;
    非 transmon 区 (α/f01 超出 E_J/E_C ∈ [2, 2000] 的范围) 与 α ≥ 0 raise。"""
    from quantum_dsl import H_PLANCK, QuantumDslError, transmon_from_spectrum
    from quantum_dsl.circuit_model import transmon_levels_hz
    for ec_ghz, ej_ghz in ((0.2, 12.2), (0.3, 6.0), (0.15, 30.0)):
        ec, ej = ec_ghz * 1e9 * H_PLANCK, ej_ghz * 1e9 * H_PLANCK
        f01, f12 = transmon_levels_hz(ec, ej)
        assert transmon_from_spectrum(f01, f12 - f01) == pytest.approx((ec, ej), rel=1e-9)
    for f01, alpha in ((5e9, 0.1e9), (5e9, -4.8e9), (5e9, -1e6)):
        with pytest.raises(QuantumDslError, match="transmon"):
            transmon_from_spectrum(f01, alpha)


def _readout_model(**kw):
    """Q (接地 transmon) – R (λ/4 腔, 7 GHz, 50 Ω) – F (馈线 port, 25 Ω = 直通 Z0/2)。
    互容 Q–R 5、R–F 2、Q–F 0.1 fF; Q 对地 80, R 对地 900 (将被 C_r 换掉), F 对地 300 fF。"""
    from quantum_dsl import solve_circuit_model
    mutual = {("Q", "R"): 5.0, ("R", "F"): 2.0, ("Q", "F"): 0.1}
    ground = {"Q": 80.0, "R": 900.0, "F": 300.0}
    labels = ("F", "Q", "R")
    mat = [[(ground[a] + sum(v for k, v in mutual.items() if a in k)) if a == b else
            -mutual.get((a, b), mutual.get((b, a), 0.0)) for b in labels] for a in labels]
    args = dict(junctions=[{"name": "Q", "islands": ["Q"], "L_J": 12e-9}],
                resonators=[{"name": "R1", "net": "R", "f_r": 7.0e9, "Z0": 50.0, "mode": "quarter_wave"}],
                ports=[{"name": "feed", "net": "F", "R": 25.0}])
    args.update(kw)
    return solve_circuit_model(labels, mat, **args)


def test_readout_chain_closed_form():
    """契约「读出链路」: 腔 = TL 等效 LC 节点 (drawn: full → C_r 换掉 FEM 对地 900 fF), port = AC 接地 + 留互容。
    闭式 (2×2 逆电容): C' = [[85.1, −5], [−5, C_r + 7]] fF, C_r = π/(4ωZ0) = 357.14 fF;
    f_r = f_bare·√(C_r/C_eff,r), κ = ω_r²·C_κ²·R/C_eff,r (Göppl Norton; 直通 R = Z0/2 时即 Q_c = π/(2ω²C_κ²Z0²)),
    T1_port = C_eff,q/(ω_q²·C_qF²·R), g = ½β√(f01·f_r), χ = dispersive_shift_hz, Purcell = purcell_rate。"""
    from quantum_dsl import H_PLANCK, dispersive_shift_hz, resonator_lumped_lc
    from quantum_dsl.circuit_model import purcell_rate
    r = _readout_model()
    (q,), (res,), (ro,) = r.qubits, r.resonators, r.readout
    c_r, l_r = resonator_lumped_lc(7.0e9, 50.0, "quarter_wave")
    cr = c_r * 1e15
    det = 85.1 * (cr + 7.0) - 25.0
    c_eff_q, c_eff_r = det / (cr + 7.0), det / 85.1                          # fF
    assert cr == pytest.approx(357.1428571, rel=1e-6)
    assert q.C_sigma_fF == pytest.approx(c_eff_q, rel=1e-12)
    assert res.C_gnd_fem_over_tl == pytest.approx(900.0 / (2 * cr), rel=1e-12)
    f_r = 7.0e9 * math.sqrt(cr / c_eff_r)
    assert res.f_r_GHz == pytest.approx(f_r / 1e9, rel=1e-12) and res.f_r_GHz < res.f_bare_GHz
    w_r = 2 * math.pi * f_r
    kappa = w_r ** 2 * (2e-15) ** 2 * 25.0 / (c_eff_r * 1e-15)
    assert res.kappa_MHz == pytest.approx(kappa / (2 * math.pi) / 1e6, rel=1e-12)
    w_q = 2 * math.pi * q.f01_exact_GHz * 1e9
    assert q.T1_port_us == pytest.approx(1e6 * c_eff_q * 1e-15 / (w_q ** 2 * (0.1e-15) ** 2 * 25.0), rel=1e-12)
    beta = 5.0 / math.sqrt(85.1 * (cr + 7.0))
    g = 0.5 * beta * math.sqrt(q.f01_GHz * 1e9 * f_r)
    assert ro.beta == pytest.approx(beta, rel=1e-12) and ro.g_MHz == pytest.approx(g / 1e6, rel=1e-12)
    f01x = q.f01_exact_GHz * 1e9
    ghz = 1e9 * H_PLANCK
    assert ro.chi_MHz == pytest.approx(dispersive_shift_hz(g, f_r, q.E_C_GHz * ghz, q.E_J_GHz * ghz) / 1e6, rel=1e-12)
    assert ro.T1_purcell_us == pytest.approx(1e6 / purcell_rate(kappa, g, f01x, f_r, "quarter_wave"), rel=1e-12)
    # drawn: claw → C_r 叠加在 FEM 对地之上 (只画了耦合爪, 线不在网格里)
    claw = _readout_model(resonators=[{"name": "R1", "net": "R", "f_r": 7.0e9, "Z0": 50.0,
                                       "mode": "quarter_wave", "drawn": "claw"}])
    assert claw.resonators[0].f_r_GHz == pytest.approx(
        7.0 * math.sqrt(cr / ((85.1 * (cr + 907.0) - 25.0) / 85.1)), rel=1e-12)


def test_half_wave_bus_coupling_is_outside_the_lumped_model():
    """λ/2 腔两端各接一个比特时集总模型的适用边界 (build 因此报错)。对称电路分成偶模和奇模, 等效耦合 J = (f_偶 − f_奇)/2。
    参考值 = 「LC 比特 — C_g — 传输线 — C_g — LC 比特」的精确本征频率: 从一端看, 偶 / 奇模的线导纳是 i·tan(θ/2)/Z0 与
    −i·cot(θ/2)/Z0, θ = πf/f_r。集总模型的 J 符号相反, 大小是它的 (2x/π(1 − x²))·sin πx 倍, x = f01/f_r。"""
    import numpy as np
    from scipy.optimize import brentq
    from quantum_dsl import solve_circuit_model
    f_r, f_q, z0, cq, cg = 7.0e9, 5.0e9, 50.0, 80e-15, 5e-15
    lq = 1 / ((2 * math.pi * f_q) ** 2 * (cq + cg))

    def mode_hz(y_line):                                     # y_line(θ/2): 线导纳的虚部
        def y(f):
            w, b = 2 * math.pi * f, y_line(math.pi * f / f_r / 2)
            return w * cq - 1 / (w * lq) + w * cg * b / (w * cg + b)
        return brentq(y, 0.98 * f_q, 1.02 * f_q)
    exact = (mode_hz(lambda t: math.tan(t) / z0) - mode_hz(lambda t: -1 / math.tan(t) / z0)) / 2e6

    c_r = 1e15 / (4 * f_r * z0)                              # π/(2ωZ0), fF
    r = solve_circuit_model(("A", "B", "R"), [[85.0, 0.0, -5.0], [0.0, 85.0, -5.0], [-5.0, -5.0, 2 * c_r + 10.0]],
                            [{"name": q, "islands": [q], "L_J": lq} for q in "AB"],
                            resonators=[{"name": "R", "net": "R", "f_r": f_r, "Z0": z0, "mode": "half_wave"}])
    root_l = np.diag([1 / lq, 1 / lq, (2 * math.pi * f_r) ** 2 * c_r * 1e-15]) ** 0.5
    w2, v = np.linalg.eigh(root_l @ (np.array(r.network["inverse_cap_per_fF"]) * 1e15) @ root_l)
    f = np.sqrt(w2) / (2 * math.pi)                          # 升序: 两个比特模, 再是腔
    even, odd = sorted((0, 1), key=lambda k: -v[0, k] * v[1, k])
    lumped = (f[even] - f[odd]) / 2e6
    x = f_q / f_r
    assert exact == pytest.approx(1.49, abs=0.01) and lumped == pytest.approx(-1.09, abs=0.01)
    assert lumped / exact == pytest.approx(-2 * x / (math.pi * (1 - x * x)) * math.sin(math.pi * x), rel=0.01)


@pytest.mark.parametrize("mode", ["half_wave", "quarter_wave"])
def test_floating_island_loads_the_resonator(mode):
    """浮岛 X 夹在腔的开路端与地之间, 相当于端部多一个串联电容 C_RX·C_XG/(C_RX + C_XG)。参考值 = 传输线端部接这个电容时
    精确的共振频率 (Y_in + iωC = 0)。先消浮岛、再用 C_r 换对地电容会丢掉它, λ/2 偏高 12 MHz, λ/4 偏高 24 MHz。"""
    from scipy.optimize import brentq
    from quantum_dsl import resonator_lumped_lc, solve_circuit_model
    f0, z0, c_rx, c_xg = 7.0e9, 50.0, 5.0, 5.0
    load = c_rx * c_xg / (c_rx + c_xg) * 1e-15

    def y_end(f):                                            # 远端: λ/2 开路, λ/4 短路
        th = math.pi * f / f0 / (1 if mode == "half_wave" else 2)
        return (math.tan(th) if mode == "half_wave" else -1 / math.tan(th)) / z0 + 2 * math.pi * f * load
    want = brentq(y_end, 0.9 * f0, f0 * (1 - 1e-9)) / 1e9
    line = 2 * resonator_lumped_lc(f0, z0, mode)[0] * 1e15   # 线的静电容
    c = [[85.0, 0.0, 0.0], [0.0, line + c_rx, -c_rx], [0.0, -c_rx, c_rx + c_xg]]
    (r,) = solve_circuit_model(("Q", "R", "X"), c, [{"name": "Q", "islands": ["Q"], "L_J": 12e-9}], floating=["X"],
                               resonators=[{"name": "R1", "net": "R", "f_r": f0, "Z0": z0, "mode": mode}]).resonators
    assert r.f_r_GHz == pytest.approx(want, abs=1e-3) and want < 6.99
    assert r.C_gnd_fem_over_tl == pytest.approx(1.0, rel=1e-12)


def test_readout_chain_declarations_are_strict():
    """契约「读出链路」: 无结导体必须显式声明处置; mode 无默认; 一个导体只能有一种处置; floating = Schur。"""
    from quantum_dsl import QuantumDslError, solve_circuit_model
    with pytest.raises(QuantumDslError, match=r"\['R'\] are not claimed.*resonators / ports / floating"):
        _readout_model(resonators=[])
    with pytest.raises(QuantumDslError, match="mode must be one of"):
        _readout_model(resonators=[{"name": "R1", "net": "R", "f_r": 7e9, "Z0": 50.0}])
    with pytest.raises(QuantumDslError, match="already claimed"):
        _readout_model(ports=[{"name": "feed", "net": "F", "R": 25.0}, {"name": "x", "net": "R", "R": 50.0}])
    with pytest.raises(QuantumDslError, match="unknown key"):
        _readout_model(ports=[{"name": "feed", "net": "F", "R": 25.0, "Z": 50}])
    with pytest.raises(QuantumDslError, match="share one namespace"):
        _readout_model(ports=[{"name": "Q", "net": "F", "R": 25.0}])
    with pytest.warns(UserWarning, match="drawn: claw"):          # FEM 对地 30 fF ≪ 2·C_r: 多半只画了爪
        solve_circuit_model(("Q", "R"), [[85.0, -5.0], [-5.0, 35.0]],
                            junctions=[{"name": "Q", "islands": ["Q"], "L_J": 12e-9}],
                            resonators=[{"name": "R1", "net": "R", "f_r": 7e9, "Z0": 50.0, "mode": "quarter_wave"}])
    # floating: 浮岛 X 夹在 A、B 之间 → Schur 后 A–B 出现中介互容 (闭式 2·2/(2+2+1) = 0.8 fF)
    r = solve_circuit_model(("A", "B", "X"), [[22.0, 0.0, -2.0], [0.0, 22.0, -2.0], [-2.0, -2.0, 5.0]],
                            junctions=[{"name": "A", "islands": ["A"], "L_J": 10e-9},
                                       {"name": "B", "islands": ["B"], "L_J": 10e-9}], floating=["X"])
    assert r.qubits[0].C_sigma_fF == pytest.approx((22 - 0.8) - 0.8 ** 2 / (22 - 0.8), rel=1e-12)
