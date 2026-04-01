# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

COPY tmp/ascend_install.md /opt/ascend_install.md
COPY tmp/image.info /etc/Ascend/image.info
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

ARG MAMBA_ENV=place_holder
ARG DEVICE=place_holder

## 替代systemctl做进管理
RUN npm install -g pm2

## codex
RUN npm i -g @openai/codex

## claude code
RUN npm install -g @anthropic-ai/claude-code && npm install -g @musistudio/claude-code-router

## opencode
RUN npm i -g opencode-ai

## nanoclaw/openclaw/nullclaw
RUN cd $WORKSPACE && \
    git clone https://gitcode.com/gh_mirrors/na/nanoclaw.git && \
    npm install -g openclaw@2026.3.28 && \
    curl -fsSL https://skillhub-1388575217.cos.ap-guangzhou.myqcloud.com/install/install.sh | bash && mv /root/.local/bin/* /usr/local/bin/

## sii客户端
COPY tmp/sii/sii /usr/local/bin/

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]

## 配套模型验证运行环境
RUN cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-test.git && cd ascend-test && \
    uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git && cd efficient-ai-infrastructure && uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-registry.git && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-inference.git

### 多版本的transformers安装
# PYTHONPATH=/workspace/transformers-4.57.6的使用
RUN pip install transformers==4.57.6 --target=$WORKSPACE/transformers-4.57.6 --no-deps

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
    git clone -b Test_Branch https://gitcode.com/Ascend-SACT/Run_Benchmark.git

## 性能自动调优
RUN apt-get update && apt-get install libsqlite3-dev && \
    cd $WORKSPACE/ && git clone https://gitcode.com/tt0cool/MindStudio-Service-Profiler_xql.git MindStudio-Service-Profiler && cd MindStudio-Service-Profiler && \
    pip install -e . && cd ms_serviceparam_optimizer && pip install -e .[real]


### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && \
    for env in ascend-torch ascend-mind ascend-infer; do \
        /opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}.txt; \
    done

