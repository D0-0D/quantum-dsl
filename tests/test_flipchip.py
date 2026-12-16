# -*- coding: utf-8 -*-
"""倒装芯片的多高度导体层 (契约「倒装芯片」): 层高度的取值、按高度的短路检查、载片地、网格落面、
载片走线的介质、浮动比特对端口的衰减。参考值来自几何面积、平板电容与电路闭式。"""
from __future__ import annotations

import math
import textwrap

import pytest
import yaml

from conftest import EXAMPLES, live

EPS0 = 8.8541878128e-12
LAYERS = {"ta": {"kind": "conductor", "gds": [1, 0]},
          "cpw": {"kind": "conductor", "gds": [2, 0], "z_um": 10},
          "cg": {"kind": "conductor", "gds": [3, 0], "z_um": 10}}


def _chip(tmp_path, steps, ground="none", layers=LAYERS, mesh="{max_size_um: 200, min_size_um: 20}", extra=""):
    """tmp_path 里写一份 layout + meta, 返回 Meta。"""
    from quantum_dsl import load_meta
    (tmp_path / "c.layout.yaml").write_text(
        f"schema: quantum-dsl/layout/1\ntemplates: [{EXAMPLES / 'lib'}]\nsteps:\n"
        + textwrap.indent(textwrap.dedent(steps).strip(), "  ") + f"\nground: {ground}\n", encoding="utf-8")
    p = tmp_path / "c.meta.yaml"
    p.write_text(textwrap.dedent(f"""\
        schema: quantum-dsl/meta/1
        layout: c.layout.yaml
        layers: {yaml.safe_dump(layers, default_flow_style=True, width=1000).strip()}
        materials:
          substrate: {{eps_r: 10.0, thickness_um: 430}}
          carrier: {{eps_r: 11.45, thickness_um: 300, gap_um: 10}}
        airbox: {{top_um: 400, bottom_um: 500, side_um: 150}}
        mesh: {mesh}
        """) + extra, encoding="utf-8")
    return load_meta(p)


PAD = "- {{template: pad, name: {n}, layers: {{metal: {lay}}}, at: {at}, params: {{w: {w}, h: {w}, gap: {gap}}}}}\n"


def _pad(n, lay, at=(0, 0), w=80, gap=0):
    return PAD.format(n=n, lay=lay, at=list(at), w=w, gap=gap)


def test_layer_height_must_be_a_chip_surface(tmp_path):
    """z_um 只能是 0 或 carrier.gap_um; 省略 = 0。"""
    from quantum_dsl import QuantumDslError
    m = _chip(tmp_path, _pad("A", "ta"))
    assert m.layer_z_um("ta") == 0 and m.layer_z_um("cpw") == 10 and "z_um" not in m.layers["ta"]
    for bad in (5, -10, "10um", True, math.nan):
        with pytest.raises(QuantumDslError, match="z_um must be 0"):
            _chip(tmp_path, _pad("A", "ta"), layers={"ta": {"kind": "conductor", "z_um": bad}})


def test_shorts_are_checked_per_height(tmp_path):
    """上下重叠的两片金属不短路; 同一高度的两个层相碰是短路。"""
    from quantum_dsl import QuantumDslError, compile_layout
    compile_layout(_chip(tmp_path, _pad("A", "ta") + _pad("B", "cpw", (20, 0))))
    with pytest.raises(QuantumDslError, match="same z_um.*short"):
        compile_layout(_chip(tmp_path, _pad("A", "cg") + _pad("B", "cpw", (20, 0))))


def test_carrier_ground_sheet_gds_and_mesh_planes(tmp_path):
    """载片地的外框取全部金属 (比特片上的 A 在内), 只减本层的槽; GDS 两层各自成图; 网格里 A 的面在 z = 0、
    P 与地在 z = 10; 载片上没有金属时也能铺整片地。预览图里比特片金属压在载片金属上面。"""
    import gdstk
    import gmsh
    from PIL import Image

    from quantum_dsl import build, build_gds, compile_layout
    sheet = "{sheet: {layer: cpw, margin_um: 50}}"
    m = _chip(tmp_path, _pad("A", "ta", (300, 0), w=100, gap=10) + _pad("P", "cpw", gap=10), sheet)
    r = build(m, tmp_path / "out")
    (cell,) = gdstk.read_gds(str(r["gds"])).top_level()
    area = {lay: sum(p.area() for p in cell.polygons if p.layer == lay) for lay in (1, 2)}
    assert area[1] == pytest.approx(100 ** 2)
    assert area[2] == pytest.approx((390 + 100) * 200 - 100 ** 2 + 80 ** 2)      # 外框 − P 的槽 + P; A 的槽在另一层, 不减
    img = Image.open(r["gds_png"])
    s = img.size[0] / 490
    px = lambda x, y: img.getpixel((int((x + 90) * s), int((100 - y) * s)))
    assert px(300, 0) == (225, 225, 225) and px(0, 0) == px(150, 0) == (104, 122, 150) and px(45, 0) == (60, 60, 66)

    gmsh.model.add("readback")
    gmsh.merge(str(r["mesh"]))
    heights = {}
    for dim, tag in gmsh.model.getPhysicalGroups(2):
        _, xyz = gmsh.model.mesh.getNodesForPhysicalGroup(dim, tag)
        heights[gmsh.model.getPhysicalName(dim, tag)] = {round(z, 6) for z in xyz[2::3]}
    gmsh.model.remove()
    assert heights["A"] == {0.0} and heights["P"] == heights["ground"] == {10.0}

    solid = _chip(tmp_path, _pad("A", "ta"), sheet)
    (cell,) = gdstk.read_gds(str(build_gds(compile_layout(solid), solid, tmp_path / "s.gds"))).top_level()
    assert sum(p.area() for p in cell.polygons if p.layer == 2) == pytest.approx(180 ** 2)


def test_geo_route_lifts_faces_and_rejects_other_heights(tmp_path):
    """手写 .geo: 面画在 z = 0 时按层表抬高, 已画在层高度的不动, 画在别处报错; 载片走线的 block 求解报错。"""
    from dataclasses import replace

    from quantum_dsl import QuantumDslError, build, build_mesh
    m = _chip(tmp_path, _pad("A", "ta"))

    def draw(z_p):
        def _draw(gmsh):
            for x, z, name in ((0, 0, "metal::ta::A::pad"), (0, z_p, "metal::cpw::P::pad")):
                t = gmsh.model.occ.addRectangle(x, 0, z, 60, 60)
                gmsh.model.occ.synchronize()
                gmsh.model.addPhysicalGroup(2, [t], name=name)
        return _draw
    a, b = (build_mesh(draw(z), m, tmp_path / f"{z}.msh") for z in (0, 10))
    assert a.labels == b.labels == ("A", "P") and a.num_cells == b.num_cells
    with pytest.raises(QuantumDslError, match="its layer has z_um: 10"):
        build_mesh(draw(7), m, tmp_path / "bad.msh")
    with pytest.raises(QuantumDslError, match="carrier ground plane"):
        build(replace(m, extract={"blocks": [{"name": "x", "components": ["A"]}]}), tmp_path / "b")


def test_carrier_route_uses_carrier_dielectric(tmp_path):
    """载片层上的定长路由用载片的 ε_r 与厚度算 λ_g, 比特片层上的用衬底。"""
    from quantum_dsl import compile_layout, guided_wavelength
    route = ("{p}- {{template: cpw_meander, name: R, from: A.E, to: T.T, params: {{gap: 6}}, layers: {{metal: {lay}}}, "
             "length: {{mode: quarter_wave, f_r: 7GHz, film_nm: 200}}}}\n")
    for lay, eps, h in (("ta", 10.0, 430e-6), ("cpw", 11.45, 300e-6)):
        pads = _pad("A", lay, w=10) + (f"- {{template: feed_tap, name: T, at: [1000, 0], layers: {{metal: {lay}}}}}\n")
        lo = compile_layout(_chip(tmp_path, route.format(p=pads, lay=lay)))
        (sub,) = lo.subsystems
        ref = guided_wavelength(7e9, 10e-6, 6e-6, h, 200e-9, eps_r=eps).lambda_g * 1e6
        assert sub["lambda_g_um"] == pytest.approx(ref, rel=1e-12)


def test_port_decay_of_a_floating_qubit_eliminates_the_common_mode():
    """浮动比特两岛对地 (含端口) 52、41 fF, 互容 30 fF, 到端口 2、1 fF。总电荷为零时端口只经
    c̃ = (2·41 − 1·52)/93 fF 驱动差模, Γ = ω²c̃²R/C_Σ; 与 voltage_drive 的电压系数 η = c̃/C_Σ 一致。
    两岛耦合按对地电容成比例时差模不受驱动, T1 为无穷大。"""
    from quantum_dsl import solve_circuit_model
    from quantum_dsl.drive import voltage_drive

    def solve(ap, bp):
        c = [[50 + ap + 30, -30, -ap], [-30, 40 + bp + 30, -bp], [-ap, -bp, 100.0]]
        return c, solve_circuit_model("abp", c, [{"name": "Q", "islands": ["a", "b"], "L_J": 10e-9}],
                                      ports=[{"name": "f", "net": "p", "R": 25.0}]).qubits[0]
    c, q = solve(2, 1)
    c_sigma, ct = 30 + 52 * 41 / 93, (2 * 41 - 52) / 93
    w = 2 * math.pi * q.f01_exact_GHz * 1e9
    assert q.C_sigma_fF == pytest.approx(c_sigma, rel=1e-12)
    assert q.T1_port_us == pytest.approx(1e6 * c_sigma * 1e-15 / (w ** 2 * (ct * 1e-15) ** 2 * 25), rel=1e-9)
    _, eta = voltage_drive("abp", c, ["ab"], ["p"], shunts_fF={})
    assert abs(eta[0, 0]) == pytest.approx(ct / c_sigma, rel=1e-12)
    assert solve(2.5, 2)[1].T1_port_us > 1e12


def test_port_decay_includes_a_floating_coupler_over_the_line():
    """端口只耦合到浮动耦合器 (c, d), 不直接耦合比特 (a, b): 馈线电压经耦合器的共模传到比特。
    耦合器的差模冻结时 c、d 等电位, 所以有效互容应与把 c、d 并成一块浮空导体 X (floating, Schur 消元) 相同。"""
    from quantum_dsl import solve_circuit_model
    mut = {"ab": 30, "ac": 12, "bc": 1, "ad": 2, "cd": 20, "cp": 5, "dp": 1.5}
    gnd = {"a": 50, "b": 45, "c": 70, "d": 60, "p": 500}

    def maxwell(labels, mut, gnd):
        m = {frozenset(k): v for k, v in mut.items()}
        return [[gnd[i] + sum(v for k, v in m.items() if i in k) if i == j else -m.get(frozenset((i, j)), 0.0)
                 for j in labels] for i in labels]

    def c_eff(r):                                      # Γ = ω²c̃²R/C_Σ 反解 c̃ (fF)
        q = r.qubits[0]
        w = 2 * math.pi * q.f01_exact_GHz * 1e9
        return math.sqrt(1e6 / q.T1_port_us * q.C_sigma_fF * 1e-15 / (w * w * 25)) * 1e15
    qa = {"name": "Q", "islands": ["a", "b"], "L_J": 10e-9}
    port = [{"name": "f", "net": "p", "R": 25.0}]
    full = solve_circuit_model("abcdp", maxwell("abcdp", mut, gnd),
                               [qa, {"name": "H", "islands": ["c", "d"], "L_J": 8e-9}], ports=port)
    merged = {"ab": 30, "aX": 12 + 2, "bX": 1, "Xp": 5 + 1.5}
    one = solve_circuit_model("abXp", maxwell("abXp", merged, {"a": 50, "b": 45, "X": 130, "p": 500}),
                              [qa], ports=port, floating=["X"])
    assert c_eff(full) == pytest.approx(c_eff(one), rel=1e-9) and c_eff(one) > 0.1


@live
def test_plate_against_carrier_ground_live(tmp_path):
    """1 mm 方板对载片整片地 (间隙 d = 10 µm), 两片介质取 ε = 1, 使边缘场有解析值: 与间距 s = 2d 的一对方板镜像等价,
    C = ε0·A/d·[1 + s/(πw)·(1 + ln(2πw/s))]² (Palmer 1937) = 963 fF, 比平板值高 8.8%。容差 5% 含网格误差与接地盒的影响。"""
    from dataclasses import replace

    from quantum_dsl import build
    m = _chip(tmp_path, _pad("A", "ta", w=1000), "{sheet: {layer: cpw, margin_um: 200}}",
              mesh="{max_size_um: 150, min_size_um: 10}")
    m = replace(m, materials={k: {**v, "eps_r": 1.0} for k, v in m.materials.items()})
    cap = build(m, tmp_path / "out", solve=True)["capacitance"]
    w, s = 1000, 20
    ref = EPS0 * (w * 1e-6) ** 2 / 10e-6 * 1e15 * (1 + s / (math.pi * w) * (1 + math.log(2 * math.pi * w / s))) ** 2
    assert cap.maxwell_fF[0][0] == pytest.approx(ref, rel=0.05)
