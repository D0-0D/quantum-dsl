"""门的前向核对。列为计算态输入，前 d 行为计算空间输出，余下为泄漏。"""
import hashlib
import io
from pathlib import Path

import numpy as np


def freeze(path, **arrays):
    """完整双精度保存，禁止覆盖。先落盘，再由独立的前向入口读取。"""
    with Path(path).open("xb") as stream:
        np.savez_compressed(stream, **arrays)


def read_frozen(path):
    data = Path(path).read_bytes()
    with np.load(io.BytesIO(data), allow_pickle=False) as f:
        arrays = {k: f[k] for k in f.files}
    for value in arrays.values():
        if not np.isfinite(value).all():
            raise ValueError("non-finite frozen parameter")
        value.setflags(write=False)
    return hashlib.sha256(data).hexdigest(), arrays


def residual(columns, target):
    """其模方为含泄漏的平均门误差，避免两个接近 1 的数相减。"""
    d = len(target)
    block = columns[:d]
    orthogonal = block - target * (np.vdot(target, block) / d)
    return np.vstack((orthogonal / np.sqrt(d + 1), columns[d:] / np.sqrt(d)))


def metrics(columns, target, reference=None):
    d = len(target)
    if columns.shape[1] != d or not np.isfinite(columns).all():
        raise ValueError("invalid propagator")
    defect = np.linalg.norm(columns.conj().T @ columns - np.eye(d))
    if defect > 1e-7 or not np.allclose(target.conj().T @ target, np.eye(d), atol=1e-12, rtol=0):
        raise ValueError("non-isometric propagation or non-unitary target")
    block = columns[:d]
    raw = 1 - (np.linalg.norm(block)**2 + abs(np.vdot(target, block))**2) / (d * (d + 1))
    result = dict(error=float(np.linalg.norm(residual(columns, target))**2),
                  leakage=float(np.linalg.norm(columns[d:])**2 / d),
                  direct_subtraction=float(raw), isometry_defect=float(defect))
    if reference is not None:
        # 仅去掉统一的全局相位，用于比较两个传播子。保真度不经过拟合。
        phase = np.exp(-1j * np.angle(np.vdot(reference, columns)))
        result["delta_U"] = float(np.linalg.norm(phase * columns - reference) / np.sqrt(d))
    return result
