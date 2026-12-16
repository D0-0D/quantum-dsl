#!/usr/bin/env bash
# Palace 远端执行垫片 —— 以 PALACE_BIN 形态接入 build()._run_palace()。
# 产品代码不感知远端: _run_palace 照常调 `$PALACE_BIN -np N <cfg>`
# (cwd = config 目录), 本脚本把 config+mesh 送到远端机、在那边跑、
# 拉回 config 里 Problem.Output 指的目录 (postpro / postpro_block_<名字> / postpro_es ...)。
#
# 用途: N15 sung 整片 order-2 重解 (~18M 未知量) 超出 WSL 15G 内存,
# 上 384G 大内存机 (峰值内存 ~154 G, 128G 机必 OOM; 见 docs/physics.md「Palace 运行面」)。
# 用法:
#   PALACE_BIN=tools/palace_remote.sh QDSL_PALACE_NP=32 \
#     QDSL_RUN_PALACE_SUNG=1 pytest tests/test_live.py -k sung
# 环境: QDSL_REMOTE_HOST (默认 c24a1), QDSL_REMOTE_PALACE (远端二进制路径)
set -euo pipefail

host="${QDSL_REMOTE_HOST:-c24a1}"
rbin="${QDSL_REMOTE_PALACE:-/root/spack/opt/spack/linux-x86_64_v4/palace-0.16.0-f3k3qw7flgv5s4bcfbeg4vv2uvurzuww/bin/palace}"
cfg="${@: -1}"                       # 调用形态: -np N <cfg>
mesh=$(sed -n 's/.*"Mesh": *"\([^"]*\)".*/\1/p' "$cfg")
out=$(sed -n 's/.*"Output": *"\([^"]*\)".*/\1/p' "$cfg")
: "${mesh:?"$cfg 里没有 Model.Mesh"}" "${out:?"$cfg 里没有 Problem.Output"}"
rdir="/root/qdsl_run_$$_$(date +%s)"

echo "[palace_remote] ship $cfg + $mesh ($(du -h "$mesh" | cut -f1)) -> $host:$rdir" >&2
ssh "$host" "mkdir -p $rdir"
# 之后任何一步失败 (上传 / 求解 / 取回) 都由 set -e 带着该步的返回码退出, 远端目录总要清掉。
trap 'ssh "$host" "rm -rf $rdir" || echo "[palace_remote] 未能清理 $host:$rdir" >&2' EXIT
tar cf - "$cfg" "$mesh" | gzip -1 | ssh "$host" "gzip -d | tar xf - -C $rdir"

# 非交互 ssh 无 spack env: mpirun 要显式进 PATH (palace 靠它拉起 MPI)
mpibin="${QDSL_REMOTE_MPIBIN:-/root/spack/opt/spack/linux-x86_64_v4/openmpi-5.0.10-6y2jevipmwntrxem4x5a3o2jgv265bbn/bin}"
ssh "$host" "cd $rdir && PATH=$mpibin:\$PATH \
    OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1 \
    PRTE_MCA_rmaps_default_mapping_policy=:oversubscribe $rbin $*"
ssh "$host" "tar cf - -C $rdir $out" | tar xf -
