# Layer 8: Ascend-Device
# 设备特定 CANN 算子层 + 设备特定 vLLM-Ascend（A2/A3/A5 各自独立安装）
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG CANN_VERSION=place_holder
ARG DEVICE=place_holder
ARG CANN_OPS_PACKAGE=place_holder
ARG PYTHON_VERSION=3.13

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Build-time only (installer stage): bypass pytorch/cpuinfo#457 SIGSEGV on ARM64 64KB-page hosts
ENV OMP_NUM_THREADS=4

# 硬链接快照当前 cann 目录与 mamba 目录，用于提取设备特定增量
RUN cp -al /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann-snapshot && \
    cp -al /opt/mamba /opt/mamba-snapshot

RUN --mount=type=bind,source=stage/${BUILD_VERSION}/8-ascend-device/${DEVICE}/${TARGETARCH},target=/tmp/stage,ro \
    --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv \
    CANN_VERSION=${CANN_VERSION} CANN_OPS_PACKAGE=${CANN_OPS_PACKAGE} /tmp/stage/install/install.sh && \
    /tmp/stage/install/install_vllm_ascend.sh && \
    CANN_VERSION=${CANN_VERSION} /tmp/stage/install/split_cann_layers.sh && \
    rsync -a --compare-dest=/usr/local/Ascend/cann-snapshot/ /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-delta/ && \
    rsync -a --compare-dest=/opt/mamba-snapshot/ /opt/mamba/ /opt/mamba-delta/ && \
    rm -rf /usr/local/Ascend/cann-snapshot /opt/mamba-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    CANN_VERSION=place_holder \
    PYTHON_VERSION=3.13 \
    WORKSPACE=/workspace

RUN rm -rf /usr/local/Ascend/cann-${CANN_VERSION}/opp /usr/local/Ascend/cann-${CANN_VERSION}/tools

COPY --from=installer /opt/mamba-delta /opt/mamba
COPY --from=installer /usr/local/Ascend/cann-delta/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=installer /tmp/cann-layer-split/opp-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/
COPY --from=installer /tmp/cann-layer-split/opp-tbe-kernel-device-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=installer /tmp/cann-layer-split/opp-tbe-kernel-legacy-a-m/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=installer /tmp/cann-layer-split/opp-tbe-kernel-legacy-n-z/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=installer /tmp/cann-layer-split/tools/ /usr/local/Ascend/cann-${CANN_VERSION}/tools/
COPY --from=installer /etc/Ascend /etc/Ascend

RUN find /usr/local/Ascend/cann-${CANN_VERSION} -name .ascend-docker-empty -delete && \
    site_packages="/opt/mamba/lib/python${PYTHON_VERSION}/site-packages" && \
    test -e "${site_packages}/vllm_ascend" && \
    mkdir -p "${WORKSPACE}" && \
    rm -rf "${WORKSPACE}/vllm-ascend" && \
    ln -s "${site_packages}/vllm_ascend" "${WORKSPACE}/vllm-ascend"

COPY config/layers/8-ascend-device/test/ /opt/smoke-tests/8-ascend-device/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
