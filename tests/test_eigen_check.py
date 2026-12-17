# -*- coding: utf-8 -*-
"""tools/eigen_check.py: 静电 LOM vs Palace 本征模交叉验证 (冲刺工具, 不是契约)。

快测只查 config 生成、闭式与 run() 的流程 (Palace 换成假脚本); live 用例 ``QDSL_RUN_PALACE=1`` 开闸
(two_pads_eigen 80/8, 静电 + 本征模各一次, np 4 约 1–2 min)。"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import EXAMPLES, LIVE_MAXWELL_GOLDEN, ROOT, live

sys.path.insert(0, str(ROOT / "tools"))
import eigen_check as E  # noqa: E402

META = EXAMPLES / "two_pads_eigen.meta.yaml"
_MESH = SimpleNamespace(
    path=Path("eigen.msh"), labels=("A", "B", "port_Q"),
    boundary_groups={"outer": 1}, domain_groups={"substrate": 2, "vacuum": 3},
    conductor_groups={"A": 4, "B": 5, "port_Q": 6},
    conductor_bbox_um={"A": (-120, -40, -40, 40), "B": (40, -40, 120, 40), "port_Q": (-40, -5, 40, 5)})


def _cfg(tmp_path, outer):
    from quantum_dsl import load_meta
    return E.eigen_config(_MESH, load_meta(META), [("port_Q", 10e-9)], tmp_path / "eig.json",
                          outer=outer, n_modes=2, target_ghz=9.7)


def test_eigen_config_pec_box(tmp_path):
    cfg = _cfg(tmp_path, "pec")
    assert cfg["Problem"]["Type"] == "Eigenmode"
    assert cfg["Model"]["L0"] == 1e-6                     # 唯一 µm→m 换算点, 与静电同
    assert cfg["Solver"]["Order"] == 2
    assert cfg["Boundaries"]["PEC"]["Attributes"] == [4, 5, 1]   # 导体 + 盒壁 (↔ 静电接地盒)
    assert cfg["Boundaries"]["LumpedPort"] == [
        {"Index": 1, "L": 10e-9, "Attributes": [6], "Direction": "+X"}]
    assert "Absorbing" not in cfg["Boundaries"]
    assert cfg["Solver"]["Eigenmode"] == {"N": 2, "Target": 9.7, "Save": 0}
    assert (tmp_path / "eig.json").is_file()


def test_eigen_config_outer_modes(tmp_path):
    pmc = _cfg(tmp_path, "pmc")["Boundaries"]               # 自然边界 ↔ 静电 open (ZeroCharge)
    assert pmc["PEC"]["Attributes"] == [4, 5] and "Absorbing" not in pmc
    ab = _cfg(tmp_path, "absorbing")["Boundaries"]
    assert ab["Absorbing"] == {"Attributes": [1], "Order": 1} and ab["PEC"]["Attributes"] == [4, 5]
    with pytest.raises(Exception, match="outer"):
        _cfg(tmp_path, "open")


def test_flip_chip_carrier(tmp_path):
    """倒装芯片: 网格里每个体区域都有材料, ε_r 按该区域实际所在的高度核对 (载片 z = 10–110 µm); 层表里载片层写在前面时,
    结的端口面仍与焊盘同在 z = 0。缺了载片材料或端口面离开焊盘, 算出的频率都是错的。"""
    import gmsh

    from quantum_dsl import build_mesh, load_meta
    rect = lambda v, x, w, y, h, name: (f"{v} = news; Rectangle({v}) = {{{x}, {y}, 0, {w}, {h}}};\n"
                                        f'Physical Surface("{name}") = {{{v}}};\n')
    (tmp_path / "f.geo").write_text('SetFactory("OpenCASCADE");\n' + rect("a", -120, 80, -40, 80, "metal::ta::A::pad")
                                    + rect("b", 40, 80, -40, 80, "metal::ta::B::pad")
                                    + rect("g", -150, 300, -80, 160, "ground::cg::G::sheet")
                                    + rect("j", -40, 80, -5, 10, "jj::jj::Q::jj"), encoding="utf-8")
    (tmp_path / "f.meta.yaml").write_text("""\
schema: quantum-dsl/meta/1
geo: f.geo
layers: {cg: {kind: conductor, z_um: 10}, ta: {kind: conductor}, jj: {kind: junction}}
materials:
  substrate: {eps_r: 10.0, thickness_um: 100}
  carrier: {eps_r: 11.45, thickness_um: 100, gap_um: 10}
airbox: {top_um: 200, bottom_um: 200, side_um: 80}
mesh: {max_size_um: 80, min_size_um: 20}
circuit_model: {qubits: [{name: Q, islands: [A, B], L_J: 10nH}]}
""", encoding="utf-8")
    m = load_meta(tmp_path / "f.meta.yaml")
    mesh = build_mesh(E.port_source(m)[0], m, tmp_path / "f.msh")
    cfg = E.eigen_config(mesh, m, [("port_Q", 10e-9)], tmp_path / "eig.json", outer="pec", n_modes=1, target_ghz=9.7)
    eps = {a: mat["Permittivity"] for mat in cfg["Domains"]["Materials"] for a in mat["Attributes"]}
    assert cfg["Boundaries"]["LumpedPort"][0]["Direction"] == "+X"

    gmsh.model.add("readback")
    gmsh.merge(str(mesh.path))
    span = {}
    for dim, tag in gmsh.model.getPhysicalGroups():
        z = gmsh.model.mesh.getNodesForPhysicalGroup(dim, tag)[1][2::3]
        span[dim, tag] = (round(float(min(z)), 3), round(float(max(z)), 3))
    gmsh.model.remove()
    assert {span[3, a]: e for a, e in eps.items()} == {(-100, 0): 10.0, (10, 110): 11.45, (-200, 200): 1.0}
    assert set(eps) == {tag for dim, tag in span if dim == 3}
    assert span[2, mesh.conductor_groups["port_Q"]] == span[2, mesh.conductor_groups["A"]] == (0, 0)


def test_port_direction():
    pads = [(-120, -40, -40, 40), (40, -40, 120, 40)]
    assert E.port_direction((-40, -5, 40, 5), pads) == "+X"
    # xmon 结: 2 µm 宽跨 32 µm 缝, 另一侧是 ground 片 (没有 bbox), 只靠岛
    assert E.port_direction((-1, 170, 1, 202), [(-170, -170, 170, 170)]) == "+Y"
    # two_pads_eigen_leads: 4 µm 沿电流 × 10 µm 宽, 结面长边不是电流方向
    leads = [(-120, -40, -2, 40), (2, -40, 120, 40)]
    assert E.port_direction((-2, -5, 2, 5), leads) == "+X"
    for bad in ([], [(-60, -60, 60, 60)], leads[:1] + [(-50, 5, 50, 40)]):   # 无相接 / 凹形岛盖住 / 说法不一
        with pytest.raises(Exception, match="--direction"):
            E.port_direction((-2, -5, 2, 5), bad)


def test_direction_override(tmp_path):
    from quantum_dsl import load_meta
    cfg = E.eigen_config(_MESH, load_meta(META), [("port_Q", 10e-9)], tmp_path / "eig.json",
                         outer="pec", n_modes=1, target_ghz=9.7, direction="+Y")
    assert cfg["Boundaries"]["LumpedPort"][0]["Direction"] == "+Y"


def test_closed_forms():
    from quantum_dsl.circuit_model import ELEM_CHARGE, H_PLANCK, solve_circuit_model
    # E_J ↔ L_J 往返: E_J/h = 12 GHz ↔ L_J = (ħ/2e)²/E_J ≈ 13.62 nH
    l_j = E.l_j_henry({"name": "Q1", "E_J": 12e9})
    assert l_j == pytest.approx(13.6206e-9, rel=1e-4)
    # LOM 线性频率 = 1/(2π√(L C_Σ)); two_pads golden C、10 nH 跨 A–B (浮动): C_Σ = C_m + C_a C_b/(C_a + C_b)
    m = solve_circuit_model(("A", "B"), LIVE_MAXWELL_GOLDEN,
                            [{"name": "Q", "islands": ["A", "B"], "L_J": 10e-9}])
    q = m.qubits[0]
    ca, cb = (sum(r) for r in LIVE_MAXWELL_GOLDEN)
    assert q.C_sigma_fF == pytest.approx(1.9472 + ca * cb / (ca + cb), rel=1e-9)
    f_p = E.lom_linear_ghz(q.E_C_GHz, q.E_J_GHz)
    assert f_p == pytest.approx(1 / (2 * math.pi * math.sqrt(10e-9 * q.C_sigma_fF * 1e-15)) / 1e9,
                                rel=1e-9)
    # EPR 一阶 α: 单模单结 p = 1 → 恰为 −E_C (与 LOM 同一阶)
    alpha = E.epr_alpha_hz(f_p * 1e9, [1.0], [q.E_J_GHz * 1e9])
    assert alpha == pytest.approx(-q.E_C_GHz * 1e9, rel=1e-9)
    assert q.E_C_GHz * 1e9 == pytest.approx(ELEM_CHARGE ** 2 / (2 * q.C_sigma_fF * 1e-15) / H_PLANCK)


def test_epr_numdiag_matches_charge_basis():
    """pyEPR 口径的 Fock 基数值对角化 (cos 截到 φ¹⁰), p = 1 单结 = transmon: 对电荷基精确解。"""
    from quantum_dsl.circuit_model import H_PLANCK, transmon_levels_hz
    ec, ej = 0.2e9, 12e9                                  # E_J/E_C = 60 (xmon 量级)
    f01, f12 = E.epr_levels_hz(math.sqrt(8 * ec * ej), [1.0], [ej])
    g01, g12 = transmon_levels_hz(ec * H_PLANCK, ej * H_PLANCK)
    assert f01 == pytest.approx(g01, rel=1e-6)
    assert f12 - f01 == pytest.approx(g12 - g01, rel=1e-3)
    with pytest.raises(Exception, match="unbounded"):
        E.epr_levels_hz(1e9, [1.0], [ej], cos_order=8)


FAKE_PALACE = """#!{py}
import json, pathlib, sys
cfg = json.loads(pathlib.Path(sys.argv[-1]).read_text())
with open("calls", "a") as fh:
    fh.write(sys.argv[-1] + "\\n")
if pathlib.Path("fail").exists():
    sys.exit("boom")
out = pathlib.Path(cfg["Problem"]["Output"])
out.mkdir(exist_ok=True)
if cfg["Problem"]["Type"] == "Electrostatic":
    (out / "terminal-C.csv").write_text("i, C1, C2\\n" + "".join(
        f"{{i + 1}}, " + ", ".join(str(v * 1e-15) for v in r) + "\\n" for i, r in enumerate({c})))
else:
    (out / "eig.csv").write_text("m, Re{{f}} (GHz), Q\\n1, 12.5, 1e9\\n")
    (out / "port-EPR.csv").write_text("m, p[1]\\n1, 0.99\\n")
"""


def test_run_with_fake_palace(tmp_path, monkeypatch):
    """run() 全流程, Palace 换成只写 CSV 的假脚本: 两次求解同阶, 短端口方向, 失败的求解不被 --reuse 当成完成。"""
    fake = tmp_path / "palace"
    fake.write_text(FAKE_PALACE.format(py=sys.executable, c=LIVE_MAXWELL_GOLDEN))
    fake.chmod(0o755)
    monkeypatch.setenv("PALACE_BIN", str(fake))
    out = tmp_path / "out"

    def run(**kw):
        (out / "calls").unlink(missing_ok=True)
        s = E.run(EXAMPLES / "two_pads_eigen_leads.meta.yaml", out, scale=4.0, n_rank=1, **kw)
        return s, (out / "calls").read_text().split() if (out / "calls").is_file() else []

    s, calls = run(order=1)                                  # meta 里是 order: 2
    cfgs = [json.loads((out / f).read_text()) for f in ("es.json", "eig.json")]
    assert [c["Solver"]["Order"] for c in cfgs] == [1, 1] and s["order"] == 1
    assert cfgs[1]["Boundaries"]["LumpedPort"][0]["Direction"] == "+X"
    assert calls == ["es.json", "eig.json"]
    assert run(order=1, reuse=True)[1] == []
    (out / "fail").touch()                                   # 重跑失败, 上次的 postpro 还在
    with pytest.raises(Exception, match="es.failed.log"):
        run(order=1)
    (out / "fail").unlink()
    assert run(order=1, reuse=True)[1] == ["es.json"]        # 静电要重跑; 本征模上次成功且输入没变
    s, calls = run(reuse=True)                               # 阶数变了: 两个都不能复用
    assert calls == ["es.json", "eig.json"] and s["order"] == 2


def test_amr_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("PALACE_BIN", "/bin/false")           # 没拦住时也不要真跑 Palace
    meta = tmp_path / "amr.meta.yaml"
    meta.write_text(META.read_text(encoding="utf-8").replace("geo: ", f"geo: {EXAMPLES}/")
                    .replace("order: 2", "order: 2, amr: {max_its: 1}"), encoding="utf-8")
    with pytest.raises(Exception, match="solver.amr"):
        E.run(meta, tmp_path)


@live
def test_two_pads_eigen_vs_lom(tmp_path):
    """同网格 (80/8, order 2, PEC 盒) 静电 LOM 线性 f_p 与本征模 f 差 <2%, 结 EPR > 0.95。
    2026-10-29 实测见 build/sprint/eigen.md。"""
    s = E.run(META, tmp_path, scale=2.0, n_rank=4)
    (q,) = s["qubits"]
    assert abs(q["rel_f_eig_vs_lom"]) < 0.02
    assert q["epr"] > 0.95
