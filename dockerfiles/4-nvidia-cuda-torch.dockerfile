# Layer 4: CUDA-Torch
# GPU/CUDA 分支的 PyTorch 安装层
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# --- CUDA Toolkit 安装 ---
RUN if [ "${TARGETARCH}" = "amd64" ]; then CUDA_ARCH="x86_64"; else CUDA_ARCH="sbsa"; fi && \
    wget -q https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/${CUDA_ARCH}/cuda-keyring_1.1-1_all.deb && \
    dpkg -i cuda-keyring_1.1-1_all.deb && \
    apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get -y install --no-install-recommends cuda-toolkit-13-0 && \
    rm -f cuda-keyring_1.1-1_all.deb && \
    apt-get clean && rm -rf /var/lib/apt/lists/* /var/tmp/* /tmp/*

# --- 通过 BuildKit bind mount 读取 staging（零冗余 COPY 层） ---
RUN --mount=type=bind,source=stage/${BUILD_VERSION}/4-nvidia-cuda-torch/${TARGETARCH},target=/tmp/stage,ro \
    --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv \
    /tmp/stage/install/install.sh

COPY config/layers/4-nvidia-cuda-torch/test/ /opt/smoke-tests/4-nvidia-cuda-torch/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
