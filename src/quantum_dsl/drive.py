"""固定端口电压下，浮动结的有符号电容耦合和电压分配。"""

from .errors import QuantumDslError


def voltage_drive(labels, maxwell_fF, pairs, ports, *, shunts_fF):
    """按 pairs 的顺序返回逆电容 (1/fF) 和无量纲电压系数。

    pairs 的每个元素为正、负岛名。ports 是指定电压的导体名列表。
    其余无结节点须明确给出附加对地电容，0 表示中性浮岛。
    电荷取 +2e n，驱动项是 +2e nᵀηV。共模和无结节点电荷固定为零。
    """
    import numpy as np

    labels = list(labels)
    pairs, ports = list(pairs), list(ports)
    if not pairs or not ports or any(len(p) != 2 for p in pairs):
        raise QuantumDslError("expected floating junction pairs and voltage ports")
    nodes = [s for pair in pairs for s in pair] + list(shunts_fF)
    if len(set(labels)) != len(labels) or sorted(nodes + ports) != sorted(labels):
        raise QuantumDslError("each conductor must appear exactly once")
    c = np.asarray(maxwell_fF, float)
    if (c.shape != (len(labels), len(labels)) or not np.isfinite(c).all()
            or np.linalg.norm(c - c.T) > 1e-6 * np.linalg.norm(c)):
        raise QuantumDslError("invalid or asymmetric Maxwell matrix")
    c = (c + c.T) / 2
    if np.linalg.eigvalsh(c)[0] <= 0:
        raise QuantumDslError("expected a positive definite Maxwell matrix")
    q = [labels.index(k) for k in nodes]
    p = [labels.index(k) for k in ports]
    cq = c[np.ix_(q, q)]
    for name, value in shunts_fF.items():
        if not np.isfinite(value) or value < 0:
            raise QuantumDslError("invalid shunt capacitance")
        i = nodes.index(name)
        cq[i, i] += value
    # Qq = B (2e n)，Vq = Cqq⁻¹(Qq − Cqp Vp)。
    b = np.zeros((len(nodes), len(pairs)))
    for j in range(len(pairs)):
        b[2*j:2*j+2, j] = [1., -1.]
    left = np.linalg.solve(cq, b).T
    return left @ b, -left @ c[np.ix_(q, p)]
