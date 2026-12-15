# -*- coding: utf-8 -*-
"""进程级 gmsh session 管理 (load_geo / build_gds / build_mesh 共用)。

为什么不是 initialize/finalize 每次一对: ``.geo`` 的 **Macro 定义是进程级
永久状态** —— finalize、``gmsh.clear()``、``gmsh.parser.clear()`` 都清不掉
(2026-08-24 实测), 而 include-guard 变量 (qlib.geo 的 ``_QLIB_INCLUDED``)
会被 finalize/clear 清掉 → 同一宏库二次解析必炸 "Redefinition of function"
(先 ``gmsh.parser.setNumber`` 预置 guard 变量则直接把 flex 扫描器弄挂)。

唯一稳健口径: 整个进程共用一个 session, **从不 finalize/clear**; 每次解析
进一个独立命名的新 model, 用完 remove —— parser 变量随 session 存活,
include guard 按作者本意生效, 模型之间互不污染。

代价: gmsh.option 是全局的 —— 每个调用点必须显式设置自己依赖的选项
(尤其 Mesh.Algorithm3D: HXT 回退会把它改掉, 下一次调用要复位)。
"""

from __future__ import annotations

import contextlib
import itertools
from pathlib import Path

from .errors import QuantumDslError

__all__ = ["geo_model", "place_faces", "source_label"]

_Z_TOL_UM = 1e-3

_counter = itertools.count()


def source_label(source) -> str:
    """错误信息 / 文件名里用的几何源标签: 路径原样, 版图取其 layout 文件名。"""
    if callable(source):
        return str(getattr(source, "path", getattr(source, "__name__", "layout")))
    return str(source)


def place_faces(gmsh, faces) -> None:
    """把金属面放到所在层的高度。``faces`` = ``[(面 tag, z_um)]``。

    几何都在 z = 0 平面里画, 高度由 meta ``layers.<id>.z_um`` 给出。已经画在该高度的面不动;
    画在其它高度或不水平的面报错。"""
    move: dict[float, list] = {}
    for t, z in faces:
        bb = gmsh.model.getBoundingBox(2, t)
        if max(abs(bb[2] - z), abs(bb[5] - z)) <= _Z_TOL_UM:
            continue
        if max(abs(bb[2]), abs(bb[5])) > _Z_TOL_UM:
            raise QuantumDslError(
                f"face {t} is drawn at z = {bb[2]:g} .. {bb[5]:g} um but its layer has z_um: {z:g} — "
                f"draw it at z = 0 (the layer table lifts it) or at the layer height")
        move.setdefault(z, []).append((2, t))
    for z, dimtags in move.items():
        gmsh.model.occ.translate(dimtags, 0, 0, z)
    if move:
        gmsh.model.occ.synchronize()


@contextlib.contextmanager
def geo_model(source):
    """把几何源写进一个一次性的新 model, 退出时移除该 model。

    ``source`` = ``.geo`` 路径 (merge) 或 **可调用** ``builder(gmsh)`` (版图编排器
    :class:`~quantum_dsl.layout.Layout`: 在当前 model 里重放全部步骤)。下游三个消费者
    (load_geo / build_gds / build_mesh) 只读 2D Physical 组, 对几何从哪来透明。"""
    path = None
    if not callable(source):
        path = Path(source)
        if not path.is_file():
            raise QuantumDslError(f"no such file: {path}")
    import gmsh  # 惰性: import 纯度

    if not gmsh.isInitialized():
        gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    name = f"qdsl_{next(_counter)}"
    gmsh.model.add(name)
    gmsh.model.setCurrent(name)
    try:
        if path is None:
            source(gmsh)
        else:
            try:
                gmsh.merge(str(path))
            except Exception as exc:
                raise QuantumDslError(f"gmsh cannot parse {path}: {exc}") from exc
        gmsh.model.occ.synchronize()
        yield gmsh
    finally:
        gmsh.model.setCurrent(name)
        gmsh.model.remove()
