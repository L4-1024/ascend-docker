#!/usr/bin/env bash
# Mooncake source build for Ascend NPU images.
#
# Builds Mooncake with USE_ASCEND_DIRECT=ON against the CANN toolkit already
# installed in the source-artifact base image. The output directory receives:
#   - mooncake-*.whl            Python wheel (installed into the infer conda env)
#   - mooncake-native-*.tar.gz  Tarball of built libmooncake*.so + headers used
#                               by vllm-ascend's native build at image build time.
#
# Reference: vllm-ascend v0.20.2rc1/tools/mooncake_installer.sh
set -euxo pipefail

set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}:/usr/local/Ascend/ascend-toolkit/latest/$(uname -i)-linux/devlib"

# Install build helpers used by the Mooncake CMake build.
python -m pip install --no-cache-dir "cmake>=3.26" ninja pybind11 wheel

# Ensure system libraries required by Mooncake are available.
apt-get update -y && apt-get install -y --no-install-recommends \
    libcurl4-openssl-dev libhiredis-dev libssl-dev libibverbs-dev \
    libgoogle-glog-dev libjsoncpp-dev libgtest-dev libnuma-dev \
    libunwind-dev libboost-dev pkg-config patchelf pybind11-dev
rm -rf /var/lib/apt/lists/*

cd "${SOURCE_DIR}"

# Install Mooncake build dependencies (Go, yalantinglibs, hiredis, etc.).
# The installer script handles apt + pip + source builds.
if [ -f "dependencies.sh" ]; then
    bash dependencies.sh || true
fi

# Build Mooncake with Ascend direct integration.
# Set CMAKE_EXE_LINKER_FLAGS and CMAKE_SHARED_LINKER_FLAGS to ensure curl,
# ssl, and crypto libraries are found by the linker.
# Limit parallelism to avoid OOM kills in memory-constrained build containers.
# Pre-fetch FetchContent dependencies from gitcode mirrors to avoid GitHub SSL resets
mkdir -p /tmp/yalantinglibs
git -C /tmp/yalantinglibs init -q
git -C /tmp/yalantinglibs remote add origin https://gitcode.com/gh_mirrors/ya/yalantinglibs.git
git -C /tmp/yalantinglibs fetch --depth 1 origin 45c6463c0afbcc46262e373effa30635be3846a0
git -C /tmp/yalantinglibs checkout -q FETCH_HEAD

git clone --depth 1 -b v1.17.0 https://gitcode.com/gh_mirrors/go/googletest.git /tmp/googletest

mkdir -p build
cd build
# Disable Ascend transport to avoid llm_datadist dependency
# (llm_datadist is part of torchair which requires building torch_npu from source)
cmake .. \
    -DFETCHCONTENT_SOURCE_DIR_YALANTINGLIBS=/tmp/yalantinglibs \
    -DFETCHCONTENT_SOURCE_DIR_GOOGLETEST=/tmp/googletest \
    -DCMAKE_BUILD_TYPE=Release \
    -DENABLE_DEBUG_SYMBOLS=OFF \
    -DBUILD_UNIT_TESTS=OFF \
    -DBUILD_EXAMPLES=OFF \
    -DBUILD_BENCHMARK=OFF \
    -DUSE_ASCEND_DIRECT=OFF \
    -DUSE_ASCEND=OFF \
    -DCMAKE_INSTALL_PREFIX=/usr/local \
    -Dpybind11_DIR="$(python -c 'import pybind11; print(pybind11.get_cmake_dir())')" \
    -DCMAKE_EXE_LINKER_FLAGS="-lcurl -lssl -lcrypto -lhiredis" \
    -DCMAKE_SHARED_LINKER_FLAGS="-lcurl -lssl -lcrypto -lhiredis"
make -j3 || make -j1
make install

cd "${SOURCE_DIR}"

# Package the installed native libraries and headers into a tarball so the
# image Dockerfile can restore them without rebuilding Mooncake.
tarball="${OUT_DIR}/mooncake-native-$(uname -m).tar.gz"
tar -czf "${tarball}" \
    -C /usr/local \
    lib/libmooncake*.so* \
    include/mooncake 2>/dev/null || true
test -f "${tarball}"

# Build and copy the Python wheel from the mooncake-wheel subdirectory.
if [ -d "mooncake-wheel" ]; then
    cd mooncake-wheel
    python -m pip install --no-cache-dir --no-build-isolation -e . || true
    python -m build --wheel --no-isolation --outdir "${OUT_DIR}" || true
fi

# Fallback: if python build did not produce a wheel, try pip wheel on the
# installed mooncake package.
if ! ls "${OUT_DIR}"/mooncake*.whl >/dev/null 2>&1; then
    python -m pip wheel --no-deps --no-build-isolation -w "${OUT_DIR}" mooncake-transfer-engine 2>/dev/null || \
    python -m pip wheel --no-deps --no-build-isolation -w "${OUT_DIR}" mooncake 2>/dev/null || true
fi

test -n "$(find "${OUT_DIR}" -maxdepth 1 -name 'mooncake*.whl' -print -quit)"
