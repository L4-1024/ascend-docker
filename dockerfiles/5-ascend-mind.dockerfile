ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG MAMBA_MIND=ascend-mind
ARG MINDSPEED_VERSION=place_holder
ARG MINDSPEED_CORE_VERSION=26.0.0_core_r0.12.1
ARG MINDIE_VERSION=place_holder

RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN conda create -n $MAMBA_MIND --clone $MAMBA_ENV
SHELL ["mamba", "run", "-n", "ascend-mind", "/bin/bash", "-c"]

COPY tmp/mindie_sd/${MINDIE_VERSION}/${TARGETARCH}/mindiesd-*.whl /tmp/
COPY tmp/mindspeed/${MINDSPEED_CORE_VERSION}/mindspeed-*.whl /tmp/
COPY tmp/mindspeed_mm/${MINDSPEED_VERSION}/mindspeed_mm-*.whl /tmp/

RUN export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    mindspeed_mm_wheel=$(find /tmp -maxdepth 1 -name 'mindspeed_mm-*.whl' | head -n 1) && \
    uv pip install /tmp/mindspeed-*.whl "${mindspeed_mm_wheel}" /tmp/mindiesd-*.whl \
      --no-deps \
      --no-cache-dir && \
    uv pip install portalocker==2.8.2 rich==13.7.1 xlsxwriter==3.2.0 openpyxl==3.1.5 --no-cache-dir && \
    rm -f /tmp/mindspeed-*.whl /tmp/mindspeed_mm-*.whl /tmp/mindiesd-*.whl
RUN chmod 640 /opt/mamba/envs/ascend-mind/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so


### 增量复制对应mamba pkgs的内容到新的layer
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/after_pkgs && \
    add_files=$(comm -13 /tmp/before_pkgs /tmp/after_pkgs |awk '{print $4}') && \
    echo "当前新增的pkgs文件为: ${add_files}" && mkdir -p /pkgs/ && \
    for file in ${add_files}; do \
        if [ "$file" != "cache" ] && [ "$file" != "." ]; then \
            echo "当前遍历的增量文件：$file"; \
            cp -r "/opt/mamba/pkgs/$file" /pkgs/; \
        fi; \
    done

### runtime的镜像把上述内容均拷贝到新的layer
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    MAMBA_MIND=ascend-mind \
    PYTHON_VERSION=place_holder

##拷贝mamba的ascend-mind环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND}
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && /opt/mamba/envs/${MAMBA_MIND}/bin/pip freeze > /opt/requirements/${MAMBA_MIND}.txt

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
