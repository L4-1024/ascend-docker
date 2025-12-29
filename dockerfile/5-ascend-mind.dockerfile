ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} as builder

ARG MAMBA_ENV=place_holder
ARG MAMBA_MIND=ascend-mind
## mamba不支持clone环境，只能通过conda创建新环境
RUN conda create -n $MAMBA_MIND --clone $MAMBA_ENV

SHELL ["mamba","run","-n","ascend-mind","/bin/bash", "-c"]

RUN uv pip install -r ${REQUIREMENTS_DIR}/ascend-mind.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

## 下载代码，MindSpeed和MindSpeed-MM下载全量代码，方便后续切换不同版本
RUN cd /usr/local/Ascend && \
    git clone -b v2.2.0 https://gitcode.com/Ascend/MindSpeed-MM.git && \
        cd ./MindSpeed-MM && \
    git clone --depth 1 --branch core_v0.12.1 https://gitcode.com/GitHub_Trending/me/Megatron-LM.git && \
        cp -r ./Megatron-LM/megatron ./ && rm -rf Megatron-LM && \
    git clone -b v2.2.0_core_r0.12.1 https://gitcode.com/Ascend/MindSpeed.git && \
    git clone --depth 1 --branch master https://gitcode.com/Ascend/apex.git
####--------- 安装MindSpeed-MM开始 ----------####
# 克隆并安装训练MindSpeed-MM Master版本及其配套
RUN cd /usr/local/Ascend/MindSpeed-MM/MindSpeed && \
    uv pip install -r requirements.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
RUN cd /usr/local/Ascend/MindSpeed-MM/MindSpeed && uv pip install --no-cache-dir -e . --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

COPY software/apex/. /tmp/
# RUN cd /usr/local/Ascend/MindSpeed-MM/apex && \
#     sed -i 's#github.com/NVIDIA#gitcode.com/gh_mirrors/ap#g' scripts/build.sh && \
#     PYTHON_VERSION=$(python -V 2>&1 | awk '{print $2}' | cut -d '.' -f 1,2) && \
    # bash scripts/build.sh --python=$PYTHON_VERSION && \           ####### 当前在容器内构建apex有问题，不能在CPU的构建机器上先装torch_npu再构建该包，当前先规避直接安装whl包
    # pip3 install --upgrade apex/dist/apex-0.1+ascend-*.whl
RUN uv pip install /tmp/apex-0.1+ascend-*.whl
RUN cd /usr/local/Ascend/MindSpeed-MM && uv pip install --no-cache-dir -e .[evaluate] --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
####--------- 安装MindSpeed-MM完成 ----------####

####--------- 安装MindIE开始 ----------####
# 克隆并安装推理MindIE Master版本及其配套
COPY software/mindie2.2.t30/. /tmp/
RUN cd /tmp && \
    chmod +x Ascend-mindie_*_abi*.run && \
    ./Ascend-mindie_*_abi1.run --install --quiet && \
    pip3 install Ascend-mindie-turbo_2.2.T30_py311_linux_x86_64/mindie_turbo-*-cp311-cp311-linux_x86_64.whl

##为了消除在运行推理时候报告警：/opt/mamba/envs/ascend-mind/lib/python3.11/site-packages/mindiesd/plugin/libPTAExtensionOPS.so is higher than 0o640.
RUN chmod 640 /opt/mamba/envs/ascend-mind/lib/python3.11/site-packages/mindiesd/plugin/libPTAExtensionOPS.so
####--------- 安装MindIE结束 ----------####

### 重置确认pytorch版本为预期的版本
COPY software/torch/* /tmp/
### +cpu的包提前下载后拷贝到容器内安装
RUN uv pip install /tmp/*.whl --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
### 给当前ascend3.11环境安装通用软件，后续的其他环境均基于此clone出来
RUN uv pip install -r ${REQUIREMENTS_DIR}/common.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
RUN uv pip uninstall -r ${REQUIREMENTS_DIR}/uninstall.txt

### 增量复制对应mamba pkgs的内容到新的layer
RUN mkdir -p /pkgs && \
    pkgs_time=$(ls -l /opt/mamba | grep pkgs | awk '{print $6, $7, $8}') && \
    for file in $(ls -l /opt/mamba/pkgs | grep "$pkgs_time" | awk '{print $9}'); do \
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

RUN echo $DEST_DESCRIPTION | sed 's/@/\n/g' > /opt/install.info
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

## 拷贝软件安装包
COPY --from=builder /usr/local/Ascend/MindSpeed-MM /usr/local/Ascend/MindSpeed-MM
COPY --from=builder /usr/local/Ascend/mindie /usr/local/Ascend/mindie

##拷贝mamba的ascend-mind环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_MIND}
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

## Wan2.2的推理脚本，需要修改适配才能在910b上运行
RUN mkdir -p /usr/local/Ascend/thirdparty && cd /usr/local/Ascend/thirdparty && \
    git clone https://modelers.cn/MindIE/Wan2.2.git && \
    sed -i 's/fused=True/fused=False/g' /usr/local/Ascend/thirdparty/Wan2.2/wan/distributed/sequence_parallel.py && \
    sed -i 's/fused=True/fused=False/g' /usr/local/Ascend/thirdparty/Wan2.2/wan/modules/model.py