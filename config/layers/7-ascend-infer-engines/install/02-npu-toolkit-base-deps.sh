#!/usr/bin/env bash
# software: mindstudio_jupyter, onnxruntime_cann, triton_ascend, torchvision_npu, mooncake (native libs)
# 安装 NPU 工具包 wheel + 推理引擎基础依赖 (02-npu-toolkit-base-deps.txt) + Mooncake native libraries
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 7: Installing NPU toolkit and inference base deps ==="

# --- NPU 工具包 ---
# 使用 find 收集所有匹配的 wheel 文件
toolkit_wheels=()
for pattern in mindstudio_insight_jupyterlab-*.whl onnxruntime_cann-*.whl triton_ascend-*.whl; do
    while IFS= read -r -d '' wheel; do
        toolkit_wheels+=("$wheel")
    done < <(find "${STAGE_DIR}" -maxdepth 1 -name "$pattern" -print0 2>/dev/null)
done

if [ ${#toolkit_wheels[@]} -gt 0 ]; then
    uv pip install "${toolkit_wheels[@]}" \
        --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt"
fi

# CANN 9.2.5 公开头文件移除了 MSPROF_GE_TASK_TYPE_{AIV,MIX_AIC,MIX_AIV}，注入兼容宏定义避免 Triton 内核编译失败
site_packages="$(/opt/mamba/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
triton_profiler_h="${site_packages}/triton/backends/ascend/launcher_src/launcher_profiler.h"
if [ -f "${triton_profiler_h}" ] && ! grep -q 'MSPROF_GE_TASK_TYPE_MIX_AIC 4' "${triton_profiler_h}"; then
    /opt/mamba/bin/python - "${triton_profiler_h}" << 'PYPATCH'
import pathlib, sys
hp = pathlib.Path(sys.argv[1])
src = hp.read_text(encoding="utf-8")
compat = (
    "#ifndef MSPROF_GE_TASK_TYPE_AIV\n#define MSPROF_GE_TASK_TYPE_AIV 2\n#endif\n"
    "#ifndef MSPROF_GE_TASK_TYPE_MIX_AIC\n#define MSPROF_GE_TASK_TYPE_MIX_AIC 4\n#endif\n"
    "#ifndef MSPROF_GE_TASK_TYPE_MIX_AIV\n#define MSPROF_GE_TASK_TYPE_MIX_AIV 5\n#endif\n"
)
anchor = "inline uint32_t profileTaskType"
if anchor in src:
    src = src.replace(anchor, compat + anchor, 1)
else:
    src = compat + src
hp.write_text(src, encoding="utf-8")
print(f"Patched CANN 9.2.5 MSPROF_GE_TASK_TYPE macros in {hp}")
PYPATCH
fi
# --- 推理引擎基础依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/02-npu-toolkit-base-deps.txt" \
    --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt"
# --- 显式安装 outlines-core（被 npu-exclude.txt 排除以防止 sdist Rust 编译） ---
# 02-npu-toolkit-base-deps.txt 已 pin 版本，但 exclude 阻止了安装；显式补装 cp313 wheel。
uv pip install outlines-core==0.2.14
# --- Mooncake native libraries ---
mooncake_tarball=$(find "${STAGE_DIR}" -maxdepth 1 -name 'mooncake-native-*.tar.gz' | head -n 1)
mooncake_native_installed=false
if [ -n "${mooncake_tarball}" ] && [ -s "${mooncake_tarball}" ]; then
    file_count=$(tar -tzf "${mooncake_tarball}" 2>/dev/null | grep -cv '^\./\?$' || true)
    if [ "${file_count}" -gt 0 ]; then
        echo "Installing mooncake native libraries (${file_count} files)"
        tar -xzf "${mooncake_tarball}" -C /usr/local
        ldconfig
        mooncake_native_installed=true
    fi
fi

# Ensure mooncake directories always exist so the Dockerfile COPY succeeds
# even when the native build did not produce files (e.g. arm64).
if [ "${mooncake_native_installed}" = false ]; then
    echo "Mooncake native tarball missing or empty; creating placeholder directories"
    mkdir -p /usr/local/include/mooncake
    mkdir -p /usr/local/lib
    touch /usr/local/lib/.mooncake-lib-placeholder
    touch /usr/local/lib/libmooncake-no-native.so
fi

echo "=== Layer 7: NPU toolkit + inference base deps installation complete ==="
