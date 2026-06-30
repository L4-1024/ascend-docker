#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

cache_dir="${ARTIFACT_CACHE_DIR}"
mkdir -p "$cache_dir"

packages=(
  "Ascend-cann-toolkit_${ARTIFACT_VERSION}_linux-${CPU_ARCH}.run"
  "Ascend-cann-nnal_${ARTIFACT_VERSION}_linux-${CPU_ARCH}.run"
)

for package in "${packages[@]}"; do
  PACKAGE="$package"
  export PACKAGE
  url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
  target="${cache_dir}/${package/${CPU_ARCH}/${CONTAINER_ARCH}}"
  download_file "$url" "$target"
  chmod 755 "$target"
done
