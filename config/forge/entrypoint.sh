#!/usr/bin/env bash
# 源码 artifact 构建容器入口：source Ascend 环境 → 拉源码 → exec build 脚本。
# build 脚本把 wheel 写到 ${OUT_DIR}（容器内 /out），由 dockerfile 的 scratch 输出层扁平导出到 host cache。
set -euo pipefail

# CANN 9.2.5 toolkit-only base image ships libhcomm.so without libhccl.so (provided later by L8 device ops);
# create a build-time symlink so import torch_npu succeeds inside the forge container.
if [ ! -e /usr/local/Ascend/ascend-toolkit/latest/lib64/libhccl.so ] && [ -e /usr/local/Ascend/ascend-toolkit/latest/lib64/libhcomm.so ]; then
    ln -s libhcomm.so /usr/local/Ascend/ascend-toolkit/latest/lib64/libhccl.so
fi

# CANN 9.2.5 toolkit-only base image omits libopapi.so (provided at runtime by L8 device ops);
# create an empty build-time stub so link steps referencing -lopapi succeed inside the forge container.
for _cann_lib_dir in /usr/local/Ascend/ascend-toolkit/latest/lib64 /usr/local/Ascend/cann-${CANN_VERSION:-9.2.5}/lib64; do
    for _stub in libopapi.so libopapi_math.so; do
        if [ -d "$_cann_lib_dir" ] && [ ! -e "$_cann_lib_dir/$_stub" ]; then
            gcc -shared -x c /dev/null -o "$_cann_lib_dir/$_stub" -Wl,-soname,"$_stub"
        fi
    done
done


# 源码 wheel 构建只需要代码，不需要 LFS 大文件（如模型权重）；跳过 LFS smudge 避免从 github
# 拉取 LFS 对象时被限速卡死（audiotools 等仓库启用 LFS）。
export GIT_LFS_SKIP_SMUDGE=1

# --- Ascend 环境（base image 已装 CANN/nnal）---
source_ascend_env() { [ -f "$1" ] && { set +u; . "$1"; set -u; } || true; }
source_ascend_env /usr/local/Ascend/ascend-toolkit/set_env.sh
source_ascend_env /usr/local/Ascend/nnal/atb/set_env.sh
source_ascend_env /usr/local/Ascend/nnal/asdsip/set_env.sh

# --- 架构相关目录 ---
if [ "${TARGETARCH}" = "amd64" ]; then
    CANN_ARCH_DIR=x86_64-linux
else
    CANN_ARCH_DIR=aarch64-linux
fi
export CANN_ARCH_DIR
LP="/opt/mamba/lib"
[ -n "${CANN_VERSION:-}" ] && LP="${LP}:/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64"
export LD_LIBRARY_PATH="${LP}:${LD_LIBRARY_PATH:-}"

# --- 确保目标 Python ---
# base image 的 mamba 通常已提供目标 python；仅当当前 python 版本不匹配时才用 uv 补装，
# 避免冗余的 uv python install 联网下载拖慢/卡住构建。
if ! python --version 2>/dev/null | grep -q "^Python ${PYTHON_VERSION}\."; then
    command -v uv >/dev/null 2>&1 && uv python install "${PYTHON_VERSION}" 2>/dev/null || true
fi

# --- 拉源码 ---
export SOURCE_DIR="/workspace/source/${SOURCE_ARTIFACT}"
mkdir -p "$(dirname "${SOURCE_DIR}")"
mkdir -p "${OUT_DIR}"
clone_args=(git clone)
[ -n "${SOURCE_DEPTH:-}" ] && [ "${SOURCE_DEPTH}" != "0" ] && clone_args+=(--depth "${SOURCE_DEPTH}")
[ -n "${SOURCE_REF:-}" ] && [ "${SOURCE_REF}" != "latest" ] && clone_args+=(-b "${SOURCE_REF}")
clone_args+=("${SOURCE_REPO}" "${SOURCE_DIR}")
"${clone_args[@]}"

# --- 确保 build / wheel 可用（ascend-cann-torch base 层不含 pypa/build）---
if ! python -c "import build, wheel" 2>/dev/null; then
    uv pip install --python /opt/mamba/bin/python -i https://mirrors.huaweicloud.com/repository/pypi/simple build wheel
fi

# --- 跑构建脚本（继承上方 sourced 的 Ascend env；用 bash 调用以兼容未设 +x 的脚本）---
exec bash /artifacts/"${SOURCE_ARTIFACT_SCRIPT}"
