# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG CANN_VERSION_LOWER=place_holder
ARG CANN_VERSION=place_holder

ARG MAMBA_ENV=place_holder

ARG PACKAGE_SUFFIX=_linux-x86_64.run \
    CANN_PREFIX="Ascend-cann-"

COPY software/cann${CANN_VERSION_LOWER}/${CANN_PREFIX}* /tmp/

RUN  mamba create -n $MAMBA_ENV python=3.11 -y
SHELL ["mamba","run","-n","ascend3.11","/bin/bash", "-c"]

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
    mv /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp /tmp/ && \
    mv /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/x86_64-linux /tmp/

### 安装pytorch相关依赖
COPY software/torch/* /tmp/
### +cpu的包提前下载后拷贝到容器内安装
RUN uv pip install /tmp/*.whl --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

ENV REQUIREMENTS_DIR=/opt/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}
COPY software/requirements/* ${REQUIREMENTS_DIR}
### 给当前ascend3.11环境安装通用软件，后续的其他环境均基于此clone出来
RUN uv pip install -r ${REQUIREMENTS_DIR}/common.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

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
    echo 'export PATH=/opt/mamba/envs/ascend3.11/bin:$PATH' >> ~/.bashrc

### 拷贝cann相关文件到runtime镜像
COPY --from=builder /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/ascend-toolkit
COPY --from=builder /tmp/opp /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp
COPY --from=builder /tmp/ascend910b /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/ascend910b
COPY --from=builder /tmp/x86_64-linux /usr/local/Ascend/ascend-toolkit/${CANN_VERSION}/x86_64-linux   
COPY --from=builder /usr/local/Ascend/nnal /usr/local/Ascend/nnal

# Note: Toolkit Environment variables, obtained from /usr/local/Ascend/ascend-toolkit/set_env.sh
ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/tools/aml/lib64:${ASCEND_TOOLKIT_HOME}/tools/aml/lib64/plugin:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/x86_64-linux/devlib/:${ASCEND_TOOLKIT_HOME}/x86_64-linux/lib64/:$LD_LIBRARY_PATH \
    PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:$PYTHONPATH \
    PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:${ASCEND_TOOLKIT_HOME}/tools/ccec_compiler/bin:$PATH \
    ASCEND_AICPU_PATH=${ASCEND_TOOLKIT_HOME} \
    ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME}/opp \
    TOOLCHAIN_HOME=${ASCEND_TOOLKIT_HOME}/toolkit \
    ASCEND_HOME_PATH=${ASCEND_TOOLKIT_HOME}

# Note: NNAL Environment variables, obtained from /usr/local/Ascend/nnal/set_env.sh
ENV ATB_HOME_PATH=/usr/local/Ascend/nnal/atb/latest/atb/cxx_abi_0
ENV LD_LIBRARY_PATH=${ATB_HOME_PATH}/lib:${ATB_HOME_PATH}/examples:${ATB_HOME_PATH}/tests/atbopstest:${LD_LIBRARY_PATH} \
    PATH=${ATB_HOME_PATH}/bin:$PATH \
    ATB_STREAM_SYNC_EVERY_KERNEL_ENABLE=0 \
    ATB_STREAM_SYNC_EVERY_RUNNER_ENABLE=0 \
    ATB_STREAM_SYNC_EVERY_OPERATION_ENABLE=0 \
    ATB_OPSRUNNER_SETUP_CACHE_ENABLE=1 \
    ATB_OPSRUNNER_KERNEL_CACHE_LOCAL_COUNT=1 \
    ATB_OPSRUNNER_KERNEL_CACHE_GLOABL_COUNT=5 \
    ATB_WORKSPACE_MEM_ALLOC_ALG_TYPE=1 \
    ATB_WORKSPACE_MEM_ALLOC_GLOBAL=0 \
    ATB_COMPARE_TILING_EVERY_KERNEL=0 \
    ATB_HOST_TILING_BUFFER_BLOCK_NUM=128 \
    ATB_DEVICE_TILING_BUFFER_BLOCK_NUM=32 \
    ATB_SHARE_MEMORY_NAME_SUFFIX="" \
    ATB_MATMUL_SHUFFLE_K_ENABLE=1 \
    ASDOPS_LOG_LEVEL=ERROR \
    ASDOPS_LOG_TO_STDOUT=0 \
    ASDOPS_LOG_TO_FILE=1 \
    ASDOPS_LOG_TO_FILE_FLUSH=0 \
    ASDOPS_LOG_TO_BOOST_TYPE=atb \
    ASDOPS_LOG_PATH=/root \
    LCCL_DETERMINISTIC=0 \
    LCCL_PARALLEL=0

##先复制这些文件避免envs的文件软链接找不到？
COPY --from=builder /root/.conda/environments.txt /root/.conda/environments.txt
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV}   

ENV REQUIREMENTS_DIR=/opt/requirements
COPY --from=builder ${REQUIREMENTS_DIR}  ${REQUIREMENTS_DIR}