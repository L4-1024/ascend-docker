# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=$MAMBA_INSTALL_PATH/bin:${PATH} \
    MAMBA_PKG_NAME=Miniforge3-Linux-${TARGETARCH}.sh \
    TMP_PATH=/tmp/

COPY tmp/miniforge3/${MAMBA_PKG_NAME} ${TMP_PATH}

RUN pkg_file=${TMP_PATH}${MAMBA_PKG_NAME} && \
    echo -e "\n====当前安装的软件包名为: ${pkg_file}" && \
    bash ${pkg_file} -b -p ${MAMBA_INSTALL_PATH} && \
    rm -f ${pkg_file}

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder

RUN echo $DEST_DESCRIPTION | sed 's/@/\n/g' > /opt/install.info
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

SHELL ["/bin/bash", "-c"]

ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=${MAMBA_INSTALL_PATH}/bin:${PATH}

COPY --from=builder ${MAMBA_INSTALL_PATH} ${MAMBA_INSTALL_PATH}

## mamba相关配置，让多个mamba环境之间可以隔离并且复用硬链接的包; 
## 创建用于放conda的envirments.txt文件的目录
## 删除mamba下默认的condarc配置文件
RUN echo 'always_copy: false' > ~/.condarc && \
    echo 'allow_softlinks: true' >> ~/.condarc && \
    echo 'always_softlink: true' >> ~/.condarc && \
    echo 'safety_checks: disabled' >> ~/.condarc && \
    echo 'use_uv: true  ### 全局启用uv处理pip依赖' >> ~/.condarc && \
    echo 'auto_activate: false  ### 主配置项控制base环境自动激活' >> ~/.condarc && \
    mkdir -p ~/.conda && \
    rm -f ${MAMBA_INSTALL_PATH}/.condarc

### mamba 安装后，添加默认的TERMINFO环境变量，默认（在不开启conda activate $env）情况下可执行reset和clear命令
### mamba 默认不会把 terminfo 终端配置目录，只会把 ncurses 包安装到全局缓存目录 /opt/mamba/pkgs/ 下，指向软件链接
RUN echo 'export TERMINFO=/usr/share/terminfo' >> ~/.bashrc

##配置conda的镜像源，使用conda install的场景的镜像源 **** ####配置pip的镜像源地址
RUN conda init bash  && eval "$(mamba shell hook --shell bash)" && \ 
    conda config --prepend channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/cloud/conda-forge/ && \
    conda config --add channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/main/  && \
    conda config --add channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/r/  && \
    pip3 config set global.index https://mirrors.huaweicloud.com/repository/pypi && \
    pip3 config set global.index-url https://mirrors.huaweicloud.com/repository/pypi/simple && \
    pip3 config set global.trusted-host mirrors.huaweicloud.com

RUN if [ ${TARGETARCH} = "amd64" ]; then \
        echo "x86_64" > /tmp/cpu_arch_${TARGETARCH}; \
    else \
        echo "aarch64" > /tmp/cpu_arch_${TARGETARCH}; \
    fi;