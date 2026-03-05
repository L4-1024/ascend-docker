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
RUN npm install -g @anthropic-ai/claude-code
   
## opencode
RUN npm i -g opencode-ai

## nanoclaw/openclaw/nullclaw
RUN export ASCEND_AGENT=/usr/local/Ascend/ascend-agent/ && \
    mkdir -p $ASCEND_AGENT && \
    cd $ASCEND_AGENT && \
    git clone https://gitcode.com/gh_mirrors/na/nanoclaw.git
RUN npm install -g openclaw@2026.3.2

COPY tmp/sii/sii /usr/local/bin/    