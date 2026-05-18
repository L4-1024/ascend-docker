#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

case "${CPU_ARCH}" in
  x86_64) wheel="torch_npu-2.10.0-cp313-cp313-manylinux_2_28_x86_64.whl" ;;
  aarch64) wheel="torch_npu-2.10.0-cp313-cp313-manylinux_2_28_aarch64.whl" ;;
  *) echo "unsupported CPU_ARCH: ${CPU_ARCH}" >&2; exit 1 ;;
esac

WHEEL="$wheel"
RELEASE_TAG="v26.0.0-pytorch${ARTIFACT_VERSION}"
export WHEEL RELEASE_TAG
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
target="${ARTIFACT_CACHE_DIR}/${wheel}"
download_wheel "$url" "$target"
