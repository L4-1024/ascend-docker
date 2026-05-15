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
ARG TARGETARCH

## npm install的时候依赖python的环境，prebuild-install避免wstunnel的源码安装
COPY tmp/nodejs/node-linux-${TARGETARCH} /usr/share/node-linux-${TARGETARCH}
ENV PATH=$PATH:/usr/share/node-linux-${TARGETARCH}/bin
RUN echo "export PATH=$PATH:/usr/share/node-linux-\${TARGETARCH}/bin" >> /etc/profile.d/myenv.sh

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]
### 安装torchvision-npu
ENV PATH=/opt/mamba/envs/ascend-torch/bin:${PATH}
RUN source /usr/local/Ascend/ascend-toolkit/set_env.sh && cd $WORKSPACE/ && git clone https://gitcode.com/Ascend/vision.git && cd vision && python setup.py bdist_wheel && uv pip install dist/torchvision_npu*.whl


## hermes-agent
# ENV PATH=/opt/mamba/envs/ascend-torch/bin:${PATH}
# RUN source /opt/mamba/bin/activate ascend-torch && curl -fsSL https://raw.gitcode.com/leland17/public/blobs/8d05da690275026fbaa508e5f76ca852da6550f3/hermes_install.sh | bash -s -- --no-venv

## http-proxy-agent最新版本8.0.0出现不兼容问题，指定版本7.0.2解决
RUN echo "registry=https://registry.npmmirror.com" > ~/.npmrc && \
    npm install -g prebuild-install --build-from-source=false && \
    npm install -g wstunnel --force && \
    cd /usr/share/node-linux-${TARGETARCH}/lib/node_modules/wstunnel && \
    sed -i 's/"http-proxy-agent":.*"/"http-proxy-agent": "^7.0.2"/' package.json && \
    sed -i 's/"https-proxy-agent":.*"/"https-proxy-agent": "^7.0.2"/' package.json && \
    npm install && \
    # 清理npm缓存
    npm cache clean --force

## 替代systemctl做进管理
RUN npm install -g pm2

## codex
RUN npm i -g @openai/codex
RUN npm i -g oh-my-codex && omx setup --scope user --install-mode legacy
RUN mkdir -p ~/.codex/skills && git clone https://gitcode.com/GitHub_Trending/su/superpowers.git ~/.codex/skills/superpowers

## claude code
RUN npm install -g @anthropic-ai/claude-code && npm install -g @musistudio/claude-code-router

## opencode
RUN npm i -g opencode-ai

## nanoclaw/openclaw/nullclaw
# RUN cd $WORKSPACE && \
#     git clone https://gitcode.com/gh_mirrors/na/nanoclaw.git && \
#     curl -fsSL https://skillhub-1388575217.cos.ap-guangzhou.myqcloud.com/install/install.sh | bash && mv /root/.local/bin/* /usr/local/bin/
# RUN npm install --no-audit --no-fund --no-optional -g openclaw@2026.4.5

## sii客户端
COPY tmp/sii/sii /usr/local/bin/


## 配套模型验证运行环境
RUN cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-test.git && cd ascend-test && \
    uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git && cd efficient-ai-infrastructure && uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-registry.git && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-inference.git && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/npu-adapter.git && cd npu-adapter && uv pip install -e .



### 多版本的transformers安装
# PYTHONPATH=/workspace/transformers-4.57.6的使用
RUN uv pip install transformers==4.57.6 --target=$WORKSPACE/transformers-4.57.6 --no-deps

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
    git clone -b main https://gitcode.com/Ascend-SACT/Run_Benchmark.git

RUN git clone https://gitcode.com/Ascend/msmodelslim.git && cd msmodelslim &&bash install.sh

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && \
    for env in ascend-torch ascend-mind ascend-infer; do \
        /opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}.txt; \
    done

