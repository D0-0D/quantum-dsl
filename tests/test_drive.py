"""电压端口的驱动系数、双衬底网格、门误差的不相消写法。参考值来自电路或幺正性。"""
import importlib
from pathlib import Path

import pytest

from quantum_dsl import QuantumDslError, build_mesh, load_meta, palace_config
from quantum_dsl.drive import voltage_drive

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parents[1]


def test_voltage_drive():
    # 两个对地电容为 5、3 fF 的岛，无岛间互容。端口分别耦合 1、2 fF（已计入对角）。
    c = np.array([[5., 0., -1.], [0., 3., -2.], [-1., -2., 8.]])
    for pair, sign in [("ab", 1), ("ba", -1)]:
        inv, eta = voltage_drive("abp", c, [pair], ["p"], shunts_fF={})
        assert inv[0, 0] == pytest.approx(1/5 + 1/3)
        assert eta[0, 0] == pytest.approx(sign * (1/5 - 2/3))
    with pytest.raises(QuantumDslError):
        voltage_drive("abp", c, ["aa"], ["p"], shunts_fF={})
    c[0, 2] = 0
    with pytest.raises(QuantumDslError):
        voltage_drive("abp", c, ["ab"], ["p"], shunts_fF={})


def test_neutral_and_signs():
    # a,c 岛间 1 fF、各对地 1 fF，差模逆电容非对角元为 +1/3。
    c = np.diag([2., 1., 2., 1., 2., 1.])
    c[0, 2] = c[2, 0] = -1
    for pair, sign in [("cd", 1), ("dc", -1)]:
        inv, eta = voltage_drive("abcdpr", c, ["ab", pair], ["p"], shunts_fF={"r": 3})
        assert inv[0, 1] == pytest.approx(sign/3)
        assert np.all(eta == 0)


def test_network_matches_voltage_drive():
    """``solve_circuit_model`` 的 network 段 (带符号逆电容与电压系数) 与 ``voltage_drive`` 逐位一致: 浮动比特, 两个端口。"""
    from quantum_dsl import solve_circuit_model
    rng = np.random.default_rng(1)
    m = rng.uniform(0.1, 5, (6, 6))
    m = (m + m.T) / 2
    np.fill_diagonal(m, 0)
    c = np.diag(m.sum(1) + rng.uniform(10, 50, 6)) - m
    net = solve_circuit_model("abcdpq", c.tolist(), [{"name": "A", "islands": ["a", "b"], "L_J": 1e-8},
                                                     {"name": "B", "islands": ["d", "c"], "L_J": 1e-8}],
                              ports=[{"name": n, "net": n, "R": 50.0} for n in "pq"]).network
    inv, eta = voltage_drive("abcdpq", c, ["ab", "dc"], ["p", "q"], shunts_fF={})
    assert net["modes"] == ["A", "B"] and net["ports"] == ["p", "q"]
    assert np.allclose(net["inverse_cap_per_fF"], inv, rtol=1e-12) and np.allclose(net["eta"], eta, rtol=1e-12)


def test_carrier(tmp_path):
    pytest.importorskip("gmsh")
    meta = tmp_path/"chip.meta.yaml"
    meta.write_text("""schema: quantum-dsl/meta/1
geo: unused.geo
layers:
  ta: {kind: conductor, gds: [1, 0]}
  cpw: {kind: conductor, gds: [2, 0]}
materials:
  substrate: {eps_r: 10.0, thickness_um: 430}
  carrier: {eps_r: 11.45, gap_um: 10, thickness_um: 430}
airbox: {top_um: 510, bottom_um: 500, side_um: 250}
mesh: {max_size_um: 180, min_size_um: 9}
solver: {type: electrostatic, order: 2, outer_boundary: ground}
""")
    m = load_meta(meta)
    def draw(gmsh):
        for x, z, name in [(0, 0, "metal::ta::A::pad"), (0, 10, "metal::cpw::P::pad"),
                           (80, 10, "ground::cpw::G::pad")]:
            t = gmsh.model.occ.addRectangle(x, 0, z, 40, 40)
            gmsh.model.occ.synchronize()
            gmsh.model.addPhysicalGroup(2, [t], name=name)
    mesh = build_mesh(draw, m, tmp_path/"chip.msh")
    assert mesh.labels == ("A", "P")
    assert set(mesh.domain_groups) == {"vacuum", "substrate", "carrier"}
    cfg = palace_config(mesh, m, tmp_path/"p.json")
    assert mesh.boundary_groups["ground"] in cfg["Boundaries"]["Ground"]["Attributes"]
    assert {"Attributes": [mesh.domain_groups["carrier"]], "Permittivity": 11.45} in cfg["Domains"]["Materials"]
    assert cfg["Solver"]["Order"] == 2
    m.materials["carrier"]["gap_um"] = 100
    with pytest.raises(QuantumDslError, match="enclose"):
        build_mesh(draw, m, tmp_path/"bad.msh")


@pytest.fixture
def fixed(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/"tools"))
    return importlib.import_module("fixed_gate")


def test_stable_residual_and_freeze(fixed, tmp_path):
    target = np.eye(2)
    p = 1e-19
    columns = np.vstack([np.sqrt(1-p)*target, np.sqrt(p)*target])
    row = fixed.metrics(columns, target, 1j*columns)
    assert row["error"] == pytest.approx(p, abs=1e-30)
    assert row["delta_U"] < 1e-14
    assert row["direct_subtraction"] == 0
    path = tmp_path/"gate.npz"
    fixed.freeze(path, u=columns)
    with pytest.raises(FileExistsError):
        fixed.freeze(path, u=target)
    _, frozen = fixed.read_frozen(path)
    with pytest.raises(ValueError):
        frozen["u"][0, 0] = 3


def test_fig5_analytic_pulse(fixed):
    pytest.importorskip("scipy")
    g = importlib.import_module("check_fig5")
    # 两能级、零失谐、x 面积等于 π，解析解是 −iX。
    f = dict(p=[1., 0., 0., 0.], delta=-2*np.pi, T=5.6, sigma=1.4)
    u = g.independent(f, 2)
    assert np.linalg.norm(u + 1j*g.X) < 1e-11
