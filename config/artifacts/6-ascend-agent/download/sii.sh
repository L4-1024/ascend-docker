#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

target="${ARTIFACT_CACHE_DIR}/sii"
download_file "${DOWNLOAD_URL}" "$target"
chmod 755 "$target"
