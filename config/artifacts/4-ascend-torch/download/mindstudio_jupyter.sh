#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

wheel="mindstudio_insight_jupyterlab-${ARTIFACT_VERSION}-py3-none-linux_${CPU_ARCH}.whl"
WHEEL="$wheel"
export WHEEL
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
target="${ARTIFACT_CACHE_DIR}/${wheel}"
download_wheel "$url" "$target"
