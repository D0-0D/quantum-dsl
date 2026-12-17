// launch — 引线焊盘 (局部坐标, 原点 = CPW 口, 焊盘在 -x 一侧)。接口见 launch.yaml。
// 输入: pad_l × pad_w 焊盘, taper 渐变段长, w 口宽, gap 口处缝宽。焊盘处缝宽按 gap/w 等比放大, 特性阻抗大致不变。
// 输出: pad() 焊盘 + 渐变段 (一块多边形), pocket() 同形外扩缝宽。
SetFactory("OpenCASCADE");
_gp = gap*pad_w/w;
_p1 = newp; Point(_p1) = { 0, -w/2, 0 };                    _p2 = newp; Point(_p2) = { 0, w/2, 0 };
_p3 = newp; Point(_p3) = { -taper, pad_w/2, 0 };            _p4 = newp; Point(_p4) = { -taper - pad_l, pad_w/2, 0 };
_p5 = newp; Point(_p5) = { -taper - pad_l, -pad_w/2, 0 };   _p6 = newp; Point(_p6) = { -taper, -pad_w/2, 0 };
_l1 = newl; Line(_l1) = { _p1, _p2 };  _l2 = newl; Line(_l2) = { _p2, _p3 };  _l3 = newl; Line(_l3) = { _p3, _p4 };
_l4 = newl; Line(_l4) = { _p4, _p5 };  _l5 = newl; Line(_l5) = { _p5, _p6 };  _l6 = newl; Line(_l6) = { _p6, _p1 };
_c = newll; Curve Loop(_c) = { _l1, _l2, _l3, _l4, _l5, _l6 };
_s = news; Plane Surface(_s) = { _c };
pad() = { _s };
_q1 = newp; Point(_q1) = { 0, -w/2 - gap, 0 };                          _q2 = newp; Point(_q2) = { 0, w/2 + gap, 0 };
_q3 = newp; Point(_q3) = { -taper, pad_w/2 + _gp, 0 };                  _q4 = newp; Point(_q4) = { -taper - pad_l - _gp, pad_w/2 + _gp, 0 };
_q5 = newp; Point(_q5) = { -taper - pad_l - _gp, -pad_w/2 - _gp, 0 };   _q6 = newp; Point(_q6) = { -taper, -pad_w/2 - _gp, 0 };
_m1 = newl; Line(_m1) = { _q1, _q2 };  _m2 = newl; Line(_m2) = { _q2, _q3 };  _m3 = newl; Line(_m3) = { _q3, _q4 };
_m4 = newl; Line(_m4) = { _q4, _q5 };  _m5 = newl; Line(_m5) = { _q5, _q6 };  _m6 = newl; Line(_m6) = { _q6, _q1 };
_d = newll; Curve Loop(_d) = { _m1, _m2, _m3, _m4, _m5, _m6 };
_k = news; Plane Surface(_k) = { _d };
pocket() = { _k };
