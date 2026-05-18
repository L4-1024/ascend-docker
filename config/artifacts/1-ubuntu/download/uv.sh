#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

work_dir="$(mktemp -d)"
trap 'rm -rf "${work_dir}"' EXIT

archive="${work_dir}/uv-${CONTAINER_ARCH}-unknown-linux-gnu.tar.gz"
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"
extract_dir="${work_dir}/uv-${CONTAINER_ARCH}-unknown-linux-gnu"
cache_dir="${ARTIFACT_CACHE_DIR}"

if [ -x "${cache_dir}/uv" ] && [ -x "${cache_dir}/uvx" ]; then
  echo "uv cache exists, skip: ${cache_dir}"
  exit 0
fi

download_file "$url" "$archive"
tar -tf "$archive" >/dev/null
rm -rf "$extract_dir" "$cache_dir"
mkdir -p "$extract_dir"
tar --no-same-owner --no-overwrite-dir --strip-components=1 -xf "$archive" -C "$extract_dir"
mkdir -p "$cache_dir"
cp -a "$extract_dir"/. "$cache_dir"/
test -x "${cache_dir}/uv"
test -x "${cache_dir}/uvx"
