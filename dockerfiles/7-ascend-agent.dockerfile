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

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-c"]

## 配套模型验证运行环境
RUN cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-test.git && cd ascend-test && \
    uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git && cd efficient-ai-infrastructure && uv pip install -e . && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-registry.git && \
    cd $WORKSPACE/ && git clone https://gitcode.com/Ascend-SACT/ascend-inference.git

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


### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && \
    for env in ascend-torch ascend-mind ascend-infer; do \
        /opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}.txt; \
    done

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
    git clone https://gitcode.com/gh_mirrors/na/nanoclaw.git
RUN npm install -g openclaw@2026.3.2

## sii客户端
COPY tmp/sii/sii /usr/local/bin/

### 后续直接搬移到1-ubuntu.dockfile中
# 创建 .ssh 目录并设置安全权限
RUN mkdir -p /root/.ssh && chmod 700 /root/.ssh

# 拷贝公钥并设置只读权限
COPY config/id_ed25519_ascend.pub /root/.ssh/
RUN chmod 400 /root/.ssh/id_ed25519_ascend.pub

# 追加公钥到 authorized_keys 并限制权限
RUN cat /root/.ssh/id_ed25519_ascend.pub >> /root/.ssh/authorized_keys \
    && chmod 600 /root/.ssh/authorized_keys

### ma处理
RUN default_group=$(getent group 100 | awk -F ':' '{print $1}') || echo "gid: 100 does not exist" && \
if [ ! -z ${default_group} ] && [ ${default_group} != "ma-group" ]; then \
    groupdel -f ${default_group}; \
fi
RUN groupadd -g 100 ma-group && useradd -d /home/ma-user -m -u 1000 -g 100 -s /bin/bash ma-user && chmod -R 750 /home/ma-user && chown -R 1000:100 /home/ma-user && usermod -aG root ma-user
RUN echo "source /usr/local/Ascend/ascend-toolkit/set_env.sh" >> /home/ma-user/.bashrc && echo "source /usr/local/Ascend/ascend-toolkit/latest/share/info/ascendnpu-ir/bin/set_env.sh" >> /home/ma-user/.bashrc && echo "export source /usr/local/Ascend/nnal/atb/set_env.sh" >> /home/ma-user/.bashrc
