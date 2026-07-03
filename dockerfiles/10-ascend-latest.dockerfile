# Layer 10: Ascend-Latest
# 发布补丁层：应用 latest.txt 版本更新 + 最终镜像元数据
# 使用 mamba base 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

# Refresh only the small patch manifest from the current build context.
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/10-ascend-latest/latest.txt ${REQUIREMENTS_DIR}/latest.txt

SHELL ["/bin/bash", "-c"]

# --- 从 staging 拷贝安装脚本（层 10 无软件包，仅有 latest 补丁脚本） ---
COPY tmp_versions/${BUILD_VERSION}/10-ascend-latest/${TARGETARCH}/ /tmp/stage/
RUN /tmp/stage/install/install.sh

# 安装 smoke test 工具
COPY smoke_tests/ascend_container_smoke.py /opt/ascend-smoke/ascend_container_smoke.py
COPY smoke_tests/ascend-container-smoke /usr/local/bin/ascend-container-smoke
RUN chmod 755 /usr/local/bin/ascend-container-smoke /opt/ascend-smoke/ascend_container_smoke.py

# 安装分层 smoke test 运行器
COPY smoke_tests/run_layer_tests.sh /usr/local/bin/ascend-layer-tests
RUN chmod 755 /usr/local/bin/ascend-layer-tests

# 镜像元信息
RUN mkdir -p /etc/Ascend
COPY tmp/image.info /etc/Ascend/image.info
COPY tmp/ascend_install.md /opt/ascend_install.md

COPY config/artifacts/10-ascend-latest/test/ /opt/smoke-tests/10-ascend-latest/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
