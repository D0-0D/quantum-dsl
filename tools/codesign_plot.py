#!/usr/bin/env python
"""联合优化例子的图: 版图、误差图与优化路径、误差随频率差的变化、逐轮误差分解、CNOT 波形与目标比特的响应。

    PYTHONPATH=src python tools/codesign_plot.py <codesign 输出目录> <终版目录 (含 *.gds, results.yaml, gates.yaml, 可选 detuning.yaml)> <出图目录>"""
import math
import sys
from pathlib import Path

import matplotlib
import numpy as np
import yaml

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

import importlib  # noqa: E402

C = importlib.import_module("quantum_dsl.codesign")
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"      # dataviz 参考色板, 固定顺序
INK, SUB, GRID = "#191919", "#666666", "#e6e6e6"
RAMP = LinearSegmentedColormap.from_list("blue", ["#eef6ff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
for f in ("/mnt/c/Windows/Fonts/msyh.ttc", "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"):
    if Path(f).exists():
        font_manager.fontManager.addfont(f)
        plt.rcParams["font.family"] = [font_manager.FontProperties(fname=f).get_name(), "DejaVu Sans"]
        break
plt.rcParams.update({"font.size": 9, "axes.edgecolor": SUB, "axes.labelcolor": INK, "xtick.color": SUB, "ytick.color": SUB,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.8, "axes.unicode_minus": False})


def load(p):
    return yaml.safe_load(Path(p).read_text(encoding="utf-8"))


def layout(gds, dst):
    import gdstk

    cell = gdstk.read_gds(gds).top_level()[0]
    fig, ax = plt.subplots(figsize=(5.2, 8.2))
    for p in cell.polygons:
        x, y = np.vstack([p.points, p.points[:1]]).T
        ax.fill(x, y, color="#b9c4d0" if p.layer == 1 else "#dc3c3d", lw=0.8 if p.layer != 1 else 0,
                edgecolor="#dc3c3d" if p.layer != 1 else None)
    (x0, y0), (x1, y1) = cell.bounding_box()
    ax.set(xlim=(x0, x1), ylim=(y0, y1), aspect="equal")
    ax.axis("off")
    ax.plot([x0 + 120, x0 + 620], [y0 + 110] * 2, color=INK, lw=2)
    ax.text(x0 + 370, y0 + 150, "500 µm", ha="center", color=INK)
    sep = max(p.points[:, 1].max() for p in cell.polygons if p.layer != 1)          # 结在西臂端, 高度 = Q1 的 y
    for t, x, y, ha in (("Q1", -240, sep, "right"), ("Q2", -240, 0, "right"), ("控制线 XY1", -40, sep + 450, "right"),
                        ("控制线 XY2", -40, -450, "right"), ("读出腔 R1", 660, sep + 1100, "left"), ("读出腔 R2", 660, -1100, "left"),
                        ("馈线", 1410, sep + 1450, "right")):
        ax.text(x, y, t, ha=ha, va="center", color=INK, bbox=dict(fc="white", ec="none", alpha=0.85, pad=1.5))
    fig.savefig(dst, dpi=170, bbox_inches="tight")
    plt.close(fig)


def error_map(scan, rounds, final, dst):
    d, j, z = np.array(scan["detuning_MHz"]), np.array(scan["J_MHz"]), np.array(scan["mean"]).T
    fig, ax = plt.subplots(figsize=(6.6, 3.7))
    ax.set_facecolor("#f4f4f4")
    im = ax.pcolormesh(d, j, np.log10(z), cmap=RAMP, vmin=-2.7, vmax=-1, shading="nearest")
    cb = fig.colorbar(im, ax=ax, pad=0.02, ticks=[-2.699, -2, -1.301, -1])
    cb.ax.set_yticklabels(["0.2%", "1%", "5%", "≥10%"])
    cb.set_label("单比特层 + CNOT 的总误差", color=INK)
    cb.outline.set_visible(False)
    a0, a1 = rounds[0]["targets"]["anharmonicity_exact_MHz"]
    top = j.max() + (j[1] - j[0]) / 2
    for x, t in ((0, "f₁=f₂"), (a1, "f₁=f₁₂(2)"), (-a0, "f₂=f₁₂(1)"), (-a0 / 2, "f₀₂(1)=2f₂")):
        ax.plot([x, x], [j.min() - (j[1] - j[0]) / 2, top], color=INK, lw=0.8, ls=(0, (3, 3)))
        ax.text(x, top + 0.12, t, ha="center", va="bottom", fontsize=8, color=SUB)
    pts = [(r["detuning"], r["J"]) for r in rounds] + [(final["detuning"], final["J"])]
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=ORANGE, lw=1.5)
    for k, (x, y) in enumerate(pts):
        ax.plot(x, y, "o", ms=8, color=ORANGE, mec="white", mew=1.5, clip_on=False)
    box = dict(fc="white", ec="none", alpha=0.85, pad=1.5)
    ax.annotate("初始指标", pts[0], xytext=(8, 10), textcoords="offset points", color=INK, bbox=box)
    ax.annotate("优化结果", pts[-1], xytext=(-10, -18), textcoords="offset points", color=INK, ha="right", bbox=box)
    ax.set(xlabel="频率差 f(Q1) − f(Q2)（MHz）", ylabel="耦合 J（MHz）", ylim=(j.min() - (j[1] - j[0]) / 2, top))
    fig.savefig(dst, dpi=170, bbox_inches="tight")
    plt.close(fig)


def detuning_curve(rows, dev, sigma, dst):
    """终版器件只改频率差、每点重新标定的误差; 下方是制造后频率差的分布。"""
    x = np.array([r["detuning_MHz"] for r in rows])
    f0 = (dev["f"][0] - dev["f"][1]) * 1e3
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(6.6, 3.8), sharex=True, gridspec_kw={"height_ratios": [4, 1], "hspace": 0.08})
    for key, label, col in (("total", "合计", BLUE), ("layer_1q", "单比特层", ORANGE), ("cnot", "CNOT", AQUA)):
        y = np.array([100 * r.get(key, np.nan) for r in rows])
        ax.plot(x, y, color=col, lw=2, label=label)
    ax.axvline(f0, color=INK, lw=0.8, ls=(0, (3, 3)))
    ax.set(ylabel="误差（%）", ylim=(0, None))
    ax.legend(frameon=False, ncol=3, fontsize=8, labelcolor=INK, loc="lower left", bbox_to_anchor=(0, 1.0))
    xx = np.linspace(x.min(), x.max(), 300)
    bx.fill_between(xx, np.exp(-((xx - f0) / (2 * sigma)) ** 2), color="#b6d5f8", lw=0)
    bx.axvline(f0, color=INK, lw=0.8, ls=(0, (3, 3)))
    bx.set(yticks=[], ylim=(0, 1.1), xlabel="频率差 f(Q1) − f(Q2)（MHz）")
    bx.set_ylabel("制造后\n分布", rotation=0, ha="right", va="center")
    bx.spines["left"].set_visible(False)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    fig.savefig(dst, dpi=170, bbox_inches="tight")
    plt.close(fig)


def budget(rows, dst):
    parts = (("单比特层：相干误差", lambda b: b["layer_1q"] - b["decoherence_1q"], BLUE), ("单比特层：退相干", lambda b: b["decoherence_1q"], ORANGE),
             ("CNOT：相干误差", lambda b: b["cnot"] - b["decoherence_cnot"], AQUA), ("CNOT：退相干", lambda b: b["decoherence_cnot"], YELLOW))
    fig, ax = plt.subplots(figsize=(6.6, 0.55 * len(rows) + 1.2))
    for i, (name, b, mean) in enumerate(rows):
        left = 0.0
        for label, f, col in parts:
            v = 100 * f(b)
            ax.barh(i, v, left=left, height=0.56, color=col, edgecolor="white", lw=1.5, label=label if i == 0 else None)
            left += v
        ax.text(left + 0.015, i, f"{100 * b['total']:.2f}%（计入制造偏差 {100 * mean:.2f}%）", va="center", color=INK,
                bbox=dict(fc="white", ec="none", pad=1))
    ax.set_yticks(range(len(rows)), [r[0] for r in rows], color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("标称频率下的误差（%）")
    ax.set_xlim(0, 1.45 * max(100 * r[1]["total"] for r in rows))
    ax.xaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.spines["left"].set_visible(False)
    ax.legend(ncol=2, frameon=False, loc="lower right", bbox_to_anchor=(1, 1.0), fontsize=8, labelcolor=INK)
    fig.savefig(dst, dpi=170, bbox_inches="tight")
    plt.close(fig)


def waveform(dev, b, dst, levels=5, spn=50):
    import jax
    C._x64()
    st = C._static(dev, levels)
    p, t_g = b["pulses"], b["t_cnot_ns"]
    n = int(spn * t_g)
    dt, w = t_g / n, np.asarray(st["w"])
    u = jax.vmap(C._cnot_pulse(st, p["cnot"], t_g))
    t = (np.arange(n) + 0.5) * dt
    u0, u1 = (np.asarray(v) for v in u(t))
    a = w.T @ np.asarray(jax.scipy.linalg.expm(-1j * dt * st["h0"])) @ w
    l0, l1 = (np.asarray(v) for v in st["lines"])
    d = np.asarray(st["d"])
    psi, pops = (w.T @ d).astype(complex), []
    for k in range(n):
        psi = a @ (np.exp(-1j * dt * (u0[k] * l0 + u1[k] * l1))[:, None] * psi)
        if k % 10 == 0:
            pops.append(np.abs(d.T @ w @ psi) ** 2)
    pops = np.array(pops)
    per_v = [1e9 * 3.291059757e-16 / abs(dev["eta"][k][k]) * 1e6 for k in (0, 1)]       # rad/ns → µV
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(6.6, 4.6), sharex=True, gridspec_kw={"hspace": 0.16})
    ax.plot(t, u0 * per_v[0], color=BLUE, lw=0.5, label="控制线 XY1（Q1）")
    ax.plot(t, u1 * per_v[1], color=ORANGE, lw=0.5, label="控制线 XY2（Q2，补偿音）")
    ax.set_ylabel("线端电压（µV）")
    tt = t[::10]
    bx.plot(tt, pops[:, 1, 0], color=BLUE, lw=2, label="Q1 在 |0⟩")
    bx.plot(tt, pops[:, 3, 2], color=ORANGE, lw=2, label="Q1 在 |1⟩")
    bx.plot(tt, 1 - pops[:, :, 2].sum(1), color=AQUA, lw=1.2, label="Q1 在 |1⟩ 时离开计算空间的布居")
    bx.set(ylabel="Q2 激发布居", xlabel="时间（ns）", ylim=(-0.03, 1.05), xlim=(0, t_g))
    for x in (ax, bx):
        x.grid(True, color=GRID, lw=0.8)
        x.set_axisbelow(True)
        leg = x.legend(frameon=False, fontsize=8, labelcolor=INK, ncol=3, loc="lower left", bbox_to_anchor=(0, 0.98))
        for h in leg.legend_handles:
            h.set_linewidth(2)
    fig.savefig(dst, dpi=170, bbox_inches="tight")
    plt.close(fig)


def main(src, final, dst):
    src, final, dst = Path(src), Path(final), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    log = load(src / "codesign.yaml")
    rounds = []
    for r in log["rounds"]:
        g = load(src / f"round_{r['round']}" / "gates.yaml")
        rounds.append({**r, "detuning": (g["device"]["f"][0] - g["device"]["f"][1]) * 1e3, "J": g["device"]["J"] * 1e3, "b": g["nominal"]})
    g = load(final / "gates.yaml")
    fin = {"detuning": (g["device"]["f"][0] - g["device"]["f"][1]) * 1e3, "J": g["device"]["J"] * 1e3}
    gds = max(final.rglob("*.gds"), key=lambda p: int(p.parent.name.split("_")[-1]) if "_" in p.parent.name else 0)      # 最后一次迭代
    layout(gds, dst / "xmon_pair_xy_layout.png")
    error_map(load(src / "scan.yaml"), rounds, fin, dst / "xmon_pair_xy_map.png")
    if (final / "detuning.yaml").exists():
        detuning_curve(load(final / "detuning.yaml"), g["device"], 14.0, dst / "xmon_pair_xy_detuning.png")
    dense = {p.parent: load(p)["spread_mean_dense"] for p in (*src.glob("round_*/check.yaml"), final / "check.yaml")}      # codesign_check 的密网格平均
    rows = [("初始指标", rounds[0]["b"], dense[src / "round_0"])]
    if (src / "manual.yaml").exists():                       # 人工选定的指标, 只按参数估算, 没有各自的版图
        rows += [(f"人工指标 {k}", v, v["mean"]) for k, v in load(src / "manual.yaml").items() if k != "v1"]
    rows += [(f"闭环第 {r['round']} 轮", r["b"], dense[src / f"round_{r['round']}"]) for r in rounds[1:]]
    rows += [("终版（细网格）", g["nominal"], dense[final])]
    budget(rows, dst / "xmon_pair_xy_budget.png")
    waveform(g["device"], g["nominal"], dst / "xmon_pair_xy_cnot.png")


if __name__ == "__main__":
    main(*sys.argv[1:])
