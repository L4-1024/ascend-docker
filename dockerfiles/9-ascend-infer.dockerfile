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
ARG SGL_KERNEL_NPU_VERSION=latest
ARG MINDSTUDIO_SERVICE_PROFILER_VERSION=latest
ARG MEMFABRIC_ZBAL_VERSION=1.1.0


ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

ARG MAMBA_INFER=ascend-infer
ARG WORKSPACE=/workspace
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN conda create -p /opt/mamba/envs/${MAMBA_INFER} --clone /opt/mamba/envs/${MAMBA_ENV} && \
    materialize_conda_env_hooks.sh "/opt/mamba/envs/${MAMBA_INFER}" && \
    materialize_conda_site_package_symlinks.sh "/opt/mamba/envs/${MAMBA_INFER}"
SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

# Refresh infer requirements from current build context; base image may contain stale /tmp/requirements.
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/9-ascend-infer/* ${REQUIREMENTS_DIR}/
COPY tmp/sgl_kernel_npu/${SGL_KERNEL_NPU_VERSION}/${TARGETARCH}/deep_ep*.whl /tmp/
COPY tmp/sgl_kernel_npu/${SGL_KERNEL_NPU_VERSION}/${TARGETARCH}/sgl_kernel_npu*.whl /tmp/
COPY tmp/sglang/${SGLANG_VERSION}/sglang-*.whl /tmp/
COPY tmp/vllm/${VLLM_VERSION}/vllm-*.whl /tmp/
COPY tmp/vllm_ascend/${VLLM_ASCEND_VERSION}/${TARGETARCH}/${DEVICE}/vllm_ascend-*.whl /tmp/
COPY tmp/memfabric_zbal/${MEMFABRIC_ZBAL_VERSION}/${TARGETARCH}/memfabric_zbal-*.whl /tmp/
COPY tmp/mindstudio_service_profiler/${MINDSTUDIO_SERVICE_PROFILER_VERSION}/${TARGETARCH}/*.whl /tmp/mindstudio_service_profiler/

RUN uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_INFER}.txt --exclude ${REQUIREMENTS_DIR}/exclude.txt && \
    uv cache clean

# Source-built inference wheels are prepared by the host cache step and consumed in one layer.
RUN set -eux; \
    exclude_file="${REQUIREMENTS_DIR}/exclude.txt"; \
    export CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse; \
    export CARGO_HTTP_TIMEOUT=120; \
    sglang_wheel=$(find /tmp -maxdepth 1 -name 'sglang-*.whl' | head -n 1); \
    vllm_wheel=$(find /tmp -maxdepth 1 -name 'vllm-*.whl' | head -n 1); \
    test -n "${sglang_wheel}"; \
    test -n "${vllm_wheel}"; \
    uv pip install "${vllm_wheel}[audio]" --exclude "${exclude_file}" --no-cache-dir; \
    uv pip install /tmp/memfabric_zbal-*.whl --exclude "${exclude_file}" --no-cache-dir; \
    uv pip install /tmp/vllm_ascend-*.whl --exclude "${exclude_file}" --no-cache-dir; \
    uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}" --no-cache-dir; \
    python -c 'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None'; \
    uv pip install /tmp/mindstudio_service_profiler/*.whl --exclude "${exclude_file}" --no-cache-dir; \
    uv pip install /tmp/deep_ep*.whl /tmp/sgl_kernel_npu*.whl --exclude "${exclude_file}" --no-cache-dir; \
    rm -f /tmp/sglang-*.whl /tmp/vllm-*.whl /tmp/vllm_ascend-*.whl /tmp/memfabric_zbal-*.whl /tmp/mindstudio_service_profiler/*.whl /tmp/deep_ep*.whl /tmp/sgl_kernel_npu*.whl && \
    cd "$(python -m pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && ln -s deep_ep/deep_ep_cpp*.so

# TODO(remove-after-upstream-fix): vLLM Ascend 0.19.x still references the old
# triton.language.extra.ascend.libdevice.pow path with triton-ascend 3.2.1.
# Drop this install-time patch once vllm-ascend publishes the corrected path.
RUN set -eux; \
    site_packages="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"; \
    pow_files="$(grep -RIl 'triton\.language\.extra\.ascend\.libdevice\.pow' "${site_packages}/vllm_ascend" || true)"; \
    if [ -z "${pow_files}" ]; then \
        echo "vllm-ascend pow patch target not found in site-packages install" >&2; \
        exit 1; \
    fi; \
    printf '%s\n' "${pow_files}" | xargs sed -i 's/triton\.language\.extra\.ascend\.libdevice\.pow/triton.language.extra.libdevice.pow/g'

RUN set -eux; \
    python -m pip check > /tmp/ascend-infer-pip-check.log 2>&1 || true; \
    cat /tmp/ascend-infer-pip-check.log; \
    missing_requirements=$(grep 'which is not installed' /tmp/ascend-infer-pip-check.log | \
        grep -Ev '^(te .* requires tornado|mindstudio-insight-jupyterlab .* requires (jupyterlab|tornado)|descript-audiotools .* requires (argbind|ffmpy|flatten-dict|julius|markdown2|pyloudnorm|pystoi|randomname|torch-stoi)|triton-ascend .* requires (pytest-xdist|triton)|xgrammar .* requires triton), which is not installed\.$' || true); \
    if [ -n "${missing_requirements}" ]; then \
        echo "ascend-infer has missing Python dependencies:" >&2; \
        echo "${missing_requirements}" >&2; \
        exit 1; \
    fi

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
    MAMBA_INSTALL_PATH=/opt/mamba \
    MAMBA_INFER=ascend-infer \
    PYTHON_VERSION=place_holder \
    WORKSPACE=/workspace

##拷贝mamba的ascend-infer环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER}
COPY --from=builder /torch/ /opt/mamba/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages/torch/
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

## 在 workspace 下保留常用推理软件入口，实际包只安装在 ascend-infer 的 site-packages 中
RUN set -eux; \
    site_packages="${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages"; \
    link_site_package() { \
        package_path="${site_packages}/$1"; \
        workspace_path="$2"; \
        test -e "${package_path}"; \
        rm -rf "${workspace_path}"; \
        ln -s "${package_path}" "${workspace_path}"; \
        test "$(readlink "${workspace_path}")" = "${package_path}"; \
    }; \
    mkdir -p "${WORKSPACE}" "${WORKSPACE}/sgl-kernel-npu"; \
    link_site_package vllm "${WORKSPACE}/vllm"; \
    link_site_package vllm_ascend "${WORKSPACE}/vllm-ascend"; \
    link_site_package sglang "${WORKSPACE}/sglang"; \
    link_site_package ms_service_profiler "${WORKSPACE}/mindstudio_service_profiler"; \
    link_site_package deep_ep "${WORKSPACE}/sgl-kernel-npu/deep_ep"; \
    link_site_package sgl_kernel_npu "${WORKSPACE}/sgl-kernel-npu/sgl_kernel_npu"

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
