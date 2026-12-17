# -*- coding: utf-8 -*-
"""quantum_dsl v4 — 超导量子芯片版图 DSL。

契约 = docs/SPEC.md, 可执行形式 = tests/。顶层 API 扁平 (函数表见 docs/architecture.md §5);
``import quantum_dsl`` 保持轻量 —— gmsh/gdstk 只在用到的函数里惰性 import
(契约「import 纯度」)。
"""

from __future__ import annotations

from .errors import QuantumDslError
from .units import parse_length, parse_quantity
from .geo import Geo, Physical, load_geo, parse_physical_name
from .meta import Meta, load_meta

__all__ = [
    "QuantumDslError",
    "parse_length", "parse_quantity",
    "Geo", "Physical", "load_geo", "parse_physical_name",
    "Meta", "load_meta",
]

# V4-3 物理内核 (纯 math, 不依赖 V4-2)
from .circuit_model import (ELEM_CHARGE, FLUX_QUANTUM_REDUCED, H_PLANCK, HBAR,
                            dispersive_shift_hz, resonator_lumped_lc,
                            solve_circuit_model, transmon_from_spectrum)
from .assemble import assemble
from .cpw import guided_wavelength, lumped_cpw

__all__ += [
    "ELEM_CHARGE", "FLUX_QUANTUM_REDUCED", "H_PLANCK", "HBAR",
    "solve_circuit_model", "resonator_lumped_lc", "dispersive_shift_hz", "transmon_from_spectrum",
    "assemble", "guided_wavelength", "lumped_cpw",
]

# V4-2 几何分叉 (gmsh/gdstk 惰性 import 在各函数内) + V4-4 cells + 版图 + V4-5 编排
from .gds import build_gds, render_gds_png
from .mesh import Mesh, build_mesh
from .palace import Cap, palace_config, parse_capacitance
from .cells import emit_geo, rounded_polygon
from .layout import Layout, Port, compile_layout
from .build import build, converge
from .tune import tune
# 门仿真 (SuperGrad / jax 惰性 import 在函数内)
from .gates import simulate_gates
from .codesign import codesign

__all__ += [
    "build_gds", "render_gds_png", "Mesh", "build_mesh", "Cap", "palace_config",
    "parse_capacitance", "rounded_polygon", "emit_geo", "build", "converge", "tune",
    "Layout", "Port", "compile_layout", "simulate_gates", "codesign",
]
