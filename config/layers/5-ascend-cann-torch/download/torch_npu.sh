#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/layers/common/download.sh"

cache_dir="${ARTIFACT_CACHE_DIR}"
mkdir -p "$cache_dir"

# torch_npu wheel 文件名格式
wheel_name="torch_npu-2.13.0rc1-cp313-cp313-manylinux_2_28_${CPU_ARCH}.whl"

PACKAGE="$wheel_name"
export PACKAGE
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
target="${cache_dir}/${wheel_name}"

echo "Downloading torch_npu wheel: ${url}"
download_file "$url" "$target"

echo "✓ Downloaded: ${target}"
