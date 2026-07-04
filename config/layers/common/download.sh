#!/usr/bin/env bash
set -euo pipefail

download_file() {
  local url="$1"
  local target="$2"
  mkdir -p "$(dirname "$target")"
  if [ -s "$target" ]; then
    echo "file exists, skip: $target"
    return
  fi

  # Download to a temporary partial file first. Some mirrors/HTTP paths can
  # leave a truncated file after retry exhaustion; publishing only after a
  # successful wget prevents later validation/extract steps from consuming
  # corrupt archives.
  local partial="${target}.part.$$"
  rm -f "$partial"
  if wget --no-check-certificate --progress=dot:giga --timeout=30 --tries=8 --continue -O "$partial" "$url"; then
    mv -f "$partial" "$target"
  else
    local rc=$?
    rm -f "$partial"
    return "$rc"
  fi
}

download_wheel() {
  local url="$1"
  local target="$2"
  download_file "$url" "$target"
  unzip -t "$target" >/dev/null
}

artifact_url() {
  local template="$1"
  local value="$template"
  value="${value//\{download_base_url\}/${DOWNLOAD_BASE_URL%/}}"
  value="${value//\{version\}/${ARTIFACT_VERSION}}"
  value="${value//\{cpu_arch\}/${CPU_ARCH}}"
  value="${value//\{container_arch\}/${CONTAINER_ARCH}}"
  value="${value//\{device\}/${DEVICE}}"
  value="${value//\{wheel\}/${WHEEL:-}}"
  value="${value//\{package\}/${PACKAGE:-}}"
  value="${value//\{release_tag\}/${RELEASE_TAG:-}}"
  value="${value//\{node_arch\}/${NODE_ARCH:-}}"
  value="${value//\{device_cann_ops_package\}/${ARTIFACT_CONTEXT_DEVICE_CANN_OPS_PACKAGE:-}}"
  printf '%s\n' "$value"
}

container_arch_from_cpu() {
  case "$1" in
    x86_64) printf '%s\n' amd64 ;;
    aarch64) printf '%s\n' arm64 ;;
    *) printf '%s\n' "$1" ;;
  esac
}
