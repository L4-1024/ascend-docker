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

ENV WORKSPACE=/workspace \
    OUT_DIR=/out \
    MAMBA_INSTALL_PATH=/opt/mamba \
    PATH=/opt/mamba/bin:${PATH}

COPY config/layers/ /artifacts/
COPY config/forge/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && /entrypoint.sh

### 输出层：扁平导出 /out/* 到 host cache（无 <name>/ 嵌套）
FROM scratch AS output
COPY --from=builder /out/ /
