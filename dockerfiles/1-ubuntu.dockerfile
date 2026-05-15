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

RUN apt-get update && \
    apt-get install --no-install-recommends -y ca-certificates wget && \
    wget https://ascend.devcloud.huaweicloud.com/cann/debian/cann-keyring_1.0.0_all.deb && \
    dpkg -i cann-keyring_1.0.0_all.deb && \
    rm -f cann-keyring_1.0.0_all.deb

RUN stdbuf -oL -eL bash -c 'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
        git \
        git-lfs \
        openssh-server \
        openssh-client \
        autossh \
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
        ncdu \
        btop \
        tree \
        tmux \
        ripgrep \
        libsqlite3-dev \
        bubblewrap \
        linux-headers-$(uname -r) \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /var/tmp/* \
    && rm -rf /tmp/*' 

## 安装rust Explore Harness: Rust harness sources are packaged, but no compatible packaged prebuilt or cargo was found
# RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh

# 复制工具文件到容器内
COPY tmp/uv /tmp/uv

# 复制工具文件
RUN if [ "$TARGETARCH" = "amd64" ]; then \
        UV_ARCH="x86_64"; \
    elif [ "$TARGETARCH" = "arm64" ]; then \
        UV_ARCH="aarch64"; \
    fi && \
    cp -f /tmp/uv/uv-${UV_ARCH}-unknown-linux-gnu/* /usr/local/bin/

RUN echo '[storage]' > /etc/containers/storage.conf && \
    echo 'driver = "vfs"' >> /etc/containers/storage.conf && \
    echo 'runroot = "/run/containers/storage"' >> /etc/containers/storage.conf && \
    echo 'graphroot = "/var/lib/containers/storage"' >> /etc/containers/storage.conf && \
    echo "ClientAliveInterval 60" >> /etc/ssh/sshd_config && \
    echo "ClientAliveCountMax 30" >> /etc/ssh/sshd_config && \
    echo "TCPKeepAlive yes" >> /etc/ssh/sshd_config && \
    echo "IPQoS throughput" >> /etc/ssh/sshd_config && \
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
RUN echo "source /usr/local/Ascend/ascend-toolkit/set_env.sh" >> /home/ma-user/.bashrc && echo "source /usr/local/Ascend/ascend-toolkit/latest/share/info/ascendnpu-ir/bin/set_env.sh" >> /home/ma-user/.bashrc && echo "source /usr/local/Ascend/nnal/atb/set_env.sh" >> /home/ma-user/.bashrc

CMD ["/usr/local/bin/start.sh"]
