ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

# Refresh only the small patch manifest from the current build context.
# Layer 10 is intentionally a thin release patch layer over the single unified Python environment.
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/10-ascend-latest/latest.txt ${REQUIREMENTS_DIR}/latest.txt

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]

# 所有环境名（ascend-torch, ascend-mind, ascend-infer）现在都是指向同一个 ascend-torch 的 symlink。
# 只需对一个真实环境做 pip freeze 和 patch，但保留三个名字的快照文件以兼容下游工具。
RUN mkdir -p /opt/requirements && \
    /opt/mamba/envs/ascend-torch/bin/pip freeze > /opt/requirements/ascend-torch-base.txt && \
    cp /opt/requirements/ascend-torch-base.txt /opt/requirements/ascend-mind-base.txt && \
    cp /opt/requirements/ascend-torch-base.txt /opt/requirements/ascend-infer-base.txt

RUN set -eux; \
    latest_file="${REQUIREMENTS_DIR}/latest.txt"; \
    patch_file="/tmp/latest-requirements/all.txt"; \
    rm -rf /tmp/latest-requirements && mkdir -p /tmp/latest-requirements; \
    : > "${patch_file}"; \
    if [ -s "${latest_file}" ] && grep -Ev '^\s*(#|$)' "${latest_file}" >/dev/null; then \
        awk -v out="${patch_file}" '\
            /^[[:space:]]*(#|$)/ { next } \
            /^\[[^]]+\][[:space:]]*$/ { next } \
            { print >> out }' "${latest_file}"; \
        if grep -Ev '^\s*(#|$)' "${patch_file}" >/dev/null; then \
            uv pip install --python "/opt/mamba/envs/ascend-torch/bin/python" \
                -r "${patch_file}" \
                --exclude "${REQUIREMENTS_DIR}/exclude.txt" && \
    uv cache clean; \
        else \
            echo "No latest patch requirements to install"; \
        fi; \
    else \
        echo "No latest patch requirements to install"; \
    fi && \
    /opt/mamba/envs/ascend-torch/bin/pip freeze > /opt/requirements/ascend-torch.txt && \
    cp /opt/requirements/ascend-torch.txt /opt/requirements/ascend-mind.txt && \
    cp /opt/requirements/ascend-torch.txt /opt/requirements/ascend-infer.txt

COPY smoke_tests/ascend_container_smoke.py /opt/ascend-smoke/ascend_container_smoke.py
COPY smoke_tests/ascend-container-smoke /usr/local/bin/ascend-container-smoke

RUN chmod 755 /usr/local/bin/ascend-container-smoke /opt/ascend-smoke/ascend_container_smoke.py

RUN mkdir -p /etc/Ascend
COPY tmp/image.info /etc/Ascend/image.info
COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
