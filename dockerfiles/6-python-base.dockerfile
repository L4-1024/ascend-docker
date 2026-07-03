# Layer 6: Python-Base
# 共享通用 Python 依赖层
# 所有包安装到 mamba base 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG PYTHON_VERSION=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}

# 快照当前 /opt/mamba，用于后续提取增量
RUN cp -a /opt/mamba /opt/mamba-snapshot
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/6-python-base/* ${REQUIREMENTS_DIR}/

# --- 从 staging 拷贝所有脚本和软件包 ---
COPY tmp_versions/${BUILD_VERSION}/6-python-base/${TARGETARCH}/ /tmp/stage/
RUN \
    /tmp/stage/install/install_deps.sh && \
    /tmp/stage/install/install_multi_version.sh

# 提取增量文件（相比 base image 的 /opt/mamba）
RUN rsync -a --compare-dest=/opt/mamba-snapshot/ /opt/mamba/ /opt/mamba-delta/ && \
    rm -rf /opt/mamba-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

# 复制更新后的 mamba base 环境
COPY --from=installer /opt/mamba-delta /opt/mamba
COPY --from=installer /workspace/pypi-multi-version /workspace/pypi-multi-version

COPY config/artifacts/6-python-base/test/ /opt/smoke-tests/6-python-base/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
