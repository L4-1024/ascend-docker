ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG MINDSPEED_VERSION=place_holder
ARG MINDSPEED_CORE_VERSION=place_holder
ARG MINDIE_VERSION=place_holder

# 不再 clone ascend-torch 环境；直接在 ascend-torch 中追加安装 MindSpeed/MindIE 包。
# 运行时通过 symlink 保留 conda activate ascend-mind 的用户体验。
SHELL ["mamba", "run", "-n", "ascend-torch", "/bin/bash", "-c"]

COPY tmp/mindie_sd/${MINDIE_VERSION}/${TARGETARCH}/mindiesd-*.whl /tmp/
COPY tmp/mindspeed/${MINDSPEED_CORE_VERSION}/mindspeed-*.whl /tmp/
COPY tmp/mindspeed_mm/${MINDSPEED_VERSION}/mindspeed_mm-*.whl /tmp/

RUN export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    mindspeed_mm_wheel=$(find /tmp -maxdepth 1 -name 'mindspeed_mm-*.whl' | head -n 1) && \
    uv pip install /tmp/mindspeed-*.whl "${mindspeed_mm_wheel}" /tmp/mindiesd-*.whl \
      --no-deps \
      --no-cache-dir && \
    uv pip install portalocker==2.8.2 rich==13.7.1 xlsxwriter==3.2.0 openpyxl==3.1.5 --no-cache-dir && \
    uv cache clean && \
    rm -f /tmp/mindspeed-*.whl /tmp/mindspeed_mm-*.whl /tmp/mindiesd-*.whl
RUN chmod 640 /opt/mamba/envs/ascend-torch/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so

### runtime的镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

## Copy the modified ascend-torch conda env from builder (mindiesd, mindspeed, mindspeed_mm)
COPY --from=builder /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-torch

# 创建 symlink 保留 conda activate ascend-mind 的用户体验
RUN ln -sf /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-mind

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
