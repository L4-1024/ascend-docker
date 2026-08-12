# Layer 8: Ascend-Device
# 设备特定 CANN 算子层
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG CANN_VERSION=place_holder
ARG DEVICE=place_holder
ARG CANN_OPS_PACKAGE=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# --- 从 staging 拷贝所有脚本和软件包 ---
COPY stage/${BUILD_VERSION}/8-ascend-device/${TARGETARCH}/ /tmp/stage/

# 快照当前 cann 目录，用于后续提取 device ops 增量
RUN cp -a /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann-snapshot

RUN \
    CANN_VERSION=${CANN_VERSION} CANN_OPS_PACKAGE=${CANN_OPS_PACKAGE} /tmp/stage/install/install.sh && \
    CANN_VERSION=${CANN_VERSION} /tmp/stage/install/split_cann_layers.sh && \
    rsync -a --compare-dest=/usr/local/Ascend/cann-snapshot/ /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-delta/ && \
    rm -rf /usr/local/Ascend/cann-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    CANN_VERSION=place_holder

RUN rm -rf /usr/local/Ascend/cann-${CANN_VERSION}/opp /usr/local/Ascend/cann-${CANN_VERSION}/tools

COPY --from=installer /usr/local/Ascend/cann-delta/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=installer /tmp/cann-layer-split/opp-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/
COPY --from=installer /tmp/cann-layer-split/opp-tbe-kernel-device-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=installer /tmp/cann-layer-split/opp-tbe-kernel-legacy-a-m/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=installer /tmp/cann-layer-split/opp-tbe-kernel-legacy-n-z/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=installer /tmp/cann-layer-split/tools/ /usr/local/Ascend/cann-${CANN_VERSION}/tools/
COPY --from=installer /etc/Ascend /etc/Ascend

RUN find /usr/local/Ascend/cann-${CANN_VERSION} -name .ascend-docker-empty -delete

COPY config/layers/8-ascend-device/test/ /opt/smoke-tests/8-ascend-device/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
