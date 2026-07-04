# Layer 9: Ascend-Release
# 发布层：workspace 仓库安装（原层8合入）+ latest.txt 版本更新 + pip freeze + 最终镜像元数据
# 使用 mamba base 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

SHELL ["/bin/bash", "-c"]

# --- 从 staging 拷贝安装脚本（workspace 安装 + latest 补丁） ---
COPY stage/${BUILD_VERSION}/9-ascend-release/${TARGETARCH}/ /tmp/stage/
# 先安装 workspace 仓库（克隆 + editable install），再应用 latest.txt 补丁 + 生成 pip freeze
RUN /tmp/stage/install/install_workspace.sh && /tmp/stage/install/install.sh

# 安装 smoke test 工具
COPY smoke_tests/ascend_container_smoke.py /opt/ascend-smoke/ascend_container_smoke.py
COPY smoke_tests/ascend-container-smoke /usr/local/bin/ascend-container-smoke
RUN chmod 755 /usr/local/bin/ascend-container-smoke /opt/ascend-smoke/ascend_container_smoke.py

# 安装分层 smoke test 运行器
COPY smoke_tests/run_layer_tests.sh /usr/local/bin/ascend-layer-tests
RUN chmod 755 /usr/local/bin/ascend-layer-tests

# 镜像元信息
RUN mkdir -p /etc/Ascend
COPY cache/image.info /etc/Ascend/image.info
COPY cache/ascend_install.md /opt/ascend_install.md

COPY config/layers/9-ascend-release/test/ /opt/smoke-tests/9-ascend-release/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
