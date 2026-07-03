# Layer 8: Git-Source
# 共享 runtime/validation 层：workspace 仓库安装
# 使用 mamba base 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG WORKSPACE_STAGE=/opt/ascend-workspace-stage

SHELL ["/bin/bash", "-c"]
ENV PATH=/opt/mamba/bin:${PATH}

# --- 从 staging 拷贝安装脚本（层 8 无软件包，仅有 git clone 脚本） ---
COPY tmp_versions/${BUILD_VERSION}/8-git-source/${TARGETARCH}/ /tmp/stage/
RUN /tmp/stage/install/install.sh

COPY config/artifacts/8-git-source/test/ /opt/smoke-tests/8-git-source/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
