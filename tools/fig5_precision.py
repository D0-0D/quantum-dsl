"""40 位前向复核。把式 2.8 的微分方程逐段展开为 Taylor 级数。"""
import json
import math
import sys
from pathlib import Path

import mpmath as mp

from fixed_gate import read_frozen


def integrate(f, steps=140, order=36):
    # 从冻结的二进制参数恢复双精度值，π 和平方根用工作精度。
    a, b, g, d0 = map(mp.mpf, f["p"])
    s, T, delta = [mp.mpf(float(f[k])) for k in ("sigma", "T", "delta")]
    dt = T/steps
    d = int(f["levels"])
    off = mp.exp(-T*T/(8*s*s))
    norm = mp.pi/(mp.sqrt(2*mp.pi)*s*mp.erf(T/(mp.sqrt(8)*s))-T*off)
    root = [mp.sqrt(j)/2 for j in range(d)]
    u = mp.eye(d)[:, :2]
    for step in range(steps):
        # 展开变量为 (t-step*dt)/dt。对高斯求导得到递推。
        x = dt*step - T/2
        gauss = [norm*mp.exp(-x*x/(2*s*s))]
        for k in range(order):
            gauss.append(-dt*(x*gauss[k]+(dt*gauss[k-1] if k else 0))/(s*s*(k+1)))
        gauss[0] -= norm*off
        h = []
        for k in range(order):
            ox = a*gauss[k]
            oy = -b*(k+1)*gauss[k+1]/(delta*dt)
            z = g*sum(gauss[l]*gauss[k-l] for l in range(k+1))/delta
            mat = mp.zeros(d)
            for j in range(1, d):
                mat[j, j-1] = root[j]*(ox+1j*oy)
                mat[j-1, j] = mat[j, j-1].conjugate()
                mat[j, j] = j*(z + (d0+delta*(j-1)/2 if k == 0 else 0))
            h.append(mat)
        terms = [u]
        for k in range(order):
            terms.append(-1j*dt/(k+1)*sum(h[l]*terms[k-l] for l in range(k+1)))
        u = sum(terms)
    m = u[:2, :]
    fidelity = (mp.norm(m)**2 + abs(m[0, 1]+m[1, 0])**2)/6
    return {k: mp.nstr(v, 18) for k, v in dict(error=1-fidelity, leakage=mp.norm(u[2:, :])**2/2,
            defect=mp.norm(u.H*u-mp.eye(2))).items()}


if __name__ == "__main__":
    mp.mp.dps = 40
    path = Path(sys.argv[1])
    sha, frozen = read_frozen(path)
    if frozen["target"].tolist() != [[0., 1.], [1., 0.]] or not math.isclose(frozen["delta"], -2*math.pi):
        raise ValueError("unexpected model")
    print(json.dumps(dict(sha256=sha, dps=mp.mp.dps, **integrate(frozen)), indent=2))
