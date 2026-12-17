# quantum_dsl

超导量子芯片版图 DSL。一份声明式输入走完从版图到门误差的链路：

```
.geo (µm) 或 *.layout.yaml (模板 + 手写 .geo)  +  *.meta.yaml
  → GDS (gdstk) · 3D 网格 (gmsh) → Palace 静电 → 电容矩阵
  → 电路参数 (比特的 E_C / f01 / α, 耦合 g, 静态 ZZ; 读出腔的 g / χ / κ)
  → 可选 tune (按设计指标自动调整版图参数, 每轮重新仿真)
  → 可选门仿真 (SuperGrad: DRAG X / CR 门误差)
  → 可选 codesign (两比特芯片: 按门误差改写设计指标, 再重调版图)
```

纯 Python ≥ 3.13，只有 Python API。核心依赖 `pyyaml` / `shapely` / `threadpoolctl`；`gmsh` / `gdstk` / `supergrad` 是 optional extra；无 qiskit_metal。

验证情况（physics §7、§12、§13.2）：两焊盘算例重复运行结果逐位相同；Sung 等 2021（PRX 11, 021058）器件的比特总电容与论文相差在 8% 以内；Chen 等 2025 圆盘比特的实测非谐性，在 flip-chip 间隙取 9.9 ± 0.7 µm 时与计算相符。

## 安装与运行

```bash
pip install -e '.[gmsh,gds,test]'          # 或用本机 conda env qdsl313; 门仿真与 codesign 另加 .[gates] (SuperGrad + jax)
export PYTHONPATH=src                       # 未 pip install 时

python -m pytest tests/ -q                  # 147 passed, 6 skipped (~11 min; 跳过的需要 Palace; 没装 .[gates] 时门仿真的测试也跳过)
python -c "from quantum_dsl import build; print(build('examples/two_pads.meta.yaml', 'build/two_pads'))"
                                            # GDS + GDS 预览 PNG + 网格 + Palace config + manifest (~4 s, 不需要 Palace)

# 真实静电求解 (需要 Palace, PALACE_BIN 指向二进制; WSL 上 build() 自动注入 HWLOC_COMPONENTS=-gl)
QDSL_RUN_PALACE=1 python -m pytest tests/test_live.py -k two_pads -q     # 几分钟, C 对 golden <2%
# 论文器件 (18.5M 未知量, 峰值内存 ~154 G — 上 384G 机; tools/palace_remote.sh 是远端 PALACE_BIN 垫片)
QDSL_RUN_PALACE_SUNG=1 PALACE_BIN=tools/palace_remote.sh QDSL_REMOTE_HOST=<主机> QDSL_PALACE_NP=32 \
  python -m pytest tests/test_live.py -k sung -q
```

## 文档

- 输入文件怎么写：[`docs/grammar.md`](docs/grammar.md)
- 可以运行的例子和 template 库：[`examples/README.md`](examples/README.md)
- 其他文档（代码结构、计算方法、需求与测试、汇报材料）的目录：[`docs/README.md`](docs/README.md)

## 分支

- `main`：当前版本。
- `v3`：旧的实现，依赖 qiskit_metal，只供参考。其中的算法（电容矩阵求逆、Schur 消元、椭圆积分）可以借用，但代码要逐个文件检查后再搬，不能把对 qiskit_metal 的依赖带进来。
- `v4-dev`：当前版本开发过程的存档，包括会话记录、文献调研、Sung 器件的原始数据、原型脚本。

Apache-2.0。
