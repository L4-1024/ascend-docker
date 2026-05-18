#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

cache_dir="${ARTIFACT_CACHE_DIR}"
mkdir -p "$cache_dir"

package="${ARTIFACT_CONTEXT_DEVICE_CANN_OPS_PACKAGE}_${ARTIFACT_VERSION}_linux-${CPU_ARCH}.run"
PACKAGE="$package"
export PACKAGE

url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
target="${cache_dir}/${package}"
download_file "$url" "$target"
chmod 755 "$target"
