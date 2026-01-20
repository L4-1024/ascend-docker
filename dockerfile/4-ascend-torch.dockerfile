# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
# syntax=docker/dockerfile:1.4

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG CANN_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG PACKAGE_SUFFIX=_linux-${TARGETARCH}.run \
    CANN_PREFIX="Ascend-cann-"

COPY tmp/cann${CANN_VERSION}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/

## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN  mamba create -n $MAMBA_ENV python=3.11 -y
SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]

### ascend-toolkit安装依赖python环境
RUN pkg_name="${CANN_PREFIX}toolkit_${CANN_VERSION}${PACKAGE_SUFFIX}"; \
    pkg_file="/tmp/${pkg_name}"; \
    chmod +x "$pkg_file"; \
    echo -e "\n当前安装的CANN包名为: $pkg_file"; \
    "$pkg_file" --install  --chip=Ascend910B --install-for-all --quiet; \
    rm -f "$pkg_file";

RUN pkg_name="${CANN_PREFIX}kernels-910b_${CANN_VERSION}${PACKAGE_SUFFIX}"; \
    pkg_file="/tmp/${pkg_name}"; \
    chmod +x "$pkg_file"; \
    echo -e "\n当前安装的CANN包名为: $pkg_file"; \
    "$pkg_file" --install --install-for-all --quiet; \
    rm -f "$pkg_file";

RUN pkg_name="${CANN_PREFIX}nnal_${CANN_VERSION}${PACKAGE_SUFFIX}"; \
    pkg_file="/tmp/${pkg_name}"; \
    chmod +x "$pkg_file"; \
    echo -e "\n当前安装的CANN包名为: $pkg_file"; \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh; \
    "$pkg_file" --install --install-for-all --quiet; \
    rm -f "$pkg_file";

###打个补丁针对atb的set_env.sh
RUN git clone https://gitcode.com/cann/ascend-transformer-boost.git && \
    cp ascend-transformer-boost/scripts/set_env.sh /usr/local/Ascend/nnal/atb/

## 当前ascend-toolkit这一层安装包太大了，拆分多层copy，避免占用太多空间,尽量控制每层大小在 3G 以下
## 当前opp整体5.1G,把其拆分两份，分别copy到新的layer
RUN mv /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/ascend910b /tmp/ && \
    mv /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp /tmp/

ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}
COPY requirements/* ${REQUIREMENTS_DIR}

### 安装pytorch相关依赖,torch+cpu的包提前在容器内安装
### 中国晚上时间https://download.pytorch.org/whl/cpu 怎么代理下载都很慢，估计西边的人睡醒了
RUN uv pip install -r ${REQUIREMENTS_DIR}/torch.txt --index-url https://download.pytorch.org/whl/cpu 
### 给当前ascend-torch环境安装通用软件，后续的其他环境均基于此clone出来
RUN uv pip install -r ${REQUIREMENTS_DIR}/common.txt
RUN if [ "$TARGETARCH" = "amd64" ]; then uv pip install -r ${REQUIREMENTS_DIR}/amd64.txt; fi

COPY tmp/mindstudio_jupyter/. /tmp/
RUN cd /tmp/ && if [ "$TARGETARCH" = "amd64" ]; then uv pip install mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_x86_64.whl; fi && \
    if [ "$TARGETARCH" = "arm64" ]; then uv pip install mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_aarch64.whl; fi

### 安装最新的yunchang包
RUN mkdir -p /usr/local/Ascend/thirdparty/$MAMBA_ENV && cd /usr/local/Ascend/thirdparty/$MAMBA_ENV && \
    git clone https://gitcode.com/leland17/yunchang.git && \
    cd yunchang && \
    uv pip install -e .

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

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder \
    MAMBA_ENV=place_holder \
    CANN_VERSION=place_holder

RUN echo $DEST_DESCRIPTION | sed 's/@/\n/g' > /opt/install.info
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

###拷贝cann相关文件到runtime镜像
RUN mkdir -p /usr/local/Ascend && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/ascend-toolkit/set_env.sh' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/nnal/atb/set_env.sh' >> ~/.bashrc && \
    echo 'export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH' >> ~/.bashrc

### 拷贝cann相关文件到runtime镜像
COPY --from=builder /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/ascend-toolkit
COPY --from=builder /tmp/opp /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp
COPY --from=builder /tmp/ascend910b /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/ascend910b
COPY --from=builder /usr/local/Ascend/nnal /usr/local/Ascend/nnal
COPY --from=builder /usr/local/Ascend/thirdparty /usr/local/Ascend/thirdparty

# Note: Toolkit Environment variables, obtained from /usr/local/Ascend/ascend-toolkit/set_env.sh
ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/tools/aml/lib64:${ASCEND_TOOLKIT_HOME}/tools/aml/lib64/plugin:$LD_LIBRARY_PATH \
    PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:$PYTHONPATH \
    PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:${ASCEND_TOOLKIT_HOME}/tools/ccec_compiler/bin:$PATH \
    ASCEND_AICPU_PATH=${ASCEND_TOOLKIT_HOME} \
    ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME}/opp \
    TOOLCHAIN_HOME=${ASCEND_TOOLKIT_HOME}/toolkit \
    ASCEND_HOME_PATH=${ASCEND_TOOLKIT_HOME}

# Note: NNAL Environment variables, obtained from /usr/local/Ascend/nnal/set_env.sh
ENV ATB_HOME_PATH=/usr/local/Ascend/nnal/atb/latest/atb/cxx_abi_1
ENV LD_LIBRARY_PATH=${ATB_HOME_PATH}/lib:${ATB_HOME_PATH}/examples:${ATB_HOME_PATH}/tests/atbopstest:${LD_LIBRARY_PATH} \
    PATH=${ATB_HOME_PATH}/bin:$PATH \
    ATB_STREAM_SYNC_EVERY_KERNEL_ENABLE=0 \
    ATB_STREAM_SYNC_EVERY_RUNNER_ENABLE=0 \
    ATB_STREAM_SYNC_EVERY_OPERATION_ENABLE=0 \
    ATB_OPSRUNNER_SETUP_CACHE_ENABLE=1 \
    ATB_OPSRUNNER_KERNEL_CACHE_TYPE=3 \
    ATB_OPSRUNNER_KERNEL_CACHE_LOCAL_COUNT=1 \
    ATB_OPSRUNNER_KERNEL_CACHE_GLOABL_COUNT=5 \
    ATB_OPSRUNNER_KERNEL_CACHE_TILING_SIZE=10240 \
    ATB_WORKSPACE_MEM_ALLOC_ALG_TYPE=1 \
    ATB_WORKSPACE_MEM_ALLOC_GLOBAL=0 \
    ATB_COMPARE_TILING_EVERY_KERNEL=0 \
    ATB_HOST_TILING_BUFFER_BLOCK_NUM=128 \
    ATB_DEVICE_TILING_BUFFER_BLOCK_NUM=32 \
    ATB_SHARE_MEMORY_NAME_SUFFIX="" \
    ATB_LAUNCH_KERNEL_WITH_TILING=1 \
    ATB_MATMUL_SHUFFLE_K_ENABLE=1 \
    ATB_RUNNER_POOL_SIZE=64 \
    ASDOPS_HOME_PATH=${ATB_HOME_PATH} \
    ASDOPS_MATMUL_PP_FLAG=1 \
    ASDOPS_LOG_LEVEL=ERROR \
    ASDOPS_LOG_TO_STDOUT=0 \
    ASDOPS_LOG_TO_FILE=1 \
    ASDOPS_LOG_TO_FILE_FLUSH=0 \
    ASDOPS_LOG_TO_BOOST_TYPE=atb \
    ASDOPS_LOG_PATH=/root \
    ASDOPS_TILING_PARSE_CACHE_DISABLE=0 \
    LCCL_DETERMINISTIC=0

##先复制这些文件避免envs的文件软链接找不到？
COPY --from=builder /root/.conda/environments.txt /root/.conda/environments.txt
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV}   

ENV REQUIREMENTS_DIR=/tmp/requirements
COPY requirements/ ${REQUIREMENTS_DIR}/

## 安装默认msprof-analyze，配合juypter实现性能分析
RUN cd /usr/local/Ascend/ && git clone https://gitcode.com/Ascend/msprof-analyze.git

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && /opt/mamba/envs/${MAMBA_ENV}/bin/pip freeze > /opt/requirements/${MAMBA_ENV}.txt
