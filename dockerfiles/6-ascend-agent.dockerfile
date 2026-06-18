# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG MAMBA_ENV=place_holder
ARG TARGETARCH
ARG SII_VERSION=place_holder

## hermes-agent
## TODO(cache-phase): prebuild hermes-agent under tmp/hermes_agent/${HERMES_AGENT_VERSION}/${TARGETARCH}/ and install from local cache.
# RUN PATH=/opt/mamba/envs/ascend-torch/bin:${PATH} && \
#     source /opt/mamba/bin/activate ascend-torch && \
#     export UV_HTTP_TIMEOUT=600 && \
#     curl -fsSL https://raw.gitcode.com/leland17/public/blobs/8d05da690275026fbaa508e5f76ca852da6550f3/hermes_install.sh -o /tmp/hermes_install.sh && \
#     sed -i 's/^PYTHON_VERSION="3.11"/PYTHON_VERSION="3.13"/' /tmp/hermes_install.sh && \
#     sed -i 's#^REPO_URL_HTTPS=.*#REPO_URL_HTTPS="https://gitcode.com/GitHub_Trending/he/hermes-agent.git"#' /tmp/hermes_install.sh && \
#     sed -i 's/git clone --branch "$BRANCH" "$REPO_URL_HTTPS" "$INSTALL_DIR"/git -c http.version=HTTP\/1.1 clone --depth 1 --single-branch --branch "$BRANCH" "$REPO_URL_HTTPS" "$INSTALL_DIR" || git -c http.version=HTTP\/1.1 clone --depth 1 --single-branch --branch "$BRANCH" "$REPO_URL_HTTPS" "$INSTALL_DIR" || git -c http.version=HTTP\/1.1 clone --depth 1 --single-branch --branch "$BRANCH" "$REPO_URL_HTTPS" "$INSTALL_DIR"/' /tmp/hermes_install.sh && \
#     sed -i 's/\$UV_CMD sync --extra all --locked/$UV_CMD sync --locked/' /tmp/hermes_install.sh && \
#     sed -i 's/install_tier "all" "\.\[all\]"/install_tier "core only (no extras)" "."/' /tmp/hermes_install.sh && \
#     bash /tmp/hermes_install.sh --no-venv --skip-browser && \
#     uv cache clean && \
#     rm -f /tmp/hermes_install.sh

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
RUN npm i -g oh-my-codex && omx setup --scope user --install-mode legacy && \
    npm cache clean --force && \
    rm -rf /root/.npm
RUN mkdir -p ~/.codex/skills && git clone https://gitcode.com/GitHub_Trending/su/superpowers.git ~/.codex/skills/superpowers

## claude code
RUN npm install -g @anthropic-ai/claude-code && npm install -g @musistudio/claude-code-router && \
    npm cache clean --force && \
    rm -rf /root/.npm

## opencode
RUN npm i -g opencode-ai && \
    npm cache clean --force && \
    rm -rf /root/.npm

RUN find /usr/share/node-linux-${TARGETARCH}/bin -maxdepth 1 -mindepth 1 \( -type f -o -type l \) | \
    while read -r tool; do ln -sf "${tool}" "/usr/local/bin/$(basename "${tool}")"; done

## sii客户端
COPY tmp/sii/${SII_VERSION}/sii /usr/local/bin/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
