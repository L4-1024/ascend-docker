# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG MAMBA_ENV=place_holder
ARG PYTHON_VERSION=place_holder
ARG DEVICE=place_holder

ARG VLLM_VERSION=place_holder
ARG VLLM_ASCEND_VERSION=place_holder
ARG SGLANG_VERSION=place_holder


ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

ARG MAMBA_INFER=ascend-infer
ARG WORKSPACE=/workspace
## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN conda create -n $MAMBA_INFER --clone $MAMBA_ENV
SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

ENV UV_HTTP_TIMEOUT=120

# Refresh requirements from current build context; base image may contain stale /tmp/requirements.
COPY requirements/* ${REQUIREMENTS_DIR}/
COPY tmp/triton_ascend/${TARGETARCH}/triton_ascend.whl /tmp/triton_ascend.whl

RUN uv pip install /tmp/triton_ascend.whl --no-cache-dir && \
    uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_INFER}.txt && \
    rm -f /tmp/triton_ascend.whl

# sglang安装
RUN mkdir -p $WORKSPACE && cd $WORKSPACE && \
    git clone -b ${SGLANG_VERSION} https://gitcode.com/GitHub_Trending/sg/sglang.git sglang && \
    cd sglang/python && rm -rf pyproject.toml && mv pyproject_npu.toml pyproject.toml && \
    uv pip install -e .[all_npu] --exclude ${REQUIREMENTS_DIR}/exclude.txt

# sgl-kernel-npu安装
RUN cd $WORKSPACE && \
    git clone https://gitcode.com/leland17/sgl-kernel-npu.git && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    cd sgl-kernel-npu && \
    sed -i 's#add_compile_options(-hno-unused-parameter -lno-unused-function -Wunused-value -Wcast-align)#add_compile_options( -lno-unused-function -Wunused-value -Wcast-align)#g' CMakeLists.txt && \
    bash build.sh -a deepep2 && \
    bash build.sh -a kernels && \
    uv pip install output/deep_ep*.whl output/sgl_kernel_npu*.whl --no-cache-dir && \
    cd "$(pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && ln -s deep_ep/deep_ep_cpp*.so

# vllm安装
# In x86, triton will be installed by vllm. But in Ascend, triton doesn't work correctly. we need to uninstall it.
RUN cd $WORKSPACE && git clone -b ${VLLM_VERSION} https://gitcode.com/GitHub_Trending/vl/vllm.git &&  cd vllm && \
    MAX_JOBS=32 VLLM_TARGET_DEVICE="empty" uv pip install -e .[audio] --exclude ${REQUIREMENTS_DIR}/exclude.txt

# vllm-ascend安装
RUN if [ "${DEVICE}" = "a2" ]; then \
        export SOC_VERSION=ascend910b1; \
    elif [ "${DEVICE}" = "a3" ]; then \
        export SOC_VERSION=ascend910_9391; \
    elif [ "${DEVICE}" = "a5" ]; then \
        export SOC_VERSION=ascend950; \
    else \
        echo "Unsupported DEVICE=${DEVICE}" >&2; \
        exit 1; \
    fi && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    source /usr/local/Ascend/nnal/atb/set_env.sh && \
    export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:/usr/local/Ascend/ascend-toolkit/latest/`uname -i`-linux/devlib && \
    cd $WORKSPACE && git clone -b ${VLLM_ASCEND_VERSION} https://gitcode.com/gh_mirrors/vl/vllm-ascend.git && cd vllm-ascend && \
    sed -i 's/^torch==2\.9\.0$/# skipped for cp313 base image: torch==2.9.0/' requirements.txt && \
    sed -i 's/^torchvision==0\.24\.0$/# skipped for cp313 base image: torchvision==0.24.0/' requirements.txt && \
    sed -i 's/^torchaudio==2\.9\.0$/# skipped for cp313 base image: torchaudio==2.9.0/' requirements.txt && \
    sed -i 's/^torch-npu==2\.9\.0$/# skipped for cp313 base image: torch-npu==2.9.0/' requirements.txt && \
    sed -i 's/^triton-ascend==3\.2\.0$/# provided by local cp313 wheel: triton-ascend==3.2.1/' requirements.txt && \
    sed -i 's/^memfabric_hybrid$/memfabric-zbal==1.1.0/' requirements.txt && \
    sed -i 's/^memcache_hybrid$/# skipped for cp313 base image: memcache_hybrid/' requirements.txt && \
    sed -i 's/if(NOT ${TORCH_VERSION} VERSION_EQUAL "2.9.0")/if(NOT ("${TORCH_VERSION}" MATCHES "^2\\.(9|10)\\.0"))/' CMakeLists.txt && \
    sed -i 's/Expected PyTorch version 2.9.0, but found ${TORCH_VERSION}/Expected PyTorch version 2.9.0 or 2.10.0*, but found ${TORCH_VERSION}/' CMakeLists.txt && \
    uv pip install -e . --no-build-isolation --exclude ${REQUIREMENTS_DIR}/exclude.txt

# 性能寻优工具msserviceprofiler安装
RUN mkdir -p /workspace/mssprofiler && cd /workspace/mssprofiler && git clone https://gitcode.com/tt0cool/MindStudio-Service-Profiler_xql.git && cd MindStudio-Service-Profiler_xql && \
    uv pip install -e . && cd ms_serviceparam_optimizer && uv pip install -e .[real] && cd ../plugins/optimizer/evalscopeplugin/ && uv pip install -e .

## 移动vllm相关减少layer size
# RUN mv /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/vllm /vllm && \
#     mv /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/torch /torch
## 因为当前vllm源码安装thirdparty/ascend-infer中会统一移动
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
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder \
    MAMBA_INFER=ascend-infer \
    PYTHON_VERSION=place_holder

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

## 拷贝ascend-infer三方软件安装包
COPY --from=builder $WORKSPACE/sglang $WORKSPACE/sglang
COPY --from=builder $WORKSPACE/sgl-kernel-npu $WORKSPACE/sgl-kernel-npu
COPY --from=builder $WORKSPACE/vllm $WORKSPACE/vllm
COPY --from=builder $WORKSPACE/vllm-ascend $WORKSPACE/vllm-ascend


##拷贝mamba的ascend-infer环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER}
# COPY --from=builder /vllm/ /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/vllm/
COPY --from=builder /torch/ /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/torch/
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/
