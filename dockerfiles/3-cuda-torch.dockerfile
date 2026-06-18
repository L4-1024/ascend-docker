# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
ARG PYTHON_VERSION=place_holder
ARG AUDIOTOOLS_VERSION=place_holder
# 创建mamba环境并设置shell
RUN mamba create -n torch python=${PYTHON_VERSION} -y && \
    mamba clean -a -y

SHELL ["mamba","run","-n","torch","/bin/bash", "-o", "pipefail", "-c"]

RUN wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-keyring_1.1-1_all.deb && \
    dpkg -i cuda-keyring_1.1-1_all.deb && \
    apt-get update && \
    apt-get -y install cuda-toolkit-13-0

ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}
COPY config/requirements/3-cuda-torch/* ${REQUIREMENTS_DIR}/
COPY tmp/audiotools/${AUDIOTOOLS_VERSION}/descript_audiotools-*.whl /tmp/

RUN uv pip install torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.tuna.tsinghua.edu.cn/simple && \
    uv pip install /tmp/descript_audiotools-*.whl --no-cache-dir && \
    uv pip install -r ${REQUIREMENTS_DIR}/cuda.txt && \
    uv cache clean && \
    rm -f /tmp/descript_audiotools-*.whl && \
    echo "conda activate torch" >> ~/.bashrc && \
    echo "export PATH=/usr/local/cuda-13.0/bin:$PATH" >> ~/.bashrc && \
    echo "export LD_LIBRARY_PATH=/usr/local/cuda-13.0/lib64:$LD_LIBRARY_PATH" >> ~/.bashrc

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
