# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG CANN_VERSION=place_holder
ARG DEVICE=place_holder
ARG CANN_OPS_PACKAGE=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY tmp/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run /tmp/cann/

RUN set -eux; \
    export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh; \
    ops_run="$(find /tmp/cann -maxdepth 1 -name "${CANN_OPS_PACKAGE}_${CANN_VERSION}_linux-*.run" | head -n 1)"; \
    test -n "${ops_run}"; \
    bash "${ops_run}" --install --force --nox11 --quiet --install-for-all; \
    rm -rf /tmp/cann

RUN mv /usr/local/Ascend/cann-${CANN_VERSION}/opp /tmp/ && \
    mv /usr/local/Ascend/cann-${CANN_VERSION}/tools /tmp/

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    CANN_VERSION=place_holder

COPY --from=builder /tmp/tools /usr/local/Ascend/cann-${CANN_VERSION}/tools
COPY --from=builder /tmp/opp /usr/local/Ascend/cann-${CANN_VERSION}/opp
COPY --from=builder /etc/Ascend /etc/Ascend

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
