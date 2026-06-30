# Layer 5: CANN-Torch
# 共享 NPU torch 层：CANN toolkit/NNAL + torch_npu + torchvision_npu
# 参考 https://github.com/Ascend-SACT/ascend-docker
# syntax=docker/dockerfile:1.4

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV WORKSPACE=/workspace

ARG CANN_VERSION=place_holder
ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=place_holder

ENV CANN_VERSION=${CANN_VERSION}

# 创建 mamba 环境
RUN mamba create -n $MAMBA_ENV python=${PYTHON_VERSION} -y && \
    materialize_conda_env_hooks.sh "$MAMBA_ENV" && \
    mamba clean -a -y && \
    find /opt/mamba/envs/"${MAMBA_ENV}" -type l -exec sh -c 'for f do t=$(readlink -f "$f"); [ -f "$t" ] && cp --remove-destination "$t" "$f"; done' _ {} +

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-o", "pipefail", "-c"]

# --- 从 staging 安装 CANN + torch_npu ---
COPY tmp_versions/${BUILD_VERSION}/5-cann-torch/${TARGETARCH}/ /tmp/staging/
COPY config/scripts/install/install_layer5_cann_torch.sh /tmp/install_layer.sh

RUN chmod +x /tmp/install_layer.sh && \
    TARGETARCH=${TARGETARCH} CANN_VERSION=${CANN_VERSION} /tmp/install_layer.sh && \
    rm -f /tmp/install_layer.sh

RUN mkdir -p ${WORKSPACE}

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ENV WORKSPACE=/workspace

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    MAMBA_ENV=place_holder \
    CANN_VERSION=place_holder \
    PYTHON_VERSION=place_holder

# 设置环境变量和配置
RUN mkdir -p /usr/local/Ascend /etc/Ascend && \
    echo "Install_Path=/usr/local/Ascend" > /etc/Ascend/ascend_cann_install.info && \
    INFO=Toolkit_InstallPath=/usr/local/Ascend/cann-${CANN_VERSION} && \
    echo ${INFO} >> /etc/Ascend/ascend_cann_install.info && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/ascend-toolkit/set_env.sh' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/nnal/atb/set_env.sh' >> ~/.bashrc && \
    echo 'export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH' >> ~/.bashrc

# 复制 CANN 相关文件
RUN mkdir -p /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/nnal /etc/Ascend

COPY --from=builder /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/ascend-toolkit
COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=builder /tmp/cann-layer-split/tools /usr/local/Ascend/cann-${CANN_VERSION}/tools
COPY --from=builder /tmp/cann-layer-split/opp /usr/local/Ascend/cann-${CANN_VERSION}/opp
COPY --from=builder /usr/local/Ascend/nnal /usr/local/Ascend/nnal
COPY --from=builder /etc/Ascend /etc/Ascend

RUN ln -s /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann

COPY --from=builder $WORKSPACE $WORKSPACE

ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/tools/aml/lib64:${ASCEND_TOOLKIT_HOME}/tools/aml/lib64/plugin:$LD_LIBRARY_PATH \
    PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:$PYTHONPATH \
    PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:${ASCEND_TOOLKIT_HOME}/tools/ccec_compiler/bin:$PATH \
    ASCEND_AICPU_PATH=${ASCEND_TOOLKIT_HOME} \
    ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME} \
    TOOLCHAIN_HOME=${ASCEND_TOOLKIT_HOME}/toolkit \
    ASCEND_HOME_PATH=${ASCEND_TOOLKIT_HOME}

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
    ATB_WORKSPACE_MEM_ALLOC_GLOBAL=1 \
    ATB_COMPARE_TILING_EVERY_KERNEL=0 \
    ATB_HOST_TILING_BUFFER_BLOCK_NUM=128 \
    ATB_DEVICE_TILING_BUFFER_BLOCK_NUM=32 \
    ATB_SHARE_MEMORY_NAME_SUFFIX="" \
    ATB_MATMUL_SHUFFLE_K_ENABLE=1 \
    LCCL_DETERMINISTIC=0 \
    LCCL_PARALLEL=0

### mamba 环境相关
COPY --from=builder /root/.conda/environments.txt /root/.conda/environments.txt
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV}

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
