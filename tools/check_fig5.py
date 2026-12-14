"""Gambetta 2011 图 5(b) 的四参数点。所有时间均以 2π/|Δ₂| 为单位。"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import least_squares

import gambetta2011 as paper
from fixed_gate import freeze, metrics, read_frozen, residual

OLD = [0.9956316857675518, 0.9999851985209377, -0.45213355036569053, 0.00586227344185348]
KEYS = ("a", "b", "g", "d0")
X = np.array([[0., 1.], [1., 0.]])


def pulse(t, p, T, sigma, delta):
    # 解析连续波形，无采样保持。独立写出面积归一化和 x、y、z。
    from math import erf, pi, sqrt
    a, b, g, d = p
    x = (t - T/2) / sigma
    offset = np.exp(-0.125 * (T/sigma)**2)
    area = sigma * sqrt(2*pi) * erf(T/(sigma*sqrt(8))) - T*offset
    u = pi * np.exp(-x*x/2) / area
    env = u - pi * offset / area
    return np.array([a * env, b * x * u / (sigma * delta), g * env**2 / delta + d])


def magnus(p, steps, T, sigma, levels):
    return paper.total(paper.propagate(paper.sno(levels), dict(zip(KEYS, p)),
                                       T, steps=steps, sigma=sigma))[:, :2]


def independent(f, levels, n=None):
    j = np.arange(levels)
    lower = np.diag(np.sqrt(j[1:]), -1)
    def h(t):
        x, y, z = pulse(t, f["p"], f["T"], f["sigma"], f["delta"])
        return (np.diag(j * (z + f["delta"] * (j - 1)/2)) +
                (x + 1j*y) * lower / 2 + (x - 1j*y) * lower.T / 2)
    u = np.eye(levels, 2, dtype=complex)
    T = float(f["T"])
    if n is None:
        sol = solve_ivp(lambda t, v: (-1j * h(t) @ v.reshape(levels, 2)).ravel(),
                        (0., T), u.ravel(), method="DOP853", atol=2e-15, rtol=3e-14)
        if not sol.success:
            raise RuntimeError(sol.message)
        return sol.y[:, -1].reshape(levels, 2)
    dt = T/n
    for k in range(n):
        w, v = np.linalg.eigh(h((k + .5)*dt))
        u = (v * np.exp(-1j * dt * w)) @ (v.conj().T @ u)
    return u


def fit(folder):
    T, s, n, levels = 5.6, 1.4, 1400, 5
    def objective(p):
        r = residual(magnus(p, n, T, s, levels), X)
        return np.r_[r.real.ravel(), r.imag.ravel()]
    start = paper.first_order(np.sqrt(2.))["O"]
    result = least_squares(objective, [1., start["b"], start["g"], 0.], jac="3-point",
                           gtol=1e-14, ftol=1e-13, xtol=1e-13, max_nfev=800)
    if not result.success:
        raise RuntimeError(result.message)
    for name, p in [("archive", OLD), ("fit", result.x)]:
        t = np.linspace(0, T, 2049)
        freeze(folder / (name + ".npz"), p=p, T=T, sigma=s, levels=levels, delta=paper.D2,
               target=X, steps=n, t=t, waveform=pulse(t, p, T, s, paper.D2))


def check(path):
    sha, f = read_frozen(path)
    p, T, s, levels = f["p"], float(f["T"]), float(f["sigma"]), int(f["levels"])
    if f["delta"] != paper.D2 or not np.allclose(
            pulse(f["t"], p, T, s, f["delta"]), f["waveform"], rtol=2e-15, atol=2e-15):
        raise ValueError("changed waveform")
    ref = independent(f, levels)
    rows = []
    for n in (175, 350, 700, 1400, 2800, 5600, 11200):
        for method, u in [("Magnus4", magnus(p, n, T, s, levels)),
                          ("midpoint", independent(f, levels, n))]:
            rows.append(dict(method=method, steps=n, **metrics(u, f["target"], ref)))
    return dict(sha256=sha, parameters=dict(zip(KEYS, p)), rows=rows,
                dop853={d: metrics(independent(f, d), f["target"]) for d in (4, 5, 6, 8)})


def plot(root):
    """读 check.json，画正交残差、直接相减与传播子收敛。中文字体用 Noto Sans CJK SC。"""
    import matplotlib.pyplot as plt
    blue, orange = "#176383", "#cc541c"
    plt.rcParams.update({"font.family": "Noto Sans CJK SC", "axes.spines.top": False,
                         "axes.spines.right": False, "legend.frameon": False})
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.9))
    report = json.loads((root/"check.json").read_text())
    rows = report["archive"]["rows"]
    for key, label, color in [("direct_subtraction", "直接相减", orange), ("error", "正交残差", blue)]:
        curve = [r for r in rows if r["method"] == "Magnus4"]
        axes[0].plot([str(r["steps"]) for r in curve], [r[key]*1e13 for r in curve], "o-",
                     label=label, color=color)
    axes[0].set(title="同一组存档参数的门误差 (×$10^{-13}$)", xlabel="总步数")
    for method, label, color in [("midpoint", "中点法", orange), ("Magnus4", "四阶 Magnus", blue)]:
        curve = [r for r in rows if r["method"] == method]
        axes[1].semilogy([str(r["steps"]) for r in curve], [r["delta_U"] for r in curve], "o-",
                         label=label, color=color)
    axes[1].set(title="传播子与 DOP853 的距离", xlabel="总步数")
    for ax in axes:
        ax.legend()
        ax.grid(axis="y", alpha=.2)
    fig.tight_layout(pad=1.5)
    fig.savefig(root/"fig5.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--fit", action="store_true")
    parser.add_argument("--plot", action="store_true", help="由已有的 check.json 出图")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True, parents=True)
    if args.plot:
        plot(args.folder)
    elif args.fit:
        fit(args.folder)
    else:
        result = {k: check(args.folder / (k + ".npz")) for k in ("archive", "fit")}
        print(json.dumps(result, indent=2, allow_nan=False))
