# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
# syntax=docker/dockerfile:1.4

# 设置错误处理和日志记录

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV WORKSPACE=/workspace

ARG CANN_VERSION=place_holder
ARG TORCH_VERSION=place_holder
ARG TORCH_NPU_VERSION=place_holder
ARG TORCHVISION_VERSION=place_holder
ARG DIFFUSERS_VERSION=place_holder
ARG MINDSTUDIO_JUPYTER_VERSION=place_holder
ARG ONNXRUNTIME_CANN_VERSION=place_holder
ARG TORCHCODEC_VERSION=place_holder
ARG YUNCHANG_VERSION=latest
ARG AUDIOTOOLS_VERSION=latest
ARG TRITON_ASCEND_VERSION=3.2.1
ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG PACKAGE_SUFFIX=_linux-${TARGETARCH}.run \
    CANN_PREFIX="Ascend-cann-"

# 设置环境变量
ENV CANN_VERSION=${CANN_VERSION}
ENV TORCH_VERSION=${TORCH_VERSION}
    
COPY tmp/cann_common/${CANN_VERSION}/${TARGETARCH}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/cann/

## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs

# 创建mamba环境并设置shell。不要从 base 克隆；base prefix 是 /opt/mamba，
# 其 pkgs 目录位于 prefix 内部，clone 时可能把软链接目标映射到 env-local pkgs。
RUN mamba create -n $MAMBA_ENV python=${PYTHON_VERSION} -y && \
    materialize_conda_env_hooks.sh "$MAMBA_ENV" && \
    mamba clean -a -y

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-o", "pipefail", "-c"]

ENV PATH=/opt/mamba/envs/ascend-torch/bin:$PATH

RUN set -eux; \
    cd /tmp/cann; \
    install_run() { \
      local run_path="$1"; \
      shift; \
      test -f "$run_path"; \
      bash "$run_path" --install --force --nox11 --quiet --install-for-all "$@"; \
    }; \
    install_run "Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"; \
    export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh; \
    install_run "Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"; \
    rm -rf /tmp/cann

# Keep the installed CANN tree structurally intact in the final image while copying
# large payload directories as separate layers. Toolkit/ops uninstall scripts derive
# paths from cann-${CANN_VERSION}, ascend-toolkit/latest, and the package scripts.
RUN set -eux; \
    cann_root="/usr/local/Ascend/cann-${CANN_VERSION}"; \
    split_root="/tmp/cann-layer-split"; \
    mkdir -p "${split_root}/opp" "${split_root}/tools"; \
    find "${cann_root}/opp" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do \
      mv "${path}" "${split_root}/opp/"; \
    done; \
    find "${cann_root}/tools" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do \
      mv "${path}" "${split_root}/tools/"; \
    done; \
    rmdir "${cann_root}/opp" "${cann_root}/tools"

# 安装Python依赖
ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/4-ascend-torch/* ${REQUIREMENTS_DIR}/
COPY tmp/torch/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/pip/
COPY tmp/torchvision/${TORCHVISION_VERSION}/${TARGETARCH}/*.whl /tmp/pip/
COPY tmp/torchaudio/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/pip/
COPY tmp/diffusers/${DIFFUSERS_VERSION}/*.whl /tmp/pip/

RUN echo "[python-deps] installing npu-core.txt" && \
    uv pip install -r ${REQUIREMENTS_DIR}/npu-core.txt \
      --find-links /tmp/pip \
      --prerelease=allow \
      --no-cache-dir && \
    uv cache clean

RUN echo "[python-deps] installing npu-media.txt" && \
    uv pip install -r ${REQUIREMENTS_DIR}/npu-media.txt \
      --exclude ${REQUIREMENTS_DIR}/exclude.txt \
      --prerelease=allow \
      --no-cache-dir && \
    uv cache clean

RUN echo "[python-deps] installing npu-modeling.txt" && \
    uv pip install -r ${REQUIREMENTS_DIR}/npu-modeling.txt \
      --exclude ${REQUIREMENTS_DIR}/exclude.txt \
      --prerelease=allow \
      --no-cache-dir && \
    uv cache clean

RUN echo "[python-deps] installing npu-data-tools.txt" && \
    uv pip install -r ${REQUIREMENTS_DIR}/npu-data-tools.txt \
      --exclude ${REQUIREMENTS_DIR}/exclude.txt \
      --prerelease=allow \
      --no-cache-dir && \
    uv cache clean

RUN echo "[python-deps] installing npu-dev-tools.txt" && \
    uv pip install -r ${REQUIREMENTS_DIR}/npu-dev-tools.txt \
      --exclude ${REQUIREMENTS_DIR}/exclude.txt \
      --prerelease=allow \
      --no-cache-dir && \
    uv cache clean

RUN echo "[python-deps] cleaning uv cache after base NPU dependencies" && \
    uv cache clean

# onnxruntime-cann is built by the host prepare step and cached under tmp for reuse.
# 安装脚本已按 TARGETARCH 预处理成固定文件名，Dockerfile 不再维护架构分支。
COPY tmp/onnxruntime_cann/${ONNXRUNTIME_CANN_VERSION}/${TARGETARCH}/onnxruntime_cann-*.whl /tmp/
COPY tmp/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/torch_npu-*.whl /tmp/
COPY tmp/mindstudio_jupyter/${MINDSTUDIO_JUPYTER_VERSION}/${TARGETARCH}/mindstudio_insight_jupyterlab-*.whl /tmp/
COPY tmp/torchvision_npu/${TORCHVISION_VERSION}/${TARGETARCH}/torchvision_npu*.whl /tmp/
COPY tmp/torchcodec/${TORCHCODEC_VERSION}/${TARGETARCH}/torchcodec-*.whl /tmp/
COPY tmp/yunchang/${YUNCHANG_VERSION}/yunchang-*.whl /tmp/
COPY tmp/audiotools/${AUDIOTOOLS_VERSION}/descript_audiotools-*.whl /tmp/
COPY tmp/triton_ascend/${TRITON_ASCEND_VERSION}/${TARGETARCH}/triton_ascend-*.whl /tmp/

# torch-npu is intentionally excluded from dependency resolution because it is
# supplied by the prepared local wheel. Install that root wheel without deps so
# uv does not reject the explicit file URL as an excluded dependency.
RUN uv pip install /tmp/torch_npu-*.whl --no-deps --no-cache-dir && \ 
    uv pip install /tmp/onnxruntime_cann-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv pip install /tmp/mindstudio_insight_jupyterlab-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv pip install /tmp/torchvision_npu-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv pip install /tmp/torchcodec-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv pip install /tmp/yunchang-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv pip install /tmp/descript_audiotools-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv pip install /tmp/triton_ascend-*.whl --exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir && \
    uv cache clean && \
    rm -rf /tmp/*.whl

# 本层不再 clone 源码到 /workspace，但 runtime stage 仍会复制该目录；确保目录存在以避免 COPY --from=builder 失败。
RUN mkdir -p ${WORKSPACE}

### 增量复制对应mamba pkgs的内容到新的layer
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/after_pkgs && \
    add_files=$(comm -13 /tmp/before_pkgs /tmp/after_pkgs | awk '{print $4}') && \
    echo "当前新增的pkgs文件为: ${add_files}" && \
    mkdir -p /pkgs && \
    for file in ${add_files}; do \
        if [ "$file" != "cache" ] && [ "$file" != "." ]; then \
            echo "当前遍历的增量文件：$file"; \
            cp -r "/opt/mamba/pkgs/$file" /pkgs/; \
        fi; \
    done && \
    # 清理临时文件
    rm -rf /tmp/before_pkgs /tmp/after_pkgs /tmp/mamba_cache

### runtime的镜像把上述内容均拷贝到新的layer
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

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
    echo 'export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH' >> ~/.bashrc && \
    echo 'export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH' >> /etc/profile.d/myenv.sh

# 复制CANN相关文件
RUN mkdir -p /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/nnal /etc/Ascend

COPY --from=builder /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/ascend-toolkit
COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=builder /tmp/cann-layer-split/tools /usr/local/Ascend/cann-${CANN_VERSION}/tools
COPY --from=builder /tmp/cann-layer-split/opp /usr/local/Ascend/cann-${CANN_VERSION}/opp
COPY --from=builder /usr/local/Ascend/nnal /usr/local/Ascend/nnal
COPY --from=builder /etc/Ascend /etc/Ascend

RUN ln -s /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann

## 间接依赖安装搬动
COPY --from=builder $WORKSPACE $WORKSPACE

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

### mamba环境相关
COPY --from=builder /root/.conda/environments.txt /root/.conda/environments.txt
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV}

# 设置 REQUIREMENTS_DIR 环境变量并复制 requirements 配置
ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/4-ascend-torch/* ${REQUIREMENTS_DIR}/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
