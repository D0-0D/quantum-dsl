# -*- coding: utf-8 -*-
"""前端: 单位、.geo 加载、meta.yaml 加载、参数化 cell。"""
from __future__ import annotations

import math

import pytest

from conftest import EXAMPLES, SUNG_META, TWO_PADS_META


# ---------------------------------------------------------------- 单位
def test_parse_length_to_um():
    """契约「单位」: 长度 → µm。裸数 = µm; 字符串须带长度单位; 垃圾一律 raise。"""
    from quantum_dsl import QuantumDslError, parse_length
    assert parse_length(5) == 5.0
    assert parse_length("5um") == 5.0
    assert parse_length("0.5mm") == 500.0
    assert parse_length("250nm") == pytest.approx(0.25)
    assert parse_length("1cm") == 10000.0
    assert parse_length("0.001m") == 1000.0
    # 1e400 溢出成 inf; 1e305 m 本身有限, 换成 µm 才溢出
    for bad in ("abc", "5parsec", "", None, True, [1], "1e400um", "-1e400um", "1e305m", float("inf")):
        with pytest.raises(QuantumDslError):
            parse_length(bad)


def test_parse_quantity_to_si_requires_unit():
    """契约「单位」: 物理量 → SI, **必须带单位** (裸数没有量纲)。"""
    from quantum_dsl import QuantumDslError, parse_quantity
    assert parse_quantity("10nH") == pytest.approx(1e-8)
    assert parse_quantity("3fF") == pytest.approx(3e-15)
    assert parse_quantity("2GHz") == pytest.approx(2e9)
    assert parse_quantity("20ns") == pytest.approx(2e-8)
    for bad in ("10", "1e400nH", "1e300THz"):
        with pytest.raises(QuantumDslError):
            parse_quantity(bad)


def test_overflowing_numbers_are_rejected(tmp_path):
    """PyYAML 把 ``1e400`` 读成字符串, float() 再溢出成 inf。mesh.max_size_um 因此会无声地生成只有几百个单元的网格;
    codesign.tol 会让收敛判据恒成立。"""
    from dataclasses import replace
    from quantum_dsl import QuantumDslError, build_mesh, load_meta
    m = load_meta(TWO_PADS_META)
    for sec, key in (("mesh", "max_size_um"), ("airbox", "side_um")):
        with pytest.raises(QuantumDslError, match=f"{key} must be finite"):
            build_mesh(m.geo_path, replace(m, **{sec: {**getattr(m, sec), key: "1e400"}}), tmp_path / "x.msh")
    src = (EXAMPLES / "xmon_pair_xy.meta.yaml").read_text(encoding="utf-8")
    for tol in ("1e400%", "-3%", "x%"):
        bad = tmp_path / "bad.meta.yaml"
        bad.write_text(src.replace("max_rounds: 4\n  tol: 3%", f"max_rounds: 4\n  tol: {tol}"), encoding="utf-8")
        with pytest.raises(QuantumDslError, match="positive percentage"):
            load_meta(bad)


# ---------------------------------------------------------------- .geo
def test_load_geo_two_pads():
    """契约「.geo 加载」: 四段 Physical 名解析 + µm 包围盒。"""
    from quantum_dsl import load_geo
    geo = load_geo(EXAMPLES / "two_pads.geo")
    assert {p.name for p in geo.physicals} == {"metal::1::A::pad", "metal::1::B::pad"}
    pad_a = next(p for p in geo.physicals if p.component == "A")
    assert (pad_a.role, pad_a.layer, pad_a.primitive) == ("metal", 1, "pad")
    assert geo.bbox_um == pytest.approx((-120.0, -40.0, 120.0, 40.0))


def test_load_geo_rejects_malformed_physical_name(tmp_path):
    """契约「.geo 加载」: 不合 role::layer::component::primitive 约定的名字 raise。"""
    from quantum_dsl import QuantumDslError, load_geo
    bad = tmp_path / "bad.geo"
    bad.write_text(
        'SetFactory("OpenCASCADE");\n'
        'r = news; Rectangle(r) = {0, 0, 0, 10, 10};\n'
        'Physical Surface("pad_without_role_segments") = { r };\n',
        encoding="utf-8")
    with pytest.raises(QuantumDslError):
        load_geo(bad)


# ---------------------------------------------------------------- meta
def test_load_meta_two_pads():
    """契约「meta 加载」: 扁平词汇逐字段; circuit_model 的结参数加载时解析成 SI。"""
    from quantum_dsl import load_meta
    meta = load_meta(TWO_PADS_META)
    assert meta.geo_path == EXAMPLES / "two_pads.geo"
    assert meta.materials["substrate"]["eps_r"] == pytest.approx(11.45)
    assert meta.materials["substrate"]["thickness_um"] == pytest.approx(100)
    assert meta.airbox["side_um"] == pytest.approx(80)
    assert meta.mesh["max_size_um"] == pytest.approx(40)
    assert meta.solver == {"type": "electrostatic", "order": 2}
    assert meta.gds["by_role"]["metal"]["layer"] == 1
    qubits = meta.circuit_model["qubits"]
    assert [q["name"] for q in qubits] == ["A", "B"]
    assert qubits[0]["island"] == "A"
    assert qubits[0]["L_J"] == pytest.approx(1e-8)      # "10nH" → 亨利


def test_load_meta_rejects_unknown_key_and_wrong_schema(tmp_path):
    """契约「meta 加载」: 未知顶层键 (typo) 与错 schema 都不静默。"""
    from quantum_dsl import QuantumDslError, load_meta
    bad = tmp_path / "bad.meta.yaml"
    bad.write_text("schema: quantum-dsl/meta/1\ngeo: x.geo\ntypo_key: 1\n",
                   encoding="utf-8")
    with pytest.raises(QuantumDslError):
        load_meta(bad)
    bad.write_text("schema: qiskit-metal/design-dsl/3\ngeo: x.geo\n",
                   encoding="utf-8")
    with pytest.raises(QuantumDslError):
        load_meta(bad)


def test_load_meta_targets_flattened_and_strict(tmp_path):
    """契约「targets」: 展平成 (对象, 字段) 条目, tol 只收百分比; 含糊或拼错一律 raise。"""
    from quantum_dsl import QuantumDslError, load_meta
    t = load_meta(SUNG_META).targets
    assert t["checks"][0] == {"qubit": "QB1", "field": "C_sigma_fF", "expected": 99.3, "tol": 0.08}
    assert t["checks"][-1] == {"pair": ["QB2", "CPLR"], "field": "beta", "expected": 0.0342, "tol": 0.2}
    assert load_meta(TWO_PADS_META).targets == {}
    bad = tmp_path / "bad.meta.yaml"
    for body in ("qubits: {A: {C_sigma_fF: 25, tol: 8}}",         # 裸数 tol: 8% 还是 800%?
                 "qubits: {A: {C_sigma_fF: 25}}",                  # 没 tol
                 "qubits: {A: {C_sigma: 25, tol: 8%}}",            # 字段名不带单位 = 拼错
                 "qubits: {A: {C_sigma_fF: 0, tol: 8%}}",          # 相对偏差无定义
                 "qubits: {A: {C_sigma_fF: 25fF, tol: 8%}}",       # 单位在键名里, 值是裸数
                 "couplings: [{pair: [A], beta: 0.1, tol: 8%}]",
                 "couplings: [{pair: [A, B], C_sigma_fF: 25, tol: 8%}]",
                 "qubit: {A: {C_sigma_fF: 25, tol: 8%}}",
                 "source: only"):
        bad.write_text(f"schema: quantum-dsl/meta/1\ngeo: x.geo\ntargets: {{{body}}}\n",
                       encoding="utf-8")
        with pytest.raises(QuantumDslError, match="targets"):
            load_meta(bad)



def test_load_meta_readout_targets_and_tune_strict(tmp_path):
    """契约「读出链路」/「tune」/「门仿真」: circuit_model 只收 qubits / resonators / ports / floating 且量纲解析成 SI;
    targets 多 resonators / readout 段; tune 是方阵 (旋钮 param 与 target 各唯一, target 必须是一条核对项),
    几何旋钮必须给比例律 law, 结旋钮不收 law; gates 按 kind 查键, 时长只收秒量纲 (20GHz / 裸数 raise)。"""
    from quantum_dsl import QuantumDslError, load_meta
    head = "schema: quantum-dsl/meta/1\ngeo: x.geo\n"
    tgt = ("targets: {qubits: {Q1: {f01_exact_GHz: 5, anharmonicity_exact_MHz: -220, tol: 1%}},"
           " resonators: {R1: {f_r_GHz: 7, tol: 0.5%}}, readout: [{pair: [Q1, R1], chi_MHz: -0.5, tol: 10%}]}\n")
    ok = tmp_path / "ok.meta.yaml"
    ok.write_text(head + "circuit_model: {resonators: [{name: R1, net: F0, f_r: 7GHz, Z0: 50Ohm, mode: quarter_wave}],"
                  " ports: [{name: feed, net: FL, R: 25Ohm}], floating: [X]}\n" + tgt
                  + "tune: {knobs: [{param: Q1.arm_L, target: Q1.anharmonicity_exact_MHz, law: -1},"
                    " {param: Q1.E_J, target: Q1.f01_exact_GHz}, {param: R1.length.f_r, target: R1.f_r_GHz, law: 1}]}\n",
                  encoding="utf-8")
    m = load_meta(ok)
    assert m.circuit_model["resonators"][0]["f_r"] == 7e9 and m.circuit_model["ports"][0]["R"] == 25.0
    gates = tmp_path / "gates.meta.yaml"                   # 契约「门仿真」: 时长 → ns, levels / ramp 有默认
    gates.write_text(head + "gates: [{name: X1, kind: x_drag, qubit: Q1, t_gate: 20ns},"
                     " {name: CX, kind: cr, control: Q1, target: Q2, t_gate: 0.24us, levels: 4, max_error: 1e-3}]\n",
                     encoding="utf-8")
    assert load_meta(gates).gates == [
        {"name": "X1", "kind": "x_drag", "qubit": "Q1", "t_gate_ns": pytest.approx(20.0), "levels": 5},
        {"name": "CX", "kind": "cr", "control": "Q1", "target": "Q2", "t_gate_ns": pytest.approx(240.0),
         "levels": 4, "ramp_ns": pytest.approx(20.0), "max_error": 1e-3}]
    assert m.targets["checks"][-1] == {"readout": ["Q1", "R1"], "field": "chi_MHz", "expected": -0.5, "tol": 0.1}
    k = m.tune["knobs"]
    assert [(x["step"], x["path"], x["law"]) for x in k] == [("Q1", "arm_L", -1.0), ("Q1", "E_J", None),
                                                             ("R1", "length.f_r", 1.0)]
    assert m.tune["max_iter"] == 8 and m.tune["damping"] == 1.0
    per = tmp_path / "per.meta.yaml"                       # tol 逐字段: 同一个腔 f_r 紧、κ 松
    per.write_text(head + "targets: {resonators: {R1: {f_r_GHz: 7, kappa_MHz: 0.4,"
                   " tol: {f_r_GHz: 0.2%, kappa_MHz: 5%}}}}\n", encoding="utf-8")
    assert [(c["field"], c["tol"]) for c in load_meta(per).targets["checks"]] == [("f_r_GHz", 0.002),
                                                                                  ("kappa_MHz", 0.05)]
    bad = tmp_path / "bad.meta.yaml"
    for body, match in (
            ("circuit_model: {resonator: []}\n", "unknown key"),
            ("gates: [{name: X, kind: x_drag, qubit: Q1, t_gate: 20GHz}]\n", "positive duration"),
            ("gates: [{name: X, kind: x_drag, qubit: Q1, t_gate: 20}]\n", "positive duration"),
            ("gates: [{name: X, kind: x_drag, qubit: Q1, t_gate: 20ns, ramp: 5ns}]\n", "unknown key"),
            ("gates: [{name: X, kind: x_gate, qubit: Q1, t_gate: 20ns}]\n", "needs kind"),
            ("gates: [{name: X, kind: cr, control: Q1, target: Q1, t_gate: 200ns}]\n", "distinct"),
            ("gates: [{name: X, kind: cr, control: Q1, target: Q2, t_gate: 30ns}]\n", "ramp must be"),
            ("gates: [{name: X, kind: x_drag, qubit: Q1, t_gate: 20ns, levels: 2}]\n", "levels"),
            ("gates: [{name: X, kind: x_drag, qubit: Q1, t_gate: 20ns, max_error: 2}]\n", "max_error"),
            ("gates: [{name: X, kind: x_drag, qubit: Q1, t_gate: 20ns},"
             " {name: X, kind: x_drag, qubit: Q2, t_gate: 20ns}]\n", "unique"),
            ("targets: {resonators: {R1: {f_r_GHz: 7, kappa_MHz: 0.4, tol: {f_r_GHz: 1%}}}}\n", "per-quantity tol"),
            (tgt + "tune: {knobs: [{param: Q1.arm_L, target: Q1.f01_GHz, law: -1}]}\n", "not a targets check"),
            (tgt + "tune: {knobs: [{param: Q1.arm_L, target: Q1.f01_exact_GHz}]}\n", "needs law"),
            (tgt + "tune: {knobs: [{param: Q1.E_J, target: Q1.f01_exact_GHz, law: 0.5}]}\n", "law is not used"),
            (tgt + "tune: {knobs: [{param: Q1.arm_L, target: Q1.f01_exact_GHz, law: -1},"
                   " {param: Q1.arm_w, target: Q1.f01_exact_GHz, law: -1}]}\n", "square system"),
            ("tune: {knobs: [{param: Q1.E_J, target: Q1.f01_exact_GHz}]}\n", "needs a targets"),
            (tgt + "tune: {knobs: [{param: Q1.E_J, target: Q1.f01_exact_GHz}], damping: 2}\n", "damping")):
        bad.write_text(head + body, encoding="utf-8")
        with pytest.raises(QuantumDslError, match=match):
            load_meta(bad)

# ---------------------------------------------------------------- cells
def test_rounded_polygon_area():
    """契约「圆角 cell」: 100×100 方 + r=10 圆角 → 面积 10000 − (4−π)·r² (采样内接, 容 1%)。"""
    from quantum_dsl import rounded_polygon
    pts = rounded_polygon([(0, 0), (100, 0), (100, 100), (0, 100)], radius_um=10.0)
    assert len(pts) > 8            # 角上有采样点, 不再是 4 顶点
    area = 0.5 * abs(sum(x1 * y2 - x2 * y1
                         for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1])))
    assert area == pytest.approx(10000.0 - (4.0 - math.pi) * 100.0, rel=0.01)


def test_emit_geo_roundtrip(tmp_path):
    """契约「圆角 cell」: emit 的 .geo 必须能被 load_geo 回读 (物理名契约闭环)。"""
    from quantum_dsl import emit_geo, load_geo
    text = emit_geo([{"component": "Q1", "layer": 1, "role": "metal",
                      "points": [(0, 0), (100, 0), (100, 100), (0, 100)],
                      "corner_radius_um": 10.0}])
    assert 'Physical Surface("metal::1::Q1::' in text
    p = tmp_path / "cells.geo"
    p.write_text(text, encoding="utf-8")
    (phys,) = load_geo(p).physicals
    assert (phys.component, phys.role) == ("Q1", "metal")
