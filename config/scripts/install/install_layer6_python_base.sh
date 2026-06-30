#!/usr/bin/env bash
# Layer 6: Python-Base 安装脚本
# 从 /tmp/staging/ 安装 CPU PyTorch + 通用 Python 依赖
set -euo pipefail

STAGING_DIR="${STAGING_DIR:-/tmp/staging}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"

echo "=== Layer 6: Installing CPU PyTorch and general Python deps ==="

# --- 预安装源码构建的包（避免 all-layer.txt 从 PyPI 安装时版本冲突） ---
for whl in torchcodec-*.whl yunchang-*.whl; do
    if compgen -G "${STAGING_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGING_DIR}/${whl}" --no-deps --no-cache-dir
    fi
done
uv cache clean

# --- 通用 Python 依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/all-layer.txt" \
    --exclude "${REQUIREMENTS_DIR}/exclude.txt" \
    --prerelease=allow \
    --no-cache-dir
uv cache clean

# --- 通用 Python 包（从 wheel 安装） ---
for whl in descript_audiotools-*.whl diffusers-*.whl; do
    if compgen -G "${STAGING_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGING_DIR}/${whl}" \
            --exclude "${REQUIREMENTS_DIR}/exclude.txt" --no-cache-dir
    fi
done
uv cache clean

# --- 多版本依赖安装（通过 PYTHONPATH 使用） ---
mkdir -p "/workspace/pypi-multi-version"
if [ -f "${REQUIREMENTS_DIR}/multi-version.txt" ]; then
    while IFS= read -r requirement; do
        requirement="${requirement%%#*}"
        requirement="$(echo "$requirement" | xargs)"
        [ -z "$requirement" ] && continue
        case "$requirement" in
            *==*)
                package="${requirement%%==*}"
                version="${requirement#*==}"
                ;;
            *)
                echo "multi-version requirement must be pinned with ==: ${requirement}" >&2
                exit 1
                ;;
        esac
        uv pip install "$requirement" \
            --target="/workspace/pypi-multi-version/${package}-${version}" \
            --no-cache-dir
    done < "${REQUIREMENTS_DIR}/multi-version.txt"
    uv cache clean
fi

# 清理
rm -rf "${STAGING_DIR}"

echo "=== Layer 6: CPU PyTorch + general Python deps installation complete ==="
