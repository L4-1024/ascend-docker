#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

target="${ARTIFACT_CACHE_DIR}/Miniforge3-Linux-${CONTAINER_ARCH}.sh"
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
download_file "$url" "$target"
test -s "$target"
