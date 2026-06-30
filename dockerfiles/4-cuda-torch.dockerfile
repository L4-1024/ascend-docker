# Layer 4: CUDA-Torch
# GPU/CUDA 分支的 PyTorch 安装层
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
ARG PYTHON_VERSION=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# --- CUDA Toolkit 安装 ---
RUN wget -q https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-keyring_1.1-1_all.deb && \
    dpkg -i cuda-keyring_1.1-1_all.deb && \
    apt-get update && \
    apt-get -y install cuda-toolkit-13-0 && \
    rm -f cuda-keyring_1.1-1_all.deb

# --- 从 staging 安装 CUDA PyTorch ---
COPY tmp_versions/${BUILD_VERSION}/4-cuda-torch/${TARGETARCH}/ /tmp/staging/
COPY config/scripts/install/install_layer4_cuda_torch.sh /tmp/install_layer.sh
RUN chmod +x /tmp/install_layer.sh && /tmp/install_layer.sh && rm -f /tmp/install_layer.sh

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
