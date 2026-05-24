# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG MAMBA_ENV=place_holder
ARG PYTHON_VERSION=place_holder
ARG DEVICE=place_holder

ARG VLLM_VERSION=place_holder
ARG VLLM_ASCEND_VERSION=place_holder
ARG SGLANG_VERSION=place_holder
ARG TRITON_ASCEND_VERSION=3.2.1
ARG SGL_KERNEL_NPU_VERSION=latest
ARG MINDSTUDIO_SERVICE_PROFILER_VERSION=latest


ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

ARG MAMBA_INFER=ascend-infer
ARG WORKSPACE=/workspace
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN conda create -p /opt/mamba/envs/${MAMBA_INFER} --clone /opt/mamba/envs/${MAMBA_ENV}
SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

# Refresh requirements from current build context; base image may contain stale /tmp/requirements.
COPY requirements/* ${REQUIREMENTS_DIR}/
COPY tmp/triton_ascend/${TRITON_ASCEND_VERSION}/${TARGETARCH}/triton_ascend-*.whl /tmp/
COPY tmp/sgl_kernel_npu/${SGL_KERNEL_NPU_VERSION}/${TARGETARCH}/deep_ep*.whl /tmp/
COPY tmp/sgl_kernel_npu/${SGL_KERNEL_NPU_VERSION}/${TARGETARCH}/sgl_kernel_npu*.whl /tmp/
COPY tmp/sglang/${SGLANG_VERSION}/sglang-*.whl /tmp/
COPY tmp/vllm/${VLLM_VERSION}/vllm-*.whl /tmp/
COPY tmp/vllm_ascend/${VLLM_ASCEND_VERSION}/${TARGETARCH}/${DEVICE}/vllm_ascend-*.whl /tmp/
COPY tmp/mindstudio_service_profiler/${MINDSTUDIO_SERVICE_PROFILER_VERSION}/${TARGETARCH}/*.whl /tmp/mindstudio_service_profiler/

RUN uv pip install /tmp/triton_ascend-*.whl --no-cache-dir && \
    uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_INFER}.txt && \
    rm -f /tmp/triton_ascend-*.whl

RUN sglang_wheel=$(find /tmp -maxdepth 1 -name 'sglang-*.whl' | head -n 1) && \
    vllm_wheel=$(find /tmp -maxdepth 1 -name 'vllm-*.whl' | head -n 1) && \
    uv pip install "${vllm_wheel}[audio]" --no-deps --no-cache-dir --target=/$WORKSPACE/vllm && \
    uv pip install /tmp/vllm_ascend-*.whl --no-deps --no-cache-dir --target=/$WORKSPACE/vllm_ascend && \
    uv pip install "${sglang_wheel}" --no-deps --no-cache-dir --target=/$WORKSPACE/sglang && \
    uv pip install /tmp/mindstudio_service_profiler/*.whl --no-deps --no-cache-dir --target=/$WORKSPACE/mindstudio_service_profiler && \
    uv pip install "${vllm_wheel}[audio]" /tmp/vllm_ascend-*.whl "${sglang_wheel}" /tmp/mindstudio_service_profiler/*.whl \
        --exclude ${REQUIREMENTS_DIR}/exclude.txt \
        --no-cache-dir && \
    rm -f /tmp/sglang-*.whl /tmp/vllm-*.whl /tmp/vllm_ascend-*.whl /tmp/mindstudio_service_profiler/*.whl

# sgl-kernel-npu wheels are built by the host prepare step and cached under tmp for reuse.
RUN uv pip install /tmp/deep_ep*.whl /tmp/sgl_kernel_npu*.whl --no-deps --no-cache-dir --target=/$WORKSPACE/sgl-kernel-npu && \
    uv pip install /tmp/deep_ep*.whl --no-deps --no-cache-dir --exclude ${REQUIREMENTS_DIR}/exclude.txt  && \
    rm -f /tmp/deep_ep*.whl /tmp/sgl_kernel_npu*.whl && \
    cd "$(pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && ln -s deep_ep/deep_ep_cpp*.so

RUN mv /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/torch /torch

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

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    MAMBA_INFER=ascend-infer \
    PYTHON_VERSION=place_holder

## 拷贝ascend-infer三方软件安装包
COPY --from=builder $WORKSPACE/sglang $WORKSPACE/sglang
COPY --from=builder $WORKSPACE/sgl-kernel-npu $WORKSPACE/sgl-kernel-npu
COPY --from=builder $WORKSPACE/vllm $WORKSPACE/vllm
COPY --from=builder $WORKSPACE/vllm-ascend $WORKSPACE/vllm-ascend
COPY --from=builder $WORKSPACE/mindstudio_service_profiler $WORKSPACE/mindstudio_service_profiler



##拷贝mamba的ascend-infer环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER}
COPY --from=builder /torch/ /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/torch/
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && \
    /opt/mamba/envs/${MAMBA_INFER}/bin/pip freeze > /opt/requirements/${MAMBA_INFER}.txt

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
