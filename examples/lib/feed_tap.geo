// feed_tap — 馈线耦合焊盘 (局部坐标, 原点 = 馈线西沿)。接口见 feed_tap.yaml。
// 输入: tap_w × tap_h 焊盘, tap_gap 焊盘–馈线间距, gap 焊盘–地缝。输出: tap(), pocket() (开到原点, 中间不留地), tap_x / tap_a = 端口。
SetFactory("OpenCASCADE");
tap_x = -tap_gap - tap_w;
_t = news; Rectangle(_t) = { tap_x, -tap_h/2, 0, tap_w, tap_h };
tap() = { _t };
_p = news; Rectangle(_p) = { tap_x - gap, -tap_h/2 - gap, 0, tap_w + tap_gap + gap, tap_h + 2*gap };
pocket() = { _p };
tap_a = Pi;
// 焊盘对地电容 (不含到馈线的互容) 的等效 CPW 长度 = C_gnd/c'。静电有限元与三维矩量法一致到 1 %, tap_h 30–200 µm。
// ponytail: 只对默认的 tap_w 40 / tap_gap 6 / gap 6 与 10/6 µm CPW 截面标定, 改了这些尺寸要重算。
tap_leq = tap_h + 28;
