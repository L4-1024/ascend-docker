# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

# 基于镜像仓库的Ubuntu 24.04基础镜像构建
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

# 设置错误处理和日志记录
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder


COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

# 设置环境变量，避免交互提示
ENV DEBIAN_FRONTEND=noninteractive

# 更新系统软件源并安装基础依赖
# 备份原有的软件源配置文件
RUN mv /etc/apt/sources.list /etc/apt/sources.list.bak && \
    mkdir -p /etc/apt/sources.list.d && \
    { \
      echo 'Types: deb deb-src'; \
      echo 'Suites: noble noble-updates noble-security'; \
      echo 'Components: main restricted universe multiverse'; \
      echo 'Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg'; \
      if [ "$TARGETARCH" = "amd64" ]; then \
        echo 'URIs: http://mirrors.huaweicloud.com/ubuntu/'; \
      elif [ "$TARGETARCH" = "arm64" ]; then \
        echo 'URIs: http://mirrors.huaweicloud.com/ubuntu-ports/'; \
      fi; \
    } > /etc/apt/sources.list.d/ubuntu.sources && \
    mkdir -p /etc/containers/registries.conf.d && tee /etc/containers/registries.conf.d/docker-io.conf <<EOF
unqualified-search-registries = ["docker.io"]

[[registry]]
prefix = "docker.io"
location = "docker.io"
  [[registry.mirror]]
  location = "docker.xuanyuan.me"
  [[registry.mirror]]
  location = "docker.m.daocloud.io"
  [[registry.mirror]]
  location = "hub-mirror.c.163.com"
EOF

RUN stdbuf -oL -eL bash -c 'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
        git \
        git-lfs \
        openssh-server \
        openssh-client \
        bash \
        wget \
        curl \
        gcc \
        g++ \
        make \
        cmake \
        sudo \
        vim \
        file \
        libc6 \
        zlib1g \
        openssl \
        unzip \
        rsync \
        jq \
        pciutils \
        net-tools \
        inetutils-ping \
        libblas-dev \
        gfortran \
        patchelf \
        libblas3 \
        bzip2 \
        aria2 \
        telnet \
        trash-cli \
        patchutils \
        build-essential \
        ca-certificates \
        apt-transport-https \
        squid \
        caddy \
        podman \
        podman-docker \
        libnuma-dev \
        ffmpeg \
        rdfind \
        libjemalloc2 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /var/tmp/* \
    && rm -rf /tmp/*' 

# 复制工具文件到容器内
COPY tmp/uv /tmp/uv
COPY tmp/nullclaw /tmp/nullclaw

# 复制工具文件
RUN if [ "$TARGETARCH" = "amd64" ]; then \
        UV_ARCH="x86_64"; \
    elif [ "$TARGETARCH" = "arm64" ]; then \
        UV_ARCH="aarch64"; \
    fi && \
    cp -f /tmp/uv/uv-${UV_ARCH}-unknown-linux-gnu/* /usr/local/bin/ && \
    cp -f /tmp/nullclaw/nullclaw-linux-${TARGETARCH}.bin /usr/local/bin/nullclaw

RUN echo '[storage]' > /etc/containers/storage.conf && \
    echo 'driver = "vfs"' >> /etc/containers/storage.conf && \
    echo 'runroot = "/run/containers/storage"' >> /etc/containers/storage.conf && \
    echo 'graphroot = "/var/lib/containers/storage"' >> /etc/containers/storage.conf && \
    echo "ClientAliveInterval 60" >> /etc/ssh/sshd_config && \
    echo "ClientAliveCountMax 30" >> /etc/ssh/sshd_config && \
    echo 'export HISTFILE=~/.bash_history' >> ~/.bashrc && \
    echo 'export HISTTIMEFORMAT="%Y-%m-%d %H:%M:%S "' >> ~/.bashrc && \
    echo 'PROMPT_COMMAND="history -a; history -c; history -r; $PROMPT_COMMAND"' >> ~/.bashrc && \
    echo 'export TZ=Asia/Shanghai' >> ~/.bashrc && \
    echo 'export LANG=C.UTF-8' >> ~/.bashrc && \
    echo 'LANG=C.UTF-8' > /etc/locale.conf && \
    echo 'LC_ALL=C.UTF-8' >> /etc/locale.conf && \
    dpkg -l > /opt/apt_packages.txt && \
    touch /usr/local/bin/start.sh && \
    chmod +x /usr/local/bin/start.sh

# 构建完成后执行健康检查
RUN echo "健康检查: 验证系统配置" && \
    echo "系统版本: $(lsb_release -a 2>/dev/null || cat /etc/os-release)" && \
    echo "架构: $TARGETARCH" && \
    echo "UV版本: $(uv --version 2>/dev/null || echo 'UV not found')" && \
    echo "构建成功完成！"

CMD ["/usr/local/bin/start.sh"]