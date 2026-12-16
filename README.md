# quantum_dsl

超导量子芯片版图 DSL。一份声明式输入走完从版图到门误差的链路：

```
.geo (µm) 或 *.layout.yaml (模板 + 手写 .geo)  +  *.meta.yaml
  → GDS (gdstk) · 3D 网格 (gmsh) → Palace 静电 → 电容矩阵
  → 电路参数 (比特的 E_C / f01 / α, 耦合 g, 静态 ZZ; 读出腔的 g / χ / κ)
  → 可选 tune (按设计指标自动调整版图参数, 每轮重新仿真)
  → 可选门仿真 (SuperGrad: DRAG X / CR 门误差)
```

纯 Python ≥ 3.13，只有 Python API。核心依赖 `pyyaml` / `shapely` / `threadpoolctl`；`gmsh` / `gdstk` / `supergrad` 是 optional extra；无 qiskit_metal。
验证情况：两焊盘算例重复运行结果逐位相同；Sung 等 2021（PRX 11, 021058）器件的比特总电容与论文相差在 8% 以内；Chen 等 2025 圆盘比特的实测非谐性，在 flip-chip 间隙取 9.9 ± 0.7 µm 时与计算相符。

## 安装与运行

```bash
pip install -e '.[gmsh,gds,test]'          # 或用本机 conda env qdsl313; 门仿真另加 .[gates] (SuperGrad + jax)
export PYTHONPATH=src                       # 未 pip install 时

python -m pytest tests/ -q                  # 98 passed, 5 skipped (~5 min; 没装 supergrad 时 test_gates.py / test_crosstalk_1q.py 整文件 + test_gates_gamma 3 条 + 1 条 skip)
python -c "from quantum_dsl import build; print(build('examples/two_pads.meta.yaml', 'build/two_pads'))"
                                            # GDS + GDS 预览 PNG + 网格 + Palace config + manifest (~4 s, 不需要 Palace)

# 真实静电求解 (需要 Palace, PALACE_BIN 指向二进制; WSL 上 build() 自动注入 HWLOC_COMPONENTS=-gl)
QDSL_RUN_PALACE=1 python -m pytest tests/test_live.py -k two_pads -q     # ~2 min, C 对 golden <2%
# 论文器件 (18.5M 未知量, 峰值内存 ~154 G — 上 384G 机; tools/palace_remote.sh 是远端 PALACE_BIN 垫片)
QDSL_RUN_PALACE_SUNG=1 PALACE_BIN=tools/palace_remote.sh QDSL_REMOTE_HOST=<主机> QDSL_PALACE_NP=32 \
  python -m pytest tests/test_live.py -k sung -q
```

## 文档

| 想知道 | 看 |
|---|---|
| 文档地图 | [`docs/README.md`](docs/README.md) |
| 代码结构、对外的函数、`build()` 写出的文件 | [`docs/architecture.md`](docs/architecture.md) |
| 计算方法与依据、结果的可信程度、公式出处 | [`docs/physics.md`](docs/physics.md) |
| `.geo`、`meta.yaml`、版图 `layout.yaml` 与 template 怎么写 | [`docs/grammar.md`](docs/grammar.md) |
| 例子（two_pads / 划分 block / sung 论文器件 / 宏库 / 版图与 template 库 `lib/`） | [`examples/README.md`](examples/README.md) |
| 软件必须做到的事，每条对应哪些测试 | [`docs/SPEC.md`](docs/SPEC.md) |
| 汇报材料（结题报告 + 两套阶段汇报） | [`docs/report/`](docs/report/README.md) |

## 分支

- `main` —— v4 产品分支（本 README）。
- `v3` —— 旧实现（qiskit_metal 时代），只读参考。
- `v4-dev` —— v4 的 TDD 开发痕迹与原始调研存档（session logs、文献取证、sung 原始 CSV、原型脚本）。

Apache-2.0。
