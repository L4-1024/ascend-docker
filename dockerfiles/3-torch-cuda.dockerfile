# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder
ARG DEST_DESCRIPTION=place_holder
ARG AUTHOR=place_holder

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

# 创建mamba环境并设置shell
RUN mamba create -n torch python=3.12 -y && \
    mamba clean -a -y

SHELL ["mamba","run","-n","torch","/bin/bash", "-o", "pipefail", "-c"]

RUN wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-keyring_1.1-1_all.deb && \
    dpkg -i cuda-keyring_1.1-1_all.deb && \
    apt-get update && \
    apt-get -y install cuda-toolkit-12-9
    
RUN pip3 install torch==2.9.0 torchvision torchaudio --index-url https://download.pytorch.org/whl/cu129 && \
    pip3 install numpy && \
    pip3 install accelerate==1.11.0 && \
    pip3 install torchcodec==0.9.0 && \
    pip3 install diffusers peft librosa audiotools yunchang && \
    pip3 cache purge && \
    echo "conda activate torch" >> ~/.bashrc && \
    echo "export PATH=/usr/local/cuda-12.9/bin:$PATH" >> ~/.bashrc && \
    echo "export LD_LIBRARY_PATH=/usr/local/cuda-12.9/lib64:$LD_LIBRARY_PATH" >> ~/.bashrc
