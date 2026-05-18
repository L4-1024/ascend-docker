#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

case "${CPU_ARCH}" in
  x86_64) NODE_ARCH=x64 ;;
  aarch64) NODE_ARCH=arm64 ;;
  *) NODE_ARCH="${CPU_ARCH}" ;;
esac
export NODE_ARCH

work_dir="$(mktemp -d)"
trap 'rm -rf "${work_dir}"' EXIT

archive="${work_dir}/node-${ARTIFACT_VERSION}-linux-${NODE_ARCH}.tar.xz"
source_dir="${work_dir}/node-${ARTIFACT_VERSION}-linux-${NODE_ARCH}"
cache_dir="${ARTIFACT_CACHE_DIR}"
url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"

if [ -x "${cache_dir}/bin/node" ]; then
  echo "nodejs cache exists, skip: ${cache_dir}"
  exit 0
fi

download_file "$url" "$archive"
tar -tf "$archive" >/dev/null
rm -rf "$cache_dir"
mkdir -p "$cache_dir"
tar -xf "$archive" -C "${work_dir}/"
mv "$source_dir"/* "$cache_dir"/
test -x "${cache_dir}/bin/node"
