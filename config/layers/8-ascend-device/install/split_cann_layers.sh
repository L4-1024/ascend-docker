#!/usr/bin/env bash
# software: cann_device_ops (分层优化部分)
# 将 CANN opp/tools 按字母分桶移到临时目录，优化 Docker 层缓存
set -euo pipefail

CANN_VERSION="${CANN_VERSION:?CANN_VERSION is required}"

echo "=== Layer 9: Splitting CANN layers for optimization ==="

cann_root="/usr/local/Ascend/cann-${CANN_VERSION}"
split_root="/tmp/cann-layer-split"
mkdir -p \
    "${split_root}/opp-rest" \
    "${split_root}/opp-tbe-kernel-device-rest" \
    "${split_root}/opp-tbe-kernel-legacy-a-m" \
    "${split_root}/opp-tbe-kernel-legacy-n-z" \
    "${split_root}/tools"

move_contents() {
    local src_dir="$1" dst_dir="$2"
    test -d "${src_dir}" || return 0
    mkdir -p "${dst_dir}"
    find "${src_dir}" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do
        mv "${path}" "${dst_dir}/"
    done
    rmdir "${src_dir}"
}

move_legacy_partition() {
    local src_dir="$1" device_kernel="$2"
    test -d "${src_dir}" || return 0
    find "${src_dir}" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do
        local name first bucket dst_dir
        name="$(basename "${path}")"
        first="$(printf '%s' "${name:0:1}" | tr '[:upper:]' '[:lower:]')"
        case "${first}" in
            [a-m]) bucket="legacy-a-m" ;;
            *) bucket="legacy-n-z" ;;
        esac
        dst_dir="${split_root}/opp-tbe-kernel-${bucket}/${device_kernel}/ops_legacy"
        mkdir -p "${dst_dir}"
        mv "${path}" "${dst_dir}/"
    done
    rmdir "${src_dir}"
}

move_device_kernel_contents() {
    local src_dir="$1" device_kernel
    device_kernel="$(basename "${src_dir}")"
    move_legacy_partition "${src_dir}/ops_legacy" "${device_kernel}"
    move_contents "${src_dir}" "${split_root}/opp-tbe-kernel-device-rest/${device_kernel}"
}

tbe_root="${cann_root}/opp/built-in/op_impl/ai_core/tbe"
kernel_root="${tbe_root}/kernel"
if [ -d "${kernel_root}" ]; then
    find "${kernel_root}" -mindepth 1 -maxdepth 1 -type d -print0 | while IFS= read -r -d '' device_kernel_dir; do
        [ -d "${device_kernel_dir}/ops_legacy" ] || continue
        move_device_kernel_contents "${device_kernel_dir}"
    done
fi
move_contents "${cann_root}/opp" "${split_root}/opp-rest"
move_contents "${cann_root}/tools" "${split_root}/tools"
find "${split_root}" -type d -empty -exec touch "{}/.ascend-docker-empty" \;

# 清理 stage 目录
# stage 目录为 BuildKit 只读 bind mount，无需清理

echo "=== Layer 9: CANN layer split complete ==="
