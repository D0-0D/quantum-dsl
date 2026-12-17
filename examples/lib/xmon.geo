// xmon — 接地 Xmon 十字岛 (局部坐标, 十字中心在原点)。接口见 xmon.yaml。
// 输入: arm_w 臂宽, arm_L 臂端到端, gap 岛–地缝, jj_w 结宽 (结在北臂端跨缝到地),
//       ro (0/1) 是否画读出耦合桨: 东臂端外 ro_gap 处一块 ro_pad_w × ro_pad_h 的桨, 端口在桨外沿中点, 宽 ro_w (CPW 宽);
//       xy (0/1) 是否画控制线的开路端: 北臂端外 xy_gap 处一段 xy_w × xy_l 的 CPW 中心导体, 缝宽 xy_cut, 端口在北沿中点; 此时结移到西臂端。
// 输出: island(), moat() (岛同形外扩 gap, 蚀刻), jj_x1..jj_y2, ro_pad(), ro_pocket(), ro_x, xy_end(), xy_pocket(), xy_y。
SetFactory("OpenCASCADE");
_a = news; Rectangle(_a) = { -arm_L/2, -arm_w/2, 0, arm_L, arm_w };
_b = news; Rectangle(_b) = { -arm_w/2, -arm_L/2, 0, arm_w, arm_L };
_u() = BooleanUnion{ Surface{ _a }; Delete; }{ Surface{ _b }; Delete; };
island() = { _u(0) };
_c = news; Rectangle(_c) = { -arm_L/2 - gap, -arm_w/2 - gap, 0, arm_L + 2*gap, arm_w + 2*gap };
_d = news; Rectangle(_d) = { -arm_w/2 - gap, -arm_L/2 - gap, 0, arm_w + 2*gap, arm_L + 2*gap };
_m() = BooleanUnion{ Surface{ _c }; Delete; }{ Surface{ _d }; Delete; };
moat() = { _m(0) };
jj_x1 = 0; jj_y1 = arm_L/2; jj_x2 = 0; jj_y2 = arm_L/2 + gap;      // 北臂端 → 地
If (ro != 0)
  _rx0 = arm_L/2 + ro_gap;                                           // 桨内沿 x
  _r = news; Rectangle(_r) = { _rx0, -ro_pad_h/2, 0, ro_pad_w, ro_pad_h };
  ro_pad() = { _r };
  _k = news; Rectangle(_k) = { _rx0 - gap, -ro_pad_h/2 - gap, 0, ro_pad_w + 2*gap, ro_pad_h + 2*gap };
  ro_pocket() = { _k };
  ro_x = _rx0 + ro_pad_w;                                            // 端口: 桨外沿中点, 外法向 +x
  // 桨对地电容 (不含到岛的互容) 的等效 CPW 长度 = C_gnd/c'。静电有限元与三维矩量法一致到 4 %, ro_gap 5–60、ro_pad_h 80–160 µm。
  // ponytail: 只对默认的 ro_pad_w 20 / gap 32 与 10/6 µm CPW 截面标定, 改了这些尺寸要重算。
  ro_leq = 0.64*ro_pad_h + 0.22*ro_gap - 15;
EndIf
If (xy != 0)
  _wy1 = arm_L/2 + xy_gap;                                           // 开路端面 y
  _w = news; Rectangle(_w) = { -xy_w/2, _wy1, 0, xy_w, xy_l };
  xy_end() = { _w };
  _wk = news; Rectangle(_wk) = { -xy_w/2 - xy_cut, _wy1 - xy_cut, 0, xy_w + 2*xy_cut, xy_l + xy_cut };
  xy_pocket() = { _wk };                                             // 端面外再开 xy_cut; xy_gap > gap + xy_cut 时与 moat 之间留一条地
  xy_y = _wy1 + xy_l;  xy_a = Pi/2;                                  // 端口: 北沿中点, 外法向 +y
  jj_x1 = -arm_L/2; jj_y1 = 0; jj_x2 = -arm_L/2 - gap; jj_y2 = 0;    // 北臂端让给控制线, 结改到西臂端 → 地
EndIf
