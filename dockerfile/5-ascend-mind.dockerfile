ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG MAMBA_ENV=place_holder
ARG MAMBA_MIND=ascend-mind

## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
## mamba不支持clone环境，只能通过conda创建新环境
RUN conda create -n $MAMBA_MIND --clone $MAMBA_ENV
SHELL ["mamba","run","-n","ascend-mind","/bin/bash", "-c"]

RUN uv pip install -r ${REQUIREMENTS_DIR}/ascend-mind.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple;

## 下载代码，MindSpeed和MindSpeed-MM下载全量代码，方便后续切换不同版本
RUN cd /usr/local/Ascend && \
    git clone -b v2.3.0 https://gitcode.com/Ascend/MindSpeed-MM.git && \
        cd ./MindSpeed-MM && \
    git clone --depth 1 --branch core_v0.12.1 https://gitcode.com/GitHub_Trending/me/Megatron-LM.git && \
        cp -r ./Megatron-LM/megatron ./ && rm -rf Megatron-LM && \
    git clone -b v2.3.0_core_r0.12.1 https://gitcode.com/Ascend/MindSpeed.git

####--------- 安装MindSpeed-MM开始 ----------####
# 克隆并安装训练MindSpeed-MM Master版本及其配套
RUN cd /usr/local/Ascend/MindSpeed-MM/MindSpeed && uv pip install --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir -e . 

RUN cd /usr/local/Ascend/MindSpeed-MM && uv pip install --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir -e .[evaluate]
####--------- 安装MindSpeed-MM完成 ----------####

####--------- 安装MindIE开始 ----------####
# 克隆并安装推理MindIE Master版本及其配套
ARG MINDIE_VERSION=place_holder

COPY tmp/mindie${MINDIE_VERSION}/. /tmp/
RUN cd /tmp && \
    chmod +x Ascend-mindie_${MINDIE_VERSION}_linux-${TARGETARCH}_abi1.run && \
    ./Ascend-mindie_${MINDIE_VERSION}_linux-${TARGETARCH}_abi1.run --install --quiet
RUN cd /tmp && \
    if [ "${TARGETARCH}" == "amd64" ]; then \
        pip3 install Ascend-mindie-turbo_${MINDIE_VERSION}_py311_linux_x86_64/mindie_turbo-*-cp311-cp311-linux_x86_64.whl; \
    else \
        pip3 install Ascend-mindie-turbo_${MINDIE_VERSION}_py311_linux_aarch64/mindie_turbo-*-cp311-cp311-linux_aarch64.whl; \
    fi

##为了消除在运行推理时候报告警：/opt/mamba/envs/ascend-mind/lib/python3.11/site-packages/mindiesd/plugin/libPTAExtensionOPS.so is higher than 0o640.
RUN chmod 640 /opt/mamba/envs/ascend-mind/lib/python3.11/site-packages/mindiesd/plugin/libPTAExtensionOPS.so
####--------- 安装MindIE结束 ----------####

### 重置确认pytorch版本为预期的版本
### 安装pytorch相关依赖,torch的包提前在容器内安装
RUN uv pip install -r ${REQUIREMENTS_DIR}/torch.txt  --index-url  https://download.pytorch.org/whl/cpu
### 给当前ascend-torch环境安装通用软件，后续的其他环境均基于此clone出来
RUN uv pip install -r ${REQUIREMENTS_DIR}/common.txt

### 增量复制对应mamba pkgs的内容到新的layer
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/after_pkgs && \
    add_files=$(comm -13 /tmp/before_pkgs /tmp/after_pkgs |awk '{print $4}') && \
    echo "当前新增的pkgs文件为: ${add_files}" && \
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
    MAMBA_MIND=ascend-mind

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

## 拷贝软件安装包
COPY --from=builder /usr/local/Ascend/MindSpeed-MM /usr/local/Ascend/MindSpeed-MM
COPY --from=builder /usr/local/Ascend/mindie /usr/local/Ascend/mindie

##拷贝mamba的ascend-mind环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND}
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

## Wan2.2的推理脚本，需要修改适配才能在Ascend A2上运行
RUN mkdir -p /usr/local/Ascend/thirdparty && cd /usr/local/Ascend/thirdparty && \
    git clone https://modelers.cn/MindIE/Wan2.2.git && \
    sed -i 's/fused=True/fused=False/g' /usr/local/Ascend/thirdparty/Wan2.2/wan/distributed/sequence_parallel.py && \
    sed -i 's/fused=True/fused=False/g' /usr/local/Ascend/thirdparty/Wan2.2/wan/modules/model.py

RUN cd /usr/local/Ascend/thirdparty && \
    git clone https://gitcode.com/leland17/MOVA.git -b feat/npu

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && /opt/mamba/envs/${MAMBA_MIND}/bin/pip freeze > /opt/requirements/${MAMBA_MIND}.txt