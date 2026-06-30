# Layer 10: Ascend-Latest
# 发布补丁层：应用 latest.txt 版本更新 + 最终镜像元数据
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

# Refresh only the small patch manifest from the current build context.
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/10-ascend-latest/latest.txt ${REQUIREMENTS_DIR}/latest.txt

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]

# --- 从脚本安装 latest 补丁 ---
COPY config/scripts/install/install_layer10_latest.sh /tmp/install_layer.sh
RUN chmod +x /tmp/install_layer.sh && /tmp/install_layer.sh && rm -f /tmp/install_layer.sh

# 安装 smoke test 工具
COPY smoke_tests/ascend_container_smoke.py /opt/ascend-smoke/ascend_container_smoke.py
COPY smoke_tests/ascend-container-smoke /usr/local/bin/ascend-container-smoke
RUN chmod 755 /usr/local/bin/ascend-container-smoke /opt/ascend-smoke/ascend_container_smoke.py

# 镜像元信息
RUN mkdir -p /etc/Ascend
COPY tmp/image.info /etc/Ascend/image.info
COPY tmp/ascend_install.md /opt/ascend_install.md

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
