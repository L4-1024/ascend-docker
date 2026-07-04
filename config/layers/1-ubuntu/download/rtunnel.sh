#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/layers/common/download.sh"

work_dir="$(mktemp -d)"
trap 'rm -rf "${work_dir}"' EXIT

archive="${work_dir}/rtunnel-linux-${CONTAINER_ARCH}.tar.gz"
cache_dir="${ARTIFACT_CACHE_DIR}"
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"

if [ -x "${cache_dir}/rtunnel" ]; then
  echo "rtunnel cache exists, skip: ${cache_dir}"
  exit 0
fi

download_file "$url" "$archive"
tar -tf "$archive" >/dev/null
rm -rf "$cache_dir"
mkdir -p "$cache_dir"
tar --no-same-owner -xf "$archive" -C "$cache_dir"
test -x "${cache_dir}/rtunnel"
