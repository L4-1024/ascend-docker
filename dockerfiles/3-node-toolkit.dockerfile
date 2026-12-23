# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

## http-proxy-agent最新版本8.0.0出现不兼容问题，指定版本7.0.2解决
RUN echo "registry=https://registry.npmmirror.com" > ~/.npmrc && \
    npm install -g prebuild-install --build-from-source=false && \
    npm install -g wstunnel --force && \
    cd /usr/share/node-linux-${TARGETARCH}/lib/node_modules/wstunnel && \
    sed -i 's/"http-proxy-agent":.*"/"http-proxy-agent": "^7.0.2"/' package.json && \
    sed -i 's/"https-proxy-agent":.*"/"https-proxy-agent": "^7.0.2"/' package.json && \
    npm install --omit=optional --ignore-scripts && \
    # 清理npm缓存
    npm cache clean --force && \
    rm -rf /root/.npm

## 替代systemctl做进管理
RUN npm install -g pm2 && \
    npm cache clean --force && \
    rm -rf /root/.npm

## codex
RUN npm i -g @openai/codex && \
    npm cache clean --force && \
    rm -rf /root/.npm

## claude code
RUN npm install -g @anthropic-ai/claude-code && npm install -g @musistudio/claude-code-router && \
    npm cache clean --force && \
    rm -rf /root/.npm

## opencode
RUN npm i -g opencode-ai opencode-cron && \
    npm cache clean --force && \
    rm -rf /root/.npm

RUN find /usr/share/node-linux-${TARGETARCH}/bin -maxdepth 1 -mindepth 1 \( -type f -o -type l \) | \
    while read -r tool; do ln -sf "${tool}" "/usr/local/bin/$(basename "${tool}")"; done

# 拷贝本层 smoke test 脚本
COPY config/layers/3-node-toolkit/test/ /opt/smoke-tests/3-node-toolkit/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
