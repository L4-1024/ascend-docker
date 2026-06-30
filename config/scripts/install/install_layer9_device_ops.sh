#!/usr/bin/env bash
# Layer 9: 设备特定 CANN 算子安装脚本
# 从 /tmp/staging/ 安装设备 ops .run 文件
set -euo pipefail

STAGING_DIR="${STAGING_DIR:-/tmp/staging}"
CANN_VERSION="${CANN_VERSION:?CANN_VERSION is required}"
CANN_OPS_PACKAGE="${CANN_OPS_PACKAGE:?CANN_OPS_PACKAGE is required}"

echo "=== Layer 9: Installing device CANN ops (${CANN_OPS_PACKAGE}) ==="

# 设置 CANN 环境
export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest
source /usr/local/Ascend/ascend-toolkit/set_env.sh

# 安装设备 ops
ops_run="$(find "${STAGING_DIR}" -maxdepth 1 -name "${CANN_OPS_PACKAGE}_${CANN_VERSION}_linux-*.run" | head -n 1)"
test -n "${ops_run}"
bash "${ops_run}" --install --force --nox11 --quiet --install-for-all

# --- 分层优化：将大文件移到临时目录 ---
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

# 清理
rm -rf "${STAGING_DIR}"

echo "=== Layer 9: Device CANN ops installation complete ==="
