#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/layers/common/download.sh"

cache_dir="${ARTIFACT_CACHE_DIR}"
mkdir -p "$cache_dir"

# 优先复用已预置的本地缓存 wheel（例如 NPU 训练环境编译的 2.13.0+gitbcea4fa wheel）
existing_wheel="$(find "$cache_dir" -maxdepth 1 -type f -name "torch_npu-${ARTIFACT_VERSION}-cp313-cp313-*.whl" | head -n 1 || true)"
if [ -n "$existing_wheel" ] && [ -s "$existing_wheel" ]; then
    echo "✓ Reusing local cached torch_npu wheel: ${existing_wheel}"
    exit 0
fi

# 本地自编译 git 版本（含 +git）不在上游 release 中，需手动放入对应架构缓存目录
if [[ "${ARTIFACT_VERSION}" == *"+git"* ]]; then
    echo "ERROR: Local torch_npu wheel for ${ARTIFACT_VERSION} (${CPU_ARCH}) not found in ${cache_dir}" >&2
    echo "Please copy torch_npu-${ARTIFACT_VERSION}-cp313-cp313-linux_${CPU_ARCH}.whl into ${cache_dir}/" >&2
    exit 1
fi

# 上游 release 预编译 wheel 下载兜底
wheel_name="torch_npu-${ARTIFACT_VERSION}-cp313-cp313-manylinux_2_28_${CPU_ARCH}.whl"
PACKAGE="$wheel_name"
export PACKAGE
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
target="${cache_dir}/${wheel_name}"

echo "Downloading torch_npu wheel: ${url}"
download_file "$url" "$target"

echo "✓ Downloaded: ${target}"
