# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG MAMBA_ENV=place_holder
ARG TARGETARCH
ARG WORKSPACE_STAGE=/opt/ascend-workspace-stage

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]
ENV PATH=/opt/mamba/envs/ascend-torch/bin:${PATH}

COPY config/requirements/7-ascend-runtime-base/* ${REQUIREMENTS_DIR}/

## 配套模型验证运行环境
## TODO(cache-phase): move these reusable repository checkouts into config/artifacts/7-ascend-runtime-base
## download/source artifacts so the cache phase owns network access and Docker consumes local tmp/ payloads.
RUN rm -rf "${WORKSPACE_STAGE}" && mkdir -p "${WORKSPACE_STAGE}/ascend-sact" && cd "${WORKSPACE_STAGE}/ascend-sact" && git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-test.git && cd ascend-test && \
    cd "${WORKSPACE_STAGE}/ascend-sact/" && git clone --depth 1 https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git && \
    cd "${WORKSPACE_STAGE}/ascend-sact/" && git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-registry.git && \
    cd "${WORKSPACE_STAGE}/ascend-sact/" && git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-inference.git && \
    cd "${WORKSPACE_STAGE}/ascend-sact/" && git clone --depth 1 https://gitcode.com/Ascend-SACT/npu-adapter.git

## 三方$WORKSPACE/thirdparty软件安装
## TODO(cache-phase): move reusable third-party model/tool repositories into config/artifacts/7-ascend-runtime-base
## and COPY prepared tmp/ payloads here to avoid repeated Docker-time git clones.
## 安装Qwen-Image/MOVA/Wan2.2
## ascend-inference推理代码, 不依赖推理引擎的推理场景集合
RUN mkdir -p "${WORKSPACE_STAGE}/thirdparty" && cd "${WORKSPACE_STAGE}/thirdparty" && \
    git clone --depth 1 https://modelers.cn/MindIE/Wan2.2.git && \
    sed -i 's/fused=True/fused=False/g' "${WORKSPACE_STAGE}/thirdparty/Wan2.2/wan/distributed/sequence_parallel.py" && \
    sed -i 's/fused=True/fused=False/g' "${WORKSPACE_STAGE}/thirdparty/Wan2.2/wan/modules/model.py" && \
    git clone --depth 1 https://modelers.cn/MindIE/Qwen-Image.git && \
    git clone --depth 1 https://gitcode.com/leland17/MOVA.git -b feat/npu && \
    git clone --depth 1 -b main https://gitcode.com/Ascend-SACT/Run_Benchmark.git && \
    git clone --depth 1 https://gitcode.com/Ascend/msmodelslim.git && cd msmodelslim && rm -rf build/ dist/ *.egg-info/ && uv pip uninstall msmodelslim 2>/dev/null; umask 027 && uv pip install . --no-cache-dir


### 多版本的transformers安装
# PYTHONPATH=/workspace/pypi-multi-version/transformers-4.57.6的使用
### 多版本的numpy安装
# PYTHONPATH=/workspace/pypi-multi-version/numpy-1.26.4的使用
RUN set -eux; \
    mkdir -p "${WORKSPACE_STAGE}/pypi-multi-version"; \
    while IFS= read -r requirement; do \
        requirement="${requirement%%#*}"; \
        requirement="$(echo "$requirement" | xargs)"; \
        [ -z "$requirement" ] && continue; \
        case "$requirement" in \
            *==*) \
                package="${requirement%%==*}"; \
                version="${requirement#*==}"; \
                ;; \
            *) \
                echo "multi-version requirement must be pinned with ==: ${requirement}" >&2; \
                exit 1; \
                ;; \
        esac; \
        uv pip install "$requirement" \
            --target="${WORKSPACE_STAGE}/pypi-multi-version/${package}-${version}" \
            --no-cache-dir; \
    done < "${REQUIREMENTS_DIR}/multi-version.txt" && \
    uv cache clean

RUN rm -rf "${WORKSPACE}" && mkdir -p "${WORKSPACE}" && cp -a "${WORKSPACE_STAGE}/." "${WORKSPACE}/" && rm -rf "${WORKSPACE_STAGE}"

RUN uv pip install -e "${WORKSPACE}/ascend-sact/ascend-test" && \
    uv pip install -e "${WORKSPACE}/ascend-sact/efficient-ai-infrastructure" && \
    uv pip install -e "${WORKSPACE}/ascend-sact/npu-adapter" --no-deps && \
    find "${WORKSPACE}" -type d -name ".git" -exec rm -rf {} +

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
