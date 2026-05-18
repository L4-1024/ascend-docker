# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG TARGETARCH
ARG CANN_VERSION=place_holder
ARG DEVICE=place_holder
ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder

COPY tmp/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/ops.run /tmp/cann/ops.run

RUN set -eux; \
    test -f /tmp/cann/ops.run; \
    bash /tmp/cann/ops.run --install --force --nox11 --quiet --install-for-all; \
    rm -rf /tmp/cann

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"
