# 源码 artifact 构建镜像：在 Ascend base image 里 clone 源码 + 跑 build 脚本，wheel 经 scratch 层扁平导出到 host cache。
# 由 build_system/artifacts/prepare.py::_build_source_wheel_artifact_single 用
# `docker buildx build --builder multi-arch-builder -o type=local,dest=<cache_dir>` 调用。
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG SOURCE_ARTIFACT=place_holder
ARG SOURCE_ARTIFACT_VERSION=place_holder
ARG SOURCE_ARTIFACT_SCRIPT=place_holder
ARG SOURCE_REPO=place_holder
ARG SOURCE_REF=
ARG SOURCE_DEPTH=
ARG PYTHON_VERSION
ARG DEVICE=
ARG SOURCE_CONTEXT_DIR=cache/.source-context
# 版本变量（由 prepare.py 动态提取并传递）
ARG TORCH_VERSION=
ARG TORCH_NPU_VERSION=
ARG TORCHVISION_VERSION=
ARG TORCHAUDIO_VERSION=
ARG CANN_VERSION=
ARG MAX_JOBS=
ARG CMAKE_BUILD_PARALLEL_LEVEL=

ENV WORKSPACE=/workspace \
    TORCH_DEVICE_BACKEND_AUTOLOAD=0 \
    OMP_NUM_THREADS=4 \
    OUT_DIR=/out \
    MAMBA_INSTALL_PATH=/opt/mamba \
    PATH=/opt/mamba/bin:${PATH}

COPY config/layers/ /artifacts/
# 只拷贝 host context 中需要的 artifact（由 prepare.py 准备到 .source-context 目录）
COPY ${SOURCE_CONTEXT_DIR}/ /host_cache/
COPY config/forge/entrypoint.sh /entrypoint.sh
RUN --mount=type=cache,id=uv-forge-${TARGETARCH},target=/root/.cache/uv chmod +x /entrypoint.sh && /entrypoint.sh

### 输出层：扁平导出 /out/* 到 host cache（无 <name>/ 嵌套）
FROM scratch AS output
COPY --from=builder /out/ /
