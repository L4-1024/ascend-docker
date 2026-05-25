#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

case "${CPU_ARCH}" in
  x86_64|aarch64) ;;
  *) echo "unsupported CPU_ARCH: ${CPU_ARCH}" >&2; exit 1 ;;
esac

wheel="triton_ascend-${ARTIFACT_VERSION}-cp313-cp313-manylinux_2_27_${CPU_ARCH}.manylinux_2_28_${CPU_ARCH}.whl"
WHEEL="$wheel"
export WHEEL

url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
target="${ARTIFACT_CACHE_DIR}/${wheel}"
download_wheel "$url" "$target"
find "${ARTIFACT_CACHE_DIR}" -maxdepth 1 -type f -name 'triton_ascend-*.whl' ! -name "$wheel" -delete
