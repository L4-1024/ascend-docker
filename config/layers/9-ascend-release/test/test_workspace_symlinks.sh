#!/usr/bin/env bash
# Layer 9 smoke test: /workspace 下的推理引擎软链接是否保留到最终镜像
#
# 防回归：install_workspace.sh 曾用 `rm -rf ${WORKSPACE}` 整删 /workspace，
# 把第 6/7 层 RUN 建好的 vllm / sglang / vllm_ascend 等软链接全部抹掉。
# 本测试确保这些链接在 release 层克隆完 workspace 仓库后依然存在且指向有效目标。
set -euo pipefail

echo "=== Layer 9: Testing /workspace inference symlinks ==="

WORKSPACE="${WORKSPACE:-/workspace}"
PYTHON_VERSION="${PYTHON_VERSION:-$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")}"
SITE_PACKAGES="/opt/mamba/lib/python${PYTHON_VERSION}/site-packages"

# name|expected_workspace_path|package_dir
# 必装（核心推理引擎，缺失即视为构建缺陷）
required=(
    "vllm|${WORKSPACE}/vllm|vllm"
    "vllm_omni|${WORKSPACE}/vllm_omni|vllm_omni"
    "sglang|${WORKSPACE}/sglang|sglang"
    "vllm_ascend|${WORKSPACE}/vllm-ascend|vllm_ascend"
)

# 可选（部分镜像可能未构建，缺失仅告警）
optional=(
    "deep_ep|${WORKSPACE}/sgl-kernel-npu/deep_ep|deep_ep"
    "sgl_kernel_npu|${WORKSPACE}/sgl-kernel-npu/sgl_kernel_npu|sgl_kernel_npu"
    "mooncake|${WORKSPACE}/mooncake|mooncake"
    "ms_service_profiler|${WORKSPACE}/mindstudio_service_profiler|ms_service_profiler"
)

check_symlink() {
    local name="$1" link_path="$2" pkg_dir="$3"
    local expected_target="${SITE_PACKAGES}/${pkg_dir}"

    if [ ! -L "${link_path}" ]; then
        echo "❌ ${name}: ${link_path} 不是符号链接（或不存在）"
        return 1
    fi
    # 链接目标必须可解析（包真实存在）
    if [ ! -e "${link_path}/" ]; then
        echo "❌ ${name}: 软链接目标不可达 -> $(readlink "${link_path}")"
        return 1
    fi
    # readlink 应指向对应 site-packages 子目录
    if [ "$(readlink "${link_path}")" != "${expected_target}" ]; then
        echo "❌ ${name}: 指向 $(readlink "${link_path}")，期望 ${expected_target}"
        return 1
    fi
    echo "✅ ${name} -> ${expected_target}"
    return 0
}

failed=0

echo "--- required symlinks ---"
for entry in "${required[@]}"; do
    IFS='|' read -r name link_path pkg_dir <<< "${entry}"
    if ! check_symlink "${name}" "${link_path}" "${pkg_dir}"; then
        failed=$((failed + 1))
    fi
done

echo "--- optional symlinks ---"
for entry in "${optional[@]}"; do
    IFS='|' read -r name link_path pkg_dir <<< "${entry}"
    if ! check_symlink "${name}" "${link_path}" "${pkg_dir}"; then
        echo "   ⚠️  可选链接 ${name} 缺失（部分镜像可能未构建，忽略）"
    fi
done

# 回归硬断言：必装链接若全部缺失，说明 rm -rf /workspace 回归
if [ ${failed} -ge ${#required[@]} ]; then
    echo "❌ 所有必装软链接均缺失 —— 疑似 install_workspace.sh 又整删了 /workspace" >&2
    exit 1
fi

if [ ${failed} -gt 0 ]; then
    echo "❌ ${failed} 个必装软链接校验失败" >&2
    exit 1
fi

echo "=== Layer 9: /workspace inference symlinks OK ==="
