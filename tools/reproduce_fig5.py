#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Gambetta 等 2011 (PRA 83, 012308; arXiv:1011.1949v2) 图 5 的逐点复现。

    python tools/reproduce_fig5.py            # 需要 pip install -e '.[gates]'; 16 核以上约 7 分钟

每个脉冲宽度 sigma (单位 2*pi/|Delta_2|, 门长 4*sigma) 计算:
  raw    图 5(a) 四条线对应的解析脉冲, 系数不优化 (高斯, 式 4.34, 4.36, 4.41)
  opt    按图注优化系数后的最小误差, a = 图 5(a), b = 图 5(b) (多优化常失谐 d0)
  same   图 5(b) 紫线的最优脉冲, 不作旋转波近似 (RWA), 误差
  again  不作 RWA, 重新优化四个系数。phi 是脉冲中点的载波相位

系数 a, b, g, d0 即论文式 4.46 的 alpha, beta, gamma, delta_0。曲线代号: G 蓝, Z 黑, Y 红, O 紫。
图 5 的 lambda_j 是 1, sqrt2, 2, sqrt6; 论文正文写的 1, sqrt2, sqrt3, 2 不能复现图 5 (--text 用正文的数值)。
结束时检查 raw 与论文图 5(a) 的 log10 之差小于 0.001。结果写到 build/gambetta2011/fig5_rerun.json。

    python tools/reproduce_fig5.py --check    # 先跑过上面的命令; 约 20 秒

冻结图 5(b) 紫线的最优系数, 只换积分方法和步数重新求误差: 四阶 Magnus, 中点法, SuperGrad 的 sesolve (也是
中点法), SciPy 的 DOP853。
结果写到 build/gambetta2011/fig5_check.json。

    python tools/reproduce_fig5.py --fig3     # 几秒

论文图 3 的五条线 (解析脉冲, 不优化; M 绿 = 式 4.42)。正文的 lambda 对得上黑、红、绿、紫四条; 蓝线要用
1, 2, sqrt6, sqrt8。检查两者与论文的 log10 之差小于 0.001。结果写到 build/gambetta2011/fig3_rerun.json。"""
from __future__ import annotations

import json
import math
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")          # 小矩阵, 要在 import numpy 之前
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"tools"), str(ROOT/"src")]

import numpy as np                                           # noqa: E402
from scipy.optimize import least_squares                     # noqa: E402

import gambetta2011 as P                                     # noqa: E402

TEXT = "--text" in sys.argv
LAM = [1, 2**.5, 3**.5, 2] if TEXT else [1, 2**.5, 2, 6**.5]
J = np.arange(5)
DRIVE = np.diag(LAM, 1) + np.diag(LAM, -1)


def oscillator(lam):
    return P.system(np.diag(P.D2*J*(J-1)/2), np.diag(lam, 1) + np.diag(lam, -1), np.diag(J), [0, 1])


SYSTEM = oscillator(LAM)
X = np.array([[0, 1], [1, 0]])
SIGMA = [i/10 for i in range(1, 16)]
ZERO = dict(a=1., b=0., g=0., d0=0.)
PULSE = {k: {**ZERO, **P.first_order(2**.5)[k]} for k in "GZYO"}
FREE = {"G": ["a"], "Z": ["a", "g"], "Y": ["a", "b"], "O": ["a", "b", "g"]}
SUB = {"G": "", "Z": "G", "Y": "G", "O": "ZY"}              # 每条线包含的子族, 其最优点也作起点
F01, ANH = 4.8, -0.249                                       # GHz, 不作 RWA 时用
PHASES = {"pi/4": math.pi/4, "pi/2": math.pi/2}

# 论文图 5 的 log10(1 - F_g), sigma = 0.1 ... 1.5, 取自 PDF 矢量图的曲线顶点; NAN = 没有顶点
NAN = math.nan
PAPER = {
    "aG": [-0.1457, -0.2151, -0.5104, -0.9714, -1.4475, -1.7014, -1.8307, -1.9524, -2.0606, -2.1560, -2.2410, -2.3180, -2.3894, -2.4545, -2.5156],
    "aZ": [-0.4202, -0.6549, -1.0648, -1.7229, -2.5032, -2.8129, -3.0831, -3.3860, -3.5576, -3.7308, -3.8945, -4.0501, -4.1926, NAN, -4.4408],
    "aY": [-0.4494, -0.6609, -1.0504, -1.6515, -2.5447, -3.5009, -3.6267, -3.8565, -4.1112, -4.3279, -4.4911, -4.6408, -4.7865, -4.9106, -5.0367],
    "aO": [-0.2047, -0.6110, -1.0564, -1.6403, -2.4469, -3.4926, -4.0481, -4.3586, -4.8204, -5.2702, -5.4250, -5.5300, -5.6865, -5.7970, -5.9387],
    "bG": [-0.5163, -0.7134, -1.1389, -1.7990, -3.0634, -3.8169, -3.4988, -3.7363, -3.9929, -4.2172, -4.3509, -4.5045, -4.6434, -4.7600, -4.8909],
    "bZ": [-0.5263, -0.7561, -1.1964, -1.8692, -3.1384, -3.8213, -3.5227, -4.0324, -3.9997, -4.5596, -4.6307, -4.5596, -4.6794, -4.8653, -4.9603],
    "bY": [NAN, NAN, -1.5540, -2.7932, -4.1825, -4.5516, -4.6363, -6.1293, -7.2512, -7.4192, -7.0908, -8.3891, -8.2597, -7.9317, -8.9426],
    "bO": [-0.5682, -1.0024, -1.7599, -3.4038, -4.5708, -6.4610, -4.8909, -5.9038, -4.6853, -6.7080, -5.2780, -6.0164, -7.2779, -6.5400, -6.5232],
}

# 论文图 3, sigma = 0.1 ... 2.5
PAPER3 = {
    "G": [-0.0838, -0.1351, -0.3751, -0.7158, -0.9935, -1.1498, -1.2715, -1.3847, -1.4839, -1.5739, -1.6555, -1.7300, -1.7990, -1.8626, -1.9221, -1.9780, -2.0303, -2.0796, -2.1263, -2.1708, -2.2129, -2.2533, -2.2918, -2.3286, -2.3642],
    "Z": [-0.4491, -0.7276, -1.1469, -1.8016, -2.4934, -2.7735, -3.0866, -3.3990, -3.5611, -3.7321, -3.8959, -4.0520, -4.1935, -4.3176, -4.4420, -4.5509, -4.6576, -4.7577, -4.8494, -4.9411, -5.0241, -5.1057, -5.1833, -5.2559, -5.3285],
    "Y": [NAN, NAN, -1.1459, -1.7627, -2.6901, -3.5703, -3.6540, -3.8935, -4.1280, -4.3312, -4.4933, -4.6445, -4.7897, -4.9133, -5.0394, -5.1490, -5.2554, -5.3568, -5.4483, -5.5407, -5.6237, -5.7052, -5.7836, -5.8559, -5.9290],
    "M": [-0.2278, -0.4920, -1.0828, -1.6594, -2.2410, -2.7977, -3.2461, -3.5514, -3.7711, -3.9540, -4.1168, -4.2656, -4.4026, -4.5298, -4.6484, -4.7594, -4.8640, -4.9627, -5.0561, -5.1446, -5.2291, -5.3094, -5.3863, -5.4601, -5.5308],
    "O": [-0.2868, -0.7162, -1.1609, -1.7578, -2.6054, -3.7524, -4.1928, -4.4647, -4.8891, -5.2811, -5.4253, -5.5417, -5.6980, -5.8056, -5.9464, -6.0476, -6.1538, -6.2610, -6.3430, -6.4439, -6.5211, -6.6038, -6.6849, -6.7519, -6.8303],
}


def residual(u, lib=np):
    """平方和等于 1 - F_g (论文式 3.4) 的实向量: 泄漏, 以及计算块偏离 X 的部分。没有 1 - F 的相减误差。"""
    m, leak = u[:2, :2], u[2:, :2]
    r = lib.append((m - X*lib.trace(X @ m)/2)/3**.5, leak/2**.5)
    return lib.concatenate([r.real, r.imag])


def fit(fun, keys, starts, jac="3-point"):
    """只优化 keys, 其余系数取 ZERO; 返回各起点中最小的误差和系数。"""
    point = lambda x: {**ZERO, **dict(zip(keys, map(float, x)))}
    runs = [least_squares(lambda x: fun(point(x)), [p[k] for k in keys], jac=jac,
                          ftol=1e-14, xtol=1e-14, gtol=1e-15) for p in starts]
    best = min(runs, key=lambda r: r.cost)
    return 2*best.cost, point(best.x)


def lab(sigma, phi):
    """不作 RWA: 同一个脉冲交给 gates._propagate。d0 由驱动频率实现, g 由驱动相位实现 (论文附录 B)。返回残差和雅可比。"""
    import jax
    import jax.numpy as jnp

    from quantum_dsl import gates
    gates.STEPS_PER_NS = 800
    d2, tg = 2*math.pi*ANH, 4*sigma/abs(ANH)
    level = 2*math.pi*F01*J + d2*J*(J-1)/2

    def fun(x):
        a, b, g, d0 = x[0], x[1], x[2], x[3]*abs(ANH)
        wd = level[1] - d0
        ramp = lambda t: g*math.pi**2/d2*gates._gaussian_sq_integral(t, tg, tg/4)
        phi0 = phi - wd*tg/2 + ramp(tg/2)                    # 使载波在脉冲中点的相位为 phi

        def eps(t):
            om, dom = gates.gaussian(t, tg, tg/4)
            return math.pi*(a*om - 1j*b/d2*dom)*jnp.exp(1j*(ramp(t) - phi0))
        u = gates._propagate(level, DRIVE, eps, wd, tg)
        left = jnp.exp(1j*jnp.array([0, phi0 - d0*tg - ramp(tg)]))   # 换到随载波转动的参考系
        right = jnp.exp(-1j*jnp.array([0, phi0]))
        return residual(jnp.concatenate([left[:, None]*u[:2, :2]*right, u[2:, :2]]), jnp)

    f, df = jax.jit(fun), jax.jit(jax.jacfwd(fun))
    return (lambda p: np.asarray(f(jnp.array([p[k] for k in ZERO])))), (lambda x: np.asarray(df(jnp.array(x))))


def run(sigma):
    rwa = lambda p: residual(P.total(P.propagate(SYSTEM, p, 4*sigma)))
    row = {"raw": {k: float(sum(rwa(p)**2)) for k, p in PULSE.items()}, "opt": {}, "same": {}, "again": {}}
    for panel, extra in (("a", []), ("b", ["d0"])):
        for k, keys in FREE.items():
            starts = [*PULSE.values(), *(row["opt"][panel + q][1] for q in SUB[k])]
            if extra:
                starts += [row["opt"]["a" + k][1], {**ZERO, "a": 1.5, "d0": -1.2/sigma}]   # 后者给短脉冲
            row["opt"][panel + k] = fit(rwa, keys + extra, starts)
    best = row["opt"]["bO"][1]
    far = [dict(b=1., g=2., d0=.35), dict(b=.9, g=2.5, d0=.85), dict(b=0., g=-3.5, d0=-1.), dict(b=-.35, g=-13., d0=-1.8)]
    for name, phi in PHASES.items():
        f, df = lab(sigma, phi)
        row["same"][name] = float(sum(f(best)**2))
        row["again"][name] = fit(f, list(ZERO), [best, row["opt"]["bY"][1], *({**ZERO, **p} for p in far)], jac=df)
    return row


def hamiltonian(p, sigma):
    """论文式 2.8 的 H(t), t 可以是数组。只给 --check 用, 与 P.propagate 里的写法互相独立。"""
    def h(t):
        om, dom = P.gauss(np.atleast_1d(t), 4*sigma, sigma)
        up = np.tril(DRIVE)*(p["a"]*om - 1j*p["b"]*dom/P.D2)[:, None, None]/2
        diag = P.D2*J*(J-1)/2 + (p["g"]*om**2/P.D2 + p["d0"])[:, None]*J
        return up + up.conj().transpose(0, 2, 1) + np.eye(5)*diag[:, None, :]
    return h


def midpoint(p, sigma, steps):
    dt = 4*sigma/steps
    w, v = np.linalg.eigh(hamiltonian(p, sigma)((np.arange(steps) + .5)*dt))
    return P.total((v*np.exp(-1j*w*dt)[:, None, :]) @ v.conj().transpose(0, 2, 1))


def dop853(p, sigma):
    from scipy.integrate import solve_ivp
    h = hamiltonian(p, sigma)
    sol = solve_ivp(lambda t, u: (-1j*h(t)[0] @ u.reshape(5, 2)).ravel(), (0, 4*sigma), np.eye(5, 2, dtype=complex).ravel(),
                    method="DOP853", rtol=3e-14, atol=1e-15)
    return sol.y[:, -1].reshape(5, 2)


def supergrad_sesolve(p, sigma, steps):
    """SuperGrad 的 sesolve (每步在中点取矩阵指数)。astep 是时间点数, 比步数多 1。"""
    import jax.numpy as jnp
    import supergrad

    from quantum_dsl.gates import gaussian
    tg = 4*sigma
    om, dom = (lambda t: math.pi*gaussian(t, tg, sigma)[0]), (lambda t: math.pi*gaussian(t, tg, sigma)[1])
    op = {k: jnp.asarray(SYSTEM[k]) for k in ("h0", "hx", "hy", "hz")}
    ham = [op["h0"] + p["d0"]*op["hz"], [op["hx"], lambda t, _: p["a"]*om(t)/2],
           [op["hy"], lambda t, _: -p["b"]*dom(t)/P.D2/2], [op["hz"], lambda t, _: p["g"]*om(t)**2/P.D2]]
    return np.asarray(supergrad.sesolve(ham, jnp.eye(5, dtype=complex)[:, :2], jnp.array([0., tg]),
                                        options={"astep": steps + 1, "trotter_order": None})[-1])


def check():
    rows = json.loads((P.OUT/"fig5_rerun.json").read_text(encoding="utf-8"))["rows"]
    pulses = [r["opt"]["bO"][1] for r in rows]
    error = lambda u: float(sum(residual(u)**2))
    magnus = lambda p, s, n: P.total(P.propagate(SYSTEM, p, 4*s, steps=n))
    s, p, steps = 1.4, pulses[SIGMA.index(1.4)], [44, 88, 175, 350, 700, 1400, 2800, 5600, 11200]
    out = {"sigma": s, "pulse": p, "steps": steps, "magnus4": [error(magnus(p, s, n)) for n in steps],
           "midpoint": [error(midpoint(p, s, n)) for n in steps],
           "supergrad": [error(supergrad_sesolve(p, s, n)) for n in steps], "dop853": error(dop853(p, s)),
           "all_sigma": {"sigma": SIGMA, "magnus4": [error(magnus(q, t, None)) for q, t in zip(pulses, SIGMA)],
                         "midpoint": [error(midpoint(q, t, 40000)) for q, t in zip(pulses, SIGMA)],
                         "supergrad": [error(supergrad_sesolve(q, t, 40000)) for q, t in zip(pulses, SIGMA)],
                         "dop853": [error(dop853(q, t)) for q, t in zip(pulses, SIGMA)]}}
    (P.OUT/"fig5_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"sigma = {s}, 系数冻结\n  步数    四阶 Magnus     中点法       SuperGrad")
    for row in zip(steps, out["magnus4"], out["midpoint"], out["supergrad"]):
        print("%6d  %12.5e  %12.5e  %12.5e" % row)
    print(f"DOP853  {out['dop853']:12.5e}\n\nsigma   四阶 Magnus    中点法       SuperGrad     DOP853    (中点法和 SuperGrad 用 40000 步)")
    for row in zip(*out["all_sigma"].values()):
        print("%4.1f  %12.5e  %12.5e  %12.5e  %12.5e" % row)


def fig3():
    sigma = [i/10 for i in range(1, 26)]
    pulse = {k: {**ZERO, **v} for k, v in P.first_order(2**.5).items()}
    curve = lambda lam, k: [float(sum(residual(P.total(P.propagate(oscillator(lam), pulse[k], 4*s)))**2)) for s in sigma]
    text, blue = [1, 2**.5, 3**.5, 2], [1, 2, 6**.5, 8**.5]
    out = {"sigma": sigma, "paper_log10": PAPER3, "text": {k: curve(text, k) for k in "GZYMO"}, "blue": curve(blue, "G")}
    P.OUT.mkdir(parents=True, exist_ok=True)
    (P.OUT/"fig3_rerun.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    gap = {k: float(np.nanmax(np.abs(np.log10(v) - PAPER3[k[0]]))) for k, v in {**out["text"], "G (1, 2, sqrt6, sqrt8)": out["blue"]}.items()}
    for k, v in gap.items():
        print(f"图 3 {k}: log10 最多相差 {v:.4f}")
    assert max(v for k, v in gap.items() if k != "G") < 1e-3


def main():
    with ProcessPoolExecutor(min(len(SIGMA), os.cpu_count()), mp_context=multiprocessing.get_context("spawn")) as ex:
        rows = list(ex.map(run, SIGMA))
    P.OUT.mkdir(parents=True, exist_ok=True)
    out = P.OUT/("fig5_rerun_text.json" if TEXT else "fig5_rerun.json")
    out.write_text(json.dumps({"sigma": SIGMA, "lambda": LAM, "paper_log10": PAPER, "rows": rows}, indent=1), encoding="utf-8")
    cell = lambda v: f"{v:9.1e}"
    for panel in "ab":
        print(f"\n图 5({panel}): 每条线依次为 论文 / " + ("不优化 / 优化" if panel == "a" else "优化"))
        for i, (s, r) in enumerate(zip(SIGMA, rows)):
            print(f"{s:4.1f} " + " |".join(f" {k}" + cell(10**PAPER[panel+k][i]) + (cell(r["raw"][k]) if panel == "a" else "")
                                          + cell(r["opt"][panel+k][0]) for k in "GZYO"))
    print("\n不作 RWA: 图 5(b) 紫线的 RWA 最小误差 / 同一脉冲 / 重新优化 (phi = " + ", ".join(PHASES) + ")")
    for s, r in zip(SIGMA, rows):
        print(f"{s:4.1f} " + cell(r["opt"]["bO"][0]) + " |" + "".join(map(cell, r["same"].values())) + " |" + "".join(cell(v[0]) for v in r["again"].values()))
    gap = np.nanmax([[abs(math.log10(r["raw"][k]) - PAPER["a"+k][i]) for k in "GZYO"] for i, r in enumerate(rows)])
    print(f"\n论文图 5(a) 与不优化的解析脉冲: log10 最多相差 {gap:.4f}\n→ {out}")
    if not TEXT:
        assert gap < 1e-3, gap


if __name__ == "__main__":
    (fig3 if "--fig3" in sys.argv else check if "--check" in sys.argv else main)()
