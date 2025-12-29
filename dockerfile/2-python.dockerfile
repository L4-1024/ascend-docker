# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=$MAMBA_INSTALL_PATH/bin:${PATH} \
    MAMBA_PKG_NAME=Miniforge3-25.11.0-1-Linux-x86_64.sh \
    TMP_PATH=/tmp/

COPY software/${MAMBA_PKG_NAME} ${TMP_PATH}

RUN pkg_file=${TMP_PATH}${MAMBA_PKG_NAME} && \
    echo -e "\n当前安装的软件包名为: ${pkg_file}" && \
    bash ${pkg_file} -b -p ${MAMBA_INSTALL_PATH} && \
    rm -f ${pkg_file}

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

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
    echo 'use_uv: true  # 全局启用uv处理pip依赖' >> ~/.condarc && \
    echo 'auto_activate: false  # 主配置项控制base环境自动激活' >> ~/.condarc && \
    mkdir -p ~/.conda && \
    rm -f ${MAMBA_INSTALL_PATH}/.condarc

##配置conda的镜像源，使用conda install的场景的镜像源 **** ####配置pip的镜像源地址
RUN conda init bash  && eval "$(mamba shell hook --shell bash)" && \ 
    conda config --prepend channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/cloud/conda-forge/ && \
    conda config --add channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/main/  && \
    conda config --add channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/r/  && \
    conda config --add channels https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/msys2/ && \
    pip3 config set global.index https://mirrors.huaweicloud.com/repository/pypi && \
    pip3 config set global.index-url https://mirrors.huaweicloud.com/repository/pypi/simple && \
    pip3 config set global.trusted-host mirrors.huaweicloud.com