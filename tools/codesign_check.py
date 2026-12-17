#!/usr/bin/env python
"""联合优化结果的前向核对: 冻结器件与脉冲, 换能级截断、步长、把读出腔放进模型, 各重算一次误差; 另给出线上电压与功率,
以及制造偏差的密网格平均 (与优化用的取点无关)。输出里的 ``nominal`` 是设计值处标定得最好的误差分解。

    PYTHONPATH=src python tools/codesign_check.py <results.yaml> <gates.yaml> <meta.yaml> <输出.yaml> [进程数]

results.yaml 是版图求解的结果, gates.yaml 是 ``codesign`` 写出的标定脉冲。结论见 docs/physics.md §15.4。"""
import math
import sys
from pathlib import Path

import yaml

from quantum_dsl import load_meta
from quantum_dsl.codesign import _at, _pool, _weights, _x64, calibrate, device_from_results, error_budget, scan

HBAR_OVER_2E = 3.291059757e-16            # V·s


def line(b):
    return {k: b[k] for k in ("total", "layer_1q", "cnot", "decoherence_1q", "decoherence_cnot", "zz_MHz", "t_x_ns", "t_cnot_ns")} \
        | {k: v["error"] for k, v in b["gates"].items()} | {"leak_" + k: v["leakage"] for k, v in b["gates"].items()}


def voltages(dev, b, z0=51.0):
    """线开路端的峰值电压 (V) 与匹配源送入芯片的峰值功率 (dBm)。开路端电压是入射波的两倍: P = (V/2)²/(2Z0)。"""
    p, out = b["pulses"], {}
    sigma = b["t_x_ns"] / 4
    off = math.exp(-2)
    peak = (1 - off) / (math.sqrt(2 * math.pi) * sigma * math.erf(math.sqrt(2)) - b["t_x_ns"] * off)      # 单位面积截断高斯的峰值
    u = {"X": [math.pi / b["n01"][k] * p["x"][k]["amp"] * peak for k in (0, 1)],
         "CNOT": [a / b["n01"][k] for k, a in enumerate((abs(p["cnot"]["ctl"]), math.hypot(p["cnot"]["tgt_i"], p["cnot"]["tgt_q"])))]}
    for g, us in u.items():
        v = [a * 1e9 * HBAR_OVER_2E / abs(dev["eta"][k][k]) for k, a in enumerate(us)]
        out[g] = {"rabi_MHz": [a * n / (2 * math.pi) * 1e3 for a, n in zip(us, b["n01"])], "V_uV": [x * 1e6 for x in v],
                  "P_dBm": [10 * math.log10(x * x / (8 * z0) * 1e3) for x in v]}
    return out


PARTS = {"layer_1q": ("x", "t_x"), "cnot": ("cnot", "t_cnot")}         # 两部分的脉冲互不相关, 各留各的


def _retry(args):                                                     # 进程池入口
    """从 ``start`` 重新标定, 单比特层与 CNOT 各留较好的一套脉冲。"""
    dev, coh, own, start, kw = args
    new = calibrate(dev, coh, start=start, restarts=False, **kw)
    return error_budget(dev, {k: (own if own[e] <= new[e] else new)["pulses"][k] for e, ks in PARTS.items() for k in ks}, coh, spn=25)


def dense(dev, coh, sigma, step=1.0, workers=1, **kw):
    """误差对制造偏差的平均, 频率差 1 MHz 等距取点、±3.5 倍标准差 → (平均, 设计值处的误差分解, 曲线)。

    CNOT 的误差对脉冲有多个局部极小, 每点只从固定的几个起点标定时, 一部分点会停在差得多的极小里。所以再反复用邻近取点中最好的
    脉冲作初值重标, 直到一轮下来平均的改善小于 0.2%。"""
    import numpy as np

    _x64()
    d0, half = (dev["f"][0] - dev["f"][1]) * 1e3, int(round(3.5 * math.sqrt(2) * sigma) / step)
    d = d0 + step * np.arange(-half, half + 1)
    devs, w = [_at(dev, x * 1e-3) for x in d.tolist()], np.asarray(_weights(d * 1e-3, d0 * 1e-3, sigma))
    best = scan(devs, coh, workers=workers, **kw)
    live = [i for i, b in enumerate(best) if b]
    mean = lambda: float(w @ np.array([0.5 if b is None else b["total"] for b in best]))
    with _pool(min(workers, len(d))) as run:
        for _ in range(4):
            before = mean()
            for reach in (2, 5, 10):
                near = {i: [best[k] for k in live if 0 < abs(k - i) <= reach] for i in live}
                todo = [i for i in live if near[i]]
                start = [{k: min(near[i], key=lambda b: b[e])["pulses"][k] for e, ks in PARTS.items() for k in ks} for i in todo]
                for i, b in zip(todo, run(_retry, [(devs[i], coh, best[i], p, kw) for i, p in zip(todo, start)])):
                    best[i] = b
            if mean() > 0.998 * before:
                break
    return mean(), best[half], [
        {"detuning_MHz": float(x), **({} if b is None else {k: b[k] for k in ("total", "layer_1q", "cnot", "t_cnot_ns")})}
        for x, b in zip(d, best)]


def main(results, gates, meta, dst, workers=1):
    m = load_meta(meta)
    c = m.codesign
    ham = yaml.safe_load(Path(results).read_text())["hamiltonian"]
    b = yaml.safe_load(Path(gates).read_text())["nominal"]
    get = lambda **kw: device_from_results(ham, c["control"], c["target"], c["lines"], **kw)
    dev, full, coh = get(), get(resonators=True), c["coherence"]
    top = c["max_drive_MHz"]
    mean, centre, curve = dense(dev, coh, c["sigma_f_MHz"], workers=int(workers), max_drive_MHz=top)
    b = min((v for v in (b, centre) if v), key=lambda v: v["total"])          # 设计值也可能停在较差的极小里
    pu = b["pulses"]
    weak = {**dev, "xi": [[0, dev["xi"][0][1] + 0.03], [dev["xi"][1][0] + 0.03, 0]]}
    # 含腔模型的驱动幅度按它自己的 η 归一: 同样的线电压要乘上两个 η 之比
    amp = [full["eta"][k][k] / dev["eta"][k][k] for k in (0, 1)]
    same_v = {**pu, "x": [{**x, "amp": x["amp"] * a} for x, a in zip(pu["x"], amp)],
              "cnot": {**pu["cnot"], "ctl": pu["cnot"]["ctl"] * amp[0], **{k: pu["cnot"][k] * amp[1] for k in ("tgt_i", "tgt_q")}}}
    cases = {"base": lambda: error_budget(dev, pu, coh), "steps_x4": lambda: error_budget(dev, pu, coh, spn=200),
             "levels_7": lambda: error_budget(dev, pu, coh, levels=7),
             "resonators_same_voltage": lambda: error_budget(full, same_v, coh),          # 载波已对准缀饰频率, 只有幅度没有重标
             "resonators_recalibrated": lambda: calibrate(full, coh, start=same_v, restarts=False, maxiter=80, max_drive_MHz=top),
             "extra_crosstalk_30dB_frozen": lambda: error_budget(weak, pu, coh),
             "extra_crosstalk_30dB_recalibrated": lambda: calibrate(weak, coh, start=pu, restarts=False, max_drive_MHz=top)}
    doc = {"crosstalk_dB": {f"{a}->{q}": 20 * math.log10(abs(dev["eta"][i][j] / dev["eta"][j][j]))
                            for a, j, q, i in ((c["lines"][0], 0, c["target"], 1), (c["lines"][1], 1, c["control"], 0))},
           "spread_mean_dense": mean, "nominal": line(b), "drive": voltages(dev, b), "cases": {}}
    print("spread_mean_dense", mean, "nominal", b["total"], flush=True)
    for k, f in cases.items():
        doc["cases"][k] = line(f())
        print(k, {a: f"{v:.4g}" for a, v in doc["cases"][k].items()}, flush=True)
    Path(dst).write_text(yaml.safe_dump(doc, sort_keys=False))
    Path(dst).with_name("detuning.yaml").write_text(yaml.safe_dump(curve, sort_keys=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
