# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

COPY tmp/image.info /etc/Ascend/image.info

ARG MAMBA_ENV=place_holder
ARG TARGETARCH

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]
ENV PATH=/opt/mamba/envs/ascend-torch/bin:${PATH}

COPY requirements/* ${REQUIREMENTS_DIR}/

## 配套模型验证运行环境
RUN cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-test.git && cd ascend-test && \
    uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git && cd efficient-ai-infrastructure && uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-registry.git && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-inference.git && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/npu-adapter.git && cd npu-adapter && \
    uv pip install -e . --no-deps

### 多版本的transformers安装
# PYTHONPATH=/workspace/transformers-4.57.6的使用
RUN uv pip install -r ${REQUIREMENTS_DIR}/multi-version.txt --target=$WORKSPACE/transformers-4.57.6

### 多版本的numpy安装
# PYTHONPATH=/workspace/numpy-1.26.4的使用
RUN uv pip install -r ${REQUIREMENTS_DIR}/multi-version.txt --target=$WORKSPACE/numpy-1.26.4

## 三方/usr/local/Ascend/thirdparty软件安装
## 安装Qwen-Image/MOVA/Wan2.2
## ascend-inference推理代码, 不依赖推理引擎的推理场景集合
## msprof-analyze性能分析工具
RUN mkdir -p /usr/local/Ascend/thirdparty && cd /usr/local/Ascend/thirdparty && \
    git clone https://modelers.cn/MindIE/Wan2.2.git && \
    sed -i 's/fused=True/fused=False/g' /usr/local/Ascend/thirdparty/Wan2.2/wan/distributed/sequence_parallel.py && \
    sed -i 's/fused=True/fused=False/g' /usr/local/Ascend/thirdparty/Wan2.2/wan/modules/model.py && \
    git clone https://modelers.cn/MindIE/Qwen-Image.git && \
    git clone https://gitcode.com/leland17/MOVA.git -b feat/npu && \
    git clone https://gitcode.com/Ascend/msprof-analyze.git && \
    git clone -b main https://gitcode.com/Ascend-SACT/Run_Benchmark.git && \
    git clone https://gitcode.com/Ascend/msmodelslim.git && cd msmodelslim && bash install.sh

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && \
    for env in ascend-torch ascend-mind; do \
        /opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}.txt; \
    done

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"
