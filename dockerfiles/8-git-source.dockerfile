# Layer 8: Git-Source
# 共享 runtime/validation 层：workspace 仓库安装
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG MAMBA_ENV=place_holder
ARG TARGETARCH
ARG WORKSPACE_STAGE=/opt/ascend-workspace-stage

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]
ENV PATH=/opt/mamba/envs/ascend-torch/bin:${PATH}

# --- 从脚本安装 workspace 仓库 ---
COPY config/scripts/install/install_layer8_git_source.sh /tmp/install_layer.sh
RUN chmod +x /tmp/install_layer.sh && /tmp/install_layer.sh && rm -f /tmp/install_layer.sh

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
