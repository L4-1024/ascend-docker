#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/artifacts/download-common.sh"

rust_target="${ARTIFACT_CONTEXT_TARGET:-}"
if [ -z "$rust_target" ]; then
  echo "missing rust target for CPU_ARCH=${CPU_ARCH}" >&2
  exit 1
fi

cache_dir="${ARTIFACT_CACHE_DIR}"
rustc_bin="${cache_dir}/rust/bin/rustc"
cargo_bin="${cache_dir}/rust/bin/cargo"
if [ -x "$rustc_bin" ] && [ -x "$cargo_bin" ]; then
  echo "rustup cache exists, skip: ${cache_dir}"
  exit 0
fi

work_dir="$(mktemp -d)"
trap 'rm -rf "${work_dir}"' EXIT

IFS=',' read -r -a dist_base_urls <<< "${DOWNLOAD_DIST_BASE_URLS:-}"
if [ "${#dist_base_urls[@]}" -eq 0 ]; then
  dist_base_urls=("https://static.rust-lang.org/dist")
fi

manifest_path="${work_dir}/channel-rust-stable-${rust_target}.toml"
archive_path="${work_dir}/rust-stable-${rust_target}.tar.xz"
downloaded=false
last_error=

for raw_base_url in "${dist_base_urls[@]}"; do
  dist_base_url="${raw_base_url%/}"
  [ -n "$dist_base_url" ] || continue
  if (
    download_file "${dist_base_url}/channel-rust-stable.toml" "$manifest_path"
    rust_url="$(awk -v section="[pkg.rust.target.${rust_target}]" '
      $0 == section { in_section = 1; next }
      /^\[/ { in_section = 0 }
      in_section && $1 == "url" {
        value = $0
        sub(/^[^=]*= */, "", value)
        gsub(/"/, "", value)
        print value
        exit
      }
    ' "$manifest_path")"
    [ -n "$rust_url" ]
    rust_url="${rust_url/https:\/\/static.rust-lang.org\/dist/${dist_base_url}}"
    download_file "$rust_url" "$archive_path"
    tar -tf "$archive_path" >/dev/null
  ); then
    downloaded=true
    break
  else
    last_error="failed with ${dist_base_url}"
    rm -f "$manifest_path" "$archive_path"
  fi
done

if [ "$downloaded" != true ]; then
  echo "Rust toolchain download failed: ${last_error}" >&2
  exit 1
fi

archive_listing="${work_dir}/rust-archive-listing.txt"
tar -tf "$archive_path" > "$archive_listing"
source_dir="$(awk -F/ -v target="$rust_target" '$1 ~ /^rust-/ && $1 ~ target "$" { print $1; exit }' "$archive_listing")"
if [ -z "$source_dir" ]; then
  echo "unexpected Rust archive layout: ${archive_path}" >&2
  exit 1
fi

rm -rf "${cache_dir}/rust"
mkdir -p "$cache_dir"
tar --no-same-owner --no-overwrite-dir -xf "$archive_path" -C "$work_dir"
cd "${work_dir}/${source_dir}"
./install.sh --prefix="${cache_dir}/rust" --disable-ldconfig
test -x "$rustc_bin"
test -x "$cargo_bin"
