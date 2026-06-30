# Layer 9: Ascend-Device
# 设备特定 CANN 算子层
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG CANN_VERSION=place_holder
ARG DEVICE=place_holder
ARG CANN_OPS_PACKAGE=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# --- 从 staging 安装设备 ops ---
COPY tmp_versions/${BUILD_VERSION}/9-ascend-device/${TARGETARCH}/ /tmp/staging/
COPY config/scripts/install/install_layer9_device_ops.sh /tmp/install_layer.sh

RUN chmod +x /tmp/install_layer.sh && \
    CANN_VERSION=${CANN_VERSION} CANN_OPS_PACKAGE=${CANN_OPS_PACKAGE} /tmp/install_layer.sh && \
    rm -f /tmp/install_layer.sh

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    CANN_VERSION=place_holder

RUN rm -rf /usr/local/Ascend/cann-${CANN_VERSION}/opp /usr/local/Ascend/cann-${CANN_VERSION}/tools

COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=builder /tmp/cann-layer-split/opp-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/
COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-device-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-legacy-a-m/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-legacy-n-z/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=builder /tmp/cann-layer-split/tools/ /usr/local/Ascend/cann-${CANN_VERSION}/tools/
COPY --from=builder /etc/Ascend /etc/Ascend

RUN find /usr/local/Ascend/cann-${CANN_VERSION} -name .ascend-docker-empty -delete

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
