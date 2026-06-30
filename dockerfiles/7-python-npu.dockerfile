# Layer 7: Python-NPU
# NPU 强依赖层：MindSpeed/MindIE + 推理引擎
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG PYTHON_VERSION=place_holder
ARG DEVICE=place_holder

ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

SHELL ["mamba", "run", "-n", "ascend-torch", "/bin/bash", "-o", "pipefail", "-c"]

# Refresh NPU requirements from current build context.
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/7-python-npu/* ${REQUIREMENTS_DIR}/

# --- 从 staging 安装 ---
COPY tmp_versions/${BUILD_VERSION}/7-python-npu/${TARGETARCH}/ /tmp/staging/
COPY config/scripts/install/install_layer7_python_npu.sh /tmp/install_layer.sh
RUN chmod +x /tmp/install_layer.sh && \
    PYTHON_VERSION=${PYTHON_VERSION} /tmp/install_layer.sh && \
    rm -f /tmp/install_layer.sh

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    MAMBA_INSTALL_PATH=/opt/mamba \
    PYTHON_VERSION=place_holder \
    WORKSPACE=/workspace

COPY --from=builder /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-torch

RUN ln -sf /opt/mamba/envs/ascend-torch /opt/mamba/envs/python-npu

# Mooncake native libraries
COPY --from=builder /usr/local/lib/libmooncake* /usr/local/lib/
COPY --from=builder /usr/local/include/mooncake /usr/local/include/mooncake
RUN ldconfig && rm -f /usr/local/lib/.mooncake-lib-placeholder

## 在 workspace 下保留常用推理软件入口
RUN set -eux; \
    site_packages="${MAMBA_INSTALL_PATH}/envs/ascend-torch/lib/python${PYTHON_VERSION}/site-packages"; \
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
    link_site_package vllm_omni "${WORKSPACE}/vllm-omni"; \
    link_site_package sglang "${WORKSPACE}/sglang"; \
    link_site_package mooncake "${WORKSPACE}/mooncake"; \
    link_site_package ms_service_profiler "${WORKSPACE}/mindstudio_service_profiler"; \
    link_site_package deep_ep "${WORKSPACE}/sgl-kernel-npu/deep_ep"; \
    link_site_package sgl_kernel_npu "${WORKSPACE}/sgl-kernel-npu/sgl_kernel_npu"

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
