# Layer 5: CANN-Torch
# 共享 NPU torch 层：CANN toolkit/NNAL
# 所有 Python 包安装到 mamba base 环境，不创建独立 conda 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH BUILD_VERSION CANN_VERSION

# 快照当前 /opt/mamba，用于后续提取增量
RUN cp -al /opt/mamba /opt/mamba-snapshot

# --- 通过 BuildKit bind mount 读取 staging（零冗余 COPY 层），并挂载 uv 缓存 ---
RUN --mount=type=bind,source=stage/${BUILD_VERSION}/5-ascend-cann-torch/${TARGETARCH},target=/tmp/stage,ro \
    export TARGETARCH=${TARGETARCH} && \
    export CANN_VERSION=${CANN_VERSION} && \
    /tmp/stage/install/install_cann.sh

RUN --mount=type=bind,source=stage/${BUILD_VERSION}/5-ascend-cann-torch/${TARGETARCH},target=/tmp/stage,ro \
    --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv \
    export CANN_VERSION=${CANN_VERSION} && \
    /tmp/stage/install/install_npu_torch.sh

# 提取增量文件（相比 base image 的 /opt/mamba）
RUN rsync -a --compare-dest=/opt/mamba-snapshot/ /opt/mamba/ /opt/mamba-delta/ && \
    rm -rf /opt/mamba-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    CANN_VERSION

# 复制 mamba base 环境（包含 Python 3.13 + torch_npu 等）
COPY --from=installer /opt/mamba-delta /opt/mamba
# 复制 CANN 安装
COPY --from=installer /usr/local/Ascend /usr/local/Ascend
COPY --from=installer /etc/Ascend /etc/Ascend

# 设置环境变量
ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:\$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:\$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/tools/aml/lib64:${ASCEND_TOOLKIT_HOME}/tools/aml/lib64/plugin:\$LD_LIBRARY_PATH \
    PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:\$PYTHONPATH \
    PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:${ASCEND_TOOLKIT_HOME}/tools/ccec_compiler/bin:$PATH \
    ASCEND_AICPU_PATH=${ASCEND_TOOLKIT_HOME} \
    ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME}/opp \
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

# 复制运行时配置脚本到临时目录 # 执行运行时配置脚本并清理临时文件
COPY config/layers/5-ascend-cann-torch/install/runtime_config.sh /tmp/runtime_config.sh
RUN export CANN_VERSION=${CANN_VERSION} && bash /tmp/runtime_config.sh && rm -rf /tmp/runtime_config.sh

COPY config/layers/5-ascend-cann-torch/test/ /opt/smoke-tests/5-ascend-cann-torch/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
