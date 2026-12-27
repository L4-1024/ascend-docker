# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等
ARG MINIFORGE_VERSION=place_holder
ARG PYTHON_VERSION=place_holder

ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=$MAMBA_INSTALL_PATH/bin:${PATH} \
    MAMBA_PKG_NAME=Miniforge3-Linux-${TARGETARCH}.sh \
    TMP_PATH=/tmp/

COPY cache/miniforge/${MINIFORGE_VERSION}/${TARGETARCH}/${MAMBA_PKG_NAME} ${TMP_PATH}

RUN pkg_file=${TMP_PATH}${MAMBA_PKG_NAME} && \
    bash ${pkg_file} -b -p ${MAMBA_INSTALL_PATH} && \
    rm -f ${pkg_file} && \
    mamba clean -a -y && \
    rm -rf ${MAMBA_INSTALL_PATH}/pkgs

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG PYTHON_VERSION=3.13 \
    DEST_IMAGE=place_holder \
    AUTHOR=place_holder

SHELL ["/bin/bash", "-c"]

ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=${MAMBA_INSTALL_PATH}/bin:${PATH} \
    UV_HTTP_TIMEOUT=120

COPY --from=installer ${MAMBA_INSTALL_PATH} ${MAMBA_INSTALL_PATH}

RUN echo 'always_copy: false' > ~/.condarc && \
    echo 'allow_softlinks: true' >> ~/.condarc && \
    echo 'always_softlink: true' >> ~/.condarc && \
    echo 'safety_checks: disabled' >> ~/.condarc && \
    echo 'use_uv: true' >> ~/.condarc && \
    echo 'auto_activate: false' >> ~/.condarc && \
    mkdir -p ~/.conda && \
    rm -f ${MAMBA_INSTALL_PATH}/.condarc && \
    echo 'export TERMINFO=/usr/share/terminfo' >> ~/.bashrc && \
    conda init bash && eval "$(mamba shell hook --shell bash)" && \
    conda config --add channels https://mirrors.ustc.edu.cn/anaconda/pkgs/main && \
    conda config --add channels https://mirrors.ustc.edu.cn/anaconda/pkgs/r && \
    conda config --add channels https://mirrors.ustc.edu.cn/anaconda/cloud/conda-forge && \
    pip3 config set global.index https://mirrors.huaweicloud.com/repository/pypi && \
    pip3 config set global.index-url https://mirrors.huaweicloud.com/repository/pypi/simple && \
    pip3 config set global.trusted-host mirrors.huaweicloud.com

RUN mkdir -p ~/.config/uv && cat > ~/.config/uv/uv.toml <<EOF
# 定义国内索引（优先级从上到下）
index-strategy = "unsafe-best-match"  # 策略：只在第一个匹配的索引下载

[[index]]
url = "https://mirrors.huaweicloud.com/repository/pypi/simple"
default = true  # 设为默认主源
[[index]]
url = "https://mirrors.aliyun.com/pypi/simple/"
[[index]]
url = "https://pypi.tuna.tsinghua.edu.cn/simple"
[[index]]
url = "https://download.pytorch.org/whl/cpu/"
EOF

# 升级 base 环境的 Python 版本到指定预期版本
RUN mamba install -n base python=${PYTHON_VERSION} -y && \
    mamba clean -a -y

# 确保所有登录/非登录 shell、SSH、ma-user 与极简 PATH 均默认解析到 /opt/mamba/bin/python（不破坏 Ubuntu /usr/bin/python3）
RUN printf 'export MAMBA_INSTALL_PATH=/opt/mamba\nexport PATH="/opt/mamba/bin:${PATH}"\n' > /etc/profile.d/mamba.sh && \
    chmod 644 /etc/profile.d/mamba.sh && \
    if [ -f /etc/environment ] && ! grep -q '/opt/mamba/bin' /etc/environment; then \
      sed -i 's|^PATH="|PATH="/opt/mamba/bin:|' /etc/environment; \
    fi && \
    for bin in python python3 pip pip3 conda mamba; do \
      if [ -x "/opt/mamba/bin/${bin}" ]; then \
        ln -sf "/opt/mamba/bin/${bin}" "/usr/local/bin/${bin}"; \
      fi; \
    done

# 拷贝本层 smoke test 脚本
COPY config/layers/2-python-runtime/test/ /opt/smoke-tests/2-python-runtime/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
