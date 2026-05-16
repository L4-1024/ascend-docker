ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG MAMBA_MIND=ascend-mind
ARG MINDSPEED_VERSION=place_holder
ARG MINDIE_VERSION=place_holder

RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN conda create -n $MAMBA_MIND --clone $MAMBA_ENV
SHELL ["mamba", "run", "-n", "ascend-mind", "/bin/bash", "-c"]

COPY tmp/mindie_sd/${TARGETARCH}/mindiesd.whl /tmp/mindiesd.whl

RUN uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_MIND}.txt

RUN cd /usr/local/Ascend && \
    git clone -b ${MINDSPEED_VERSION} https://gitcode.com/Ascend/MindSpeed-MM.git && \
    cd ./MindSpeed-MM && \
    sed -i 's/pandas==2.0.3/pandas==2.3.2/g' pyproject.toml && \
    git clone --depth 1 --branch core_v0.12.1 https://gitcode.com/GitHub_Trending/me/Megatron-LM.git && \
    cp -r ./Megatron-LM/megatron ./ && rm -rf Megatron-LM && \
    git clone -b 26.0.0_core_r0.12.1 https://gitcode.com/Ascend/MindSpeed.git

RUN cd /usr/local/Ascend/MindSpeed-MM/MindSpeed && uv pip install --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir -e .

RUN cd /usr/local/Ascend/MindSpeed-MM && uv pip install --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir -e .[evaluate]

RUN export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    uv pip install /tmp/mindiesd.whl --no-cache-dir && \
    rm -f /tmp/mindiesd.whl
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
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder \
    MAMBA_MIND=ascend-mind \
    PYTHON_VERSION=place_holder

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

## 拷贝软件安装包
COPY --from=builder /usr/local/Ascend/MindSpeed-MM /usr/local/Ascend/MindSpeed-MM

##拷贝mamba的ascend-mind环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND}
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && /opt/mamba/envs/${MAMBA_MIND}/bin/pip freeze > /opt/requirements/${MAMBA_MIND}.txt
