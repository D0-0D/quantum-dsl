#!/usr/bin/env python3
"""用 quantum_dsl.route 算出图 3—5 的坐标, 写成 TikZ 路径 route_data.tex (入库, 编译报告时不必重算)。

    PYTHONPATH=src ~/miniconda3/envs/qdsl313/bin/python docs/report/重写结题报告/latex/fig/route_data.py
"""
import math
import tempfile
from pathlib import Path

import gdstk
import yaml
from quantum_dsl import route
from quantum_dsl.build import build

ROOT = Path(__file__).resolve().parents[5]
R, W = 40.0, 22.0
out = ["% 由 route_data.py 生成, 不要手改。单位 um"]


def put(name, body):
    out.append(f"\\def\\{name}{{{body}}}")


def tikz(prims, dx=0.0, dy=0.0):
    """中心线原语 → 一条 TikZ 路径。"""
    s = ""
    for p in prims:
        if p[0] == "line":
            s += (f"({p[1]-dx:.3f},{p[2]-dy:.3f})" if not s else "") + f"--({p[3]-dx:.3f},{p[4]-dy:.3f})"
        else:
            _, cx, cy, r, a0, a1 = p
            s += "" if s else f"({cx+r*math.cos(a0)-dx:.3f},{cy+r*math.sin(a0)-dy:.3f})"
            s += f" arc[start angle={math.degrees(a0):.4f},end angle={math.degrees(a1):.4f},radius={r:g}]"
    return s


# ---- 图 3: S 形走廊, 固定形状 (≤ 3 折) 全部出界, 由通道图找到四折骨架
H = math.pi / 2
rects = [[0, 0, 200, 500], [0, 300, 460, 500], [260, 0, 460, 500], [260, 0, 720, 200], [520, 0, 720, 500]]
start, end, LEAD = (100, 20, H), (620, 480, H), 80.0
s2, e2 = (100, 20 + LEAD, H), (620, 480 - LEAD, H)
reg = route._Region([tuple(map(float, r)) for r in rects], W / 2)
skels = sorted(((st, route._turns(p), route.path_length(p), p) for _, p, st in route._manhattan_skeletons(s2, e2, R, 0.0, reg)
                if reg.violation(p) is None), key=lambda c: c[:3])
assert skels[0][:2] == (1, 4), "固定形状应全部不可行, 通道图给出四折"
full = route.plan_cpw(start, end, R, region=rects, width=W, lead=LEAD)
assert abs(route.path_length(full) - skels[0][2] - 2 * LEAD) < 1e-6
put("GraphPath", tikz(full))
tries = {tikz(p) for _, p, st in route._manhattan_skeletons(s2, e2, R, 0.0, reg) if st == 0 and route._turns(p) == 2}
assert len(tries) == 3                                                # 固定形状里的三条两折路径, 都穿过缺口
put("GraphTries", "".join(sorted(tries)))
tr = route._Tracks(reg, 0.0, R)
us, vs = (sorted(s | {round(a, 9), round(b, 9)}) for s, a, b in ((tr.us, s2[0], e2[0]), (tr.vs, s2[1], e2[1])))
free = [((u, a), (u, b)) for u in us for a, b in zip(vs, vs[1:]) if tr._free((u, a), (u, b))]
free += [((a, v), (b, v)) for v in vs for a, b in zip(us, us[1:]) if tr._free((a, v), (b, v))]
put("GraphTracks", "".join(f"({a[0]:g},{a[1]:g})--({b[0]:g},{b[1]:g})" for a, b in free))
corners = tr.corners(s2, e2, 1, 1)
put("GraphCorners", ",".join(f"{x:g}/{y:g}" for x, y in corners))
put("GraphPoly", "--".join(f"({q[0]:g},{q[1]:g})" for q in (s2, *corners, e2)))

# ---- 图 4: 上侧边界带台阶的一条直段, 四条直腿; 各弯最大外推距离由程序算出
S, L_IN, TOP1, TOP2, BOT, LAM = 600.0, 130.0, 135.0, 205.0, -160.0, 0.55
STEP = L_IN + 4.5 * R
reg4 = route._Region([(0.0, BOT, STEP, TOP1), (STEP, BOT, S, TOP2), (0.0, BOT, S, 60.0)], W / 2)
run = route._Run([("line", 0.0, 0.0, S, 0.0)], 0, R, reg4, 2 * R)
rooms = [r for r, _ in run.rooms(L_IN, 4, 1)]
for tag, lam in (("", LAM), ("Min", 0.0), ("Max", 1.0)):
    u = [R + lam * (r - R) for r in rooms]
    parts = route._meander_parts(0.0, 0.0, 0.0, S, R, L_IN, u, 1)
    assert abs(route.path_length(parts) - S - (2 * sum(u) - 2 * R + (math.pi - 2) * 4 * R)) < 1e-6   # 正文 ΔL 公式
    put("Meander" + (tag or "Path"), tikz(parts))
    for k, v in enumerate(u):
        put("Mu" + tag + "ABC"[k], f"{v:.3f}")
for name, v in dict(MS=S, Mtopa=TOP1, Mtopb=TOP2, Mbot=BOT, Mstep=STEP).items():
    put(name, f"{v:g}")

# ---- 图 5: examples/cpw_route_demo 的四条走线; Xmon 图形取自 build 出的 GDS
demo = ROOT / "examples/cpw_route_demo.layout.yaml"
steps = {s["name"]: s for s in yaml.safe_load(demo.read_text(encoding="utf-8"))["steps"]}
plans = []
real_plan, real_fill = route.plan_cpw, route._fill_runs


def rec_fill(full, *a, **k):
    got = real_fill(full, *a, **k)
    if got is not None:
        fills.append((got[0], got[1], -got[2], full))
    return got


def rec_plan(start, end, R, *a, **k):
    if R == "auto":
        R = route.auto_radius(start, end, *a, **k)
    fills.clear()
    prims = real_plan(start, end, R, *a, **k)
    plans.append((R, prims, min(fills, key=lambda f: f[:3])[3]))     # 同组骨架: 块少 → 腿少 → 余量大, 同 _plan_impl
    return prims


fills = []
route.plan_cpw, route._fill_runs = rec_plan, rec_fill
with tempfile.TemporaryDirectory() as tmp:
    gds = build(ROOT / "examples/cpw_route_demo.meta.yaml", tmp)["gds"]
    polys = [p for c in gdstk.read_gds(str(gds)).top_level() for p in c.get_polygons()]
plans = list({round(p[1][0][1]): p for p in plans}.values())          # 按起点去重
assert len(plans) == 4
for tag, i, (r, prims, skel) in zip("ABCD", range(4), plans):
    x0 = 1500.0 * i
    put("DemoR" + tag, f"{r:g}")
    put("DemoPath" + tag, tikz(prims, x0))
    put("DemoSkel" + tag, tikz(skel, x0))
    reg_ = steps[f"R{i + 1}"]["region"]
    print(tag, "R", r, "L", route.path_length(prims), "turns", route._turns(skel), "skel", round(route.path_length(skel)), reg_)
metal = [p for p in polys if len(p.points) <= 12 and p.layer == 1 and p.bounding_box()[1][0] < 1200]      # 第一对 Xmon 的十字与读出桨
assert len(metal) == 4
put("DemoMetal", "".join("--".join(f"({x:g},{y:g})" for x, y in p.points) + "--cycle" for p in metal))
Path(__file__).with_name("route_data.tex").write_text("\n".join(out) + "\n", encoding="utf-8")
