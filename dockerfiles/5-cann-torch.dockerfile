# Layer 5: CANN-Torch
# 共享 NPU torch 层：CANN toolkit/NNAL + torchvision_npu
# 所有 Python 包安装到 mamba base 环境，不创建独立 conda 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH BUILD_VERSION CANN_VERSION PYTHON_VERSION

# 升级 base 环境的 Python 版本到指定预期的
# 快照当前 /opt/mamba，用于后续提取增量
RUN cp -a /opt/mamba /opt/mamba-snapshot
RUN mamba install -n base python=${PYTHON_VERSION} -y && \
    mamba clean -a -y

# --- 从 staging 拷贝所有脚本和软件包（符号链接自动解析） ---
COPY tmp_versions/${BUILD_VERSION}/5-cann-torch/${TARGETARCH}/ /tmp/stage/

RUN export TARGETARCH=${TARGETARCH} && \
    export CANN_VERSION=${CANN_VERSION} && \
    /tmp/stage/install/install_cann.sh

RUN export CANN_VERSION=${CANN_VERSION} && \
    /tmp/stage/install/install_npu_torch.sh

# 提取增量文件（相比 base image 的 /opt/mamba）
RUN rsync -a --compare-dest=/opt/mamba-snapshot/ /opt/mamba/ /opt/mamba-delta/ && \
    rm -rf /opt/mamba-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH

# 复制 mamba base 环境（包含 Python 3.13 + torch_npu 等）
COPY --from=installer /opt/mamba-delta /opt/mamba

# 复制 CANN 安装
COPY --from=installer /usr/local/Ascend /usr/local/Ascend
COPY --from=installer /etc/Ascend /etc/Ascend

# 设置环境变量
ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV PATH=${ASCEND_TOOLKIT_HOME}/bin:${PATH}
ENV LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${LD_LIBRARY_PATH}

LABEL authors="Liao lile"
