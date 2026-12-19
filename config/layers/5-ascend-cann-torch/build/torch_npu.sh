#!/usr/bin/env bash
# 源码构建 torch_npu wheel（基于 Ascend/pytorch 仓库分支 v2.13.0-26.3.0）。
set -euxo pipefail

export MAX_JOBS="${MAX_JOBS:-8}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-8}"

set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

cd "${SOURCE_DIR}"

# 安装构建依赖
python -m pip install --no-cache-dir "setuptools-scm>=8.0" "cmake>=3.26" ninja pyyaml wheel nanobind pybind11

# 放宽 requirements.txt 中的 torch 精确版本约束，允许 base image 中的 CPU torch 版本
sed -i 's/torch==[0-9][0-9.]*/torch>=2.13.0/g' requirements.txt 2>/dev/null || true

# 构建 wheel
TORCH_DEVICE_BACKEND_AUTOLOAD=0 python setup.py build bdist_wheel

# 输出 wheel 到缓存目录
cp dist/torch_npu-*.whl "${OUT_DIR}/"
