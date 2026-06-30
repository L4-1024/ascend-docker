# Layer 6: Python-Base
# 共享通用 Python 依赖层
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=place_holder

SHELL ["mamba", "run", "-n", "ascend-torch", "/bin/bash", "-o", "pipefail", "-c"]

ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/6-python-base/* ${REQUIREMENTS_DIR}/

# --- 从 staging 安装 ---
COPY tmp_versions/${BUILD_VERSION}/6-python-base/${TARGETARCH}/ /tmp/staging/
COPY config/scripts/install/install_layer6_python_base.sh /tmp/install_layer.sh
RUN chmod +x /tmp/install_layer.sh && /tmp/install_layer.sh && rm -f /tmp/install_layer.sh

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

COPY --from=builder /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-torch
COPY --from=builder /workspace/pypi-multi-version /workspace/pypi-multi-version

RUN ln -sf /opt/mamba/envs/ascend-torch /opt/mamba/envs/python-base

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
