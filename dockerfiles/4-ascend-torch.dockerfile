# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
# syntax=docker/dockerfile:1.4

# 设置错误处理和日志记录
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ENV WORKSPACE=/workspace

ARG CANN_VERSION=place_holder
ARG MAMBA_ENV=place_holder
ARG DEVICE=place_holder
ARG PACKAGE_SUFFIX=_linux-${TARGETARCH}.run \
    CANN_PREFIX="Ascend-cann-"

# 设置mamba缓存目录，后续清理
ENV MAMBA_CACHE_DIR=/tmp/mamba_cache

# 错误处理函数
RUN echo '\n# 错误处理函数\nset -e\nset -x\n\n# 日志函数\nlog_info() {\n    echo "[INFO] $(date +\"%Y-%m-%d %H:%M:%S\") $1"\n}\n\nlog_error() {\n    echo "[ERROR] $(date +\"%Y-%m-%d %H:%M:%S\") $1" >&2\n}\n\n# 错误处理函数\nhandle_error() {\n    log_error "构建失败: $1"\n    log_error "错误发生在: $(caller)"\n    # 清理资源\n    rm -rf /tmp/* /var/tmp/*\n    exit 1\n}\n\n# 设置错误陷阱\ntrap "handle_error \"命令执行失败\"" ERR\n' > /etc/profile.d/error_handling.sh && \
    chmod +x /etc/profile.d/error_handling.sh && \
    source /etc/profile.d/error_handling.sh

# 安装基础依赖并更新系统包
RUN log_info "更新系统包" && \
    apt-get update && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends \n        ca-certificates \n        curl \n        git \n        && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# 创建非root用户
RUN log_info "创建非root用户" && \
    groupadd -r ascend && \
    useradd -r -g ascend -m -d /home/ascend -s /bin/bash ascend && \
    chown -R ascend:ascend /home/ascend

COPY tmp/cann${CANN_VERSION}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/

## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN log_info "获取初始pkgs目录信息" && \
    ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs || handle_error "获取初始pkgs目录信息失败"

# 创建mamba环境并设置shell
RUN log_info "创建mamba环境: ${MAMBA_ENV}" && \
    mamba create -n $MAMBA_ENV python=3.11 -y && \
    mamba clean -a -y || handle_error "创建mamba环境失败"

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-o", "pipefail", "-c"]

### ascend-toolkit安装依赖python环境
RUN log_info "安装ascend-toolkit" && \
    pkg_name="${CANN_PREFIX}toolkit_${CANN_VERSION}${PACKAGE_SUFFIX}" && \
    pkg_file="/tmp/${pkg_name}" && \
    if [ ! -f "$pkg_file" ]; then \
        handle_error "CANN包文件不存在: $pkg_file"; \
    fi && \
    chmod +x "$pkg_file" && \
    echo -e "\n当前安装的CANN包名为: $pkg_file" && \
    "$pkg_file" --install --install-for-all --quiet && \
    rm -f "$pkg_file" || handle_error "安装ascend-toolkit失败"

RUN log_info "安装CANN ops包" && \
    if [ "${DEVICE}" = "a2" ]; then \
        pkg_name="${CANN_PREFIX}910b-ops_${CANN_VERSION}${PACKAGE_SUFFIX}"; \
    else \
        pkg_name="${CANN_PREFIX}A3-ops_${CANN_VERSION}${PACKAGE_SUFFIX}"; \
    fi && \
    pkg_file="/tmp/${pkg_name}" && \
    if [ ! -f "$pkg_file" ]; then \
        handle_error "CANN ops包文件不存在: $pkg_file"; \
    fi && \
    chmod +x "$pkg_file" && \
    echo -e "\n当前安装的CANN包名为: $pkg_file" && \
    "$pkg_file" --install --install-for-all --quiet && \
    rm -f "$pkg_file" || handle_error "安装CANN ops包失败"

RUN log_info "安装CANN nnal包" && \
    pkg_name="${CANN_PREFIX}nnal_${CANN_VERSION}${PACKAGE_SUFFIX}" && \
    pkg_file="/tmp/${pkg_name}" && \
    if [ ! -f "$pkg_file" ]; then \
        handle_error "CANN nnal包文件不存在: $pkg_file"; \
    fi && \
    chmod +x "$pkg_file" && \
    echo -e "\n当前安装的CANN包名为: $pkg_file" && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    "$pkg_file" --install --install-for-all --quiet && \
    rm -f "$pkg_file" || handle_error "安装CANN nnal包失败"

###打个补丁针对atb的set_env.sh
# RUN git clone https://gitcode.com/cann/ascend-transformer-boost.git && \
#     cp ascend-transformer-boost/scripts/set_env.sh /usr/local/Ascend/nnal/atb/

## 当前ascend-toolkit这一层安装包太大了，拆分多层copy，避免占用太多空间,尽量控制每层大小在 3G 以下
## 当前opp整体5.1G,把其拆分多份，分别copy到新的layer
## DEVICE_PLACE_HOLDER 替换为实际的设备类型，为了兼容A2/A3的构建，实际会临时生成tmp.dockerfile
## 可以考虑使用rsync -av进行优化
RUN log_info "拆分CANN包文件" && \
    mv /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/DEVICE_PLACE_HOLDER/ops_legacy /tmp/ops_legacy && \
    mv /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/DEVICE_PLACE_HOLDER /tmp/ops && \
    mv /usr/local/Ascend/cann-${CANN_VERSION}/opp /tmp/ && \
    mv /usr/local/Ascend/cann-${CANN_VERSION}/tools /tmp/ || handle_error "拆分CANN包文件失败"

# 安装Python依赖
ENV REQUIREMENTS_DIR=/tmp/requirements
RUN log_info "创建requirements目录" && \
    mkdir -p ${REQUIREMENTS_DIR} || handle_error "创建requirements目录失败"

COPY requirements/* ${REQUIREMENTS_DIR}/

RUN log_info "安装Python基础依赖" && \
    if [ ! -f "${REQUIREMENTS_DIR}/common.txt" ]; then \
        handle_error "common.txt文件不存在"; \
    fi && \
    uv pip install -r ${REQUIREMENTS_DIR}/common.txt --no-cache-dir && \
    uv cache clean || handle_error "安装Python基础依赖失败"

# 安装torch_npu和mindstudio_jupyter
COPY tmp/torch_npu/. /tmp/
COPY tmp/mindstudio_jupyter/. /tmp/

RUN log_info "安装torch_npu和mindstudio_jupyter" && \
    if [ "$TARGETARCH" = "amd64" ]; then \
        torch_whl=$(ls /tmp/torch_npu-2.9.0*_x86_64.whl 2>/dev/null) && \
        jupyter_whl=$(ls /tmp/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_x86_64.whl 2>/dev/null) && \
        if [ -z "$torch_whl" ]; then \
            handle_error "torch_npu whl文件不存在"; \
        fi && \
        if [ -z "$jupyter_whl" ]; then \
            handle_error "mindstudio_jupyter whl文件不存在"; \
        fi && \
        uv pip install "$torch_whl" --no-cache-dir && \
        uv pip install "$jupyter_whl" --no-cache-dir && \
        if [ -f "${REQUIREMENTS_DIR}/amd64.txt" ]; then \
            uv pip install -r ${REQUIREMENTS_DIR}/amd64.txt --no-cache-dir; \
        else \
            log_info "amd64.txt文件不存在，跳过安装"; \
        fi; \
    fi && \
    if [ "$TARGETARCH" = "arm64" ]; then \
        torch_whl=$(ls /tmp/torch_npu-2.9.0*_aarch64.whl 2>/dev/null) && \
        jupyter_whl=$(ls /tmp/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_aarch64.whl 2>/dev/null) && \
        if [ -z "$torch_whl" ]; then \
            handle_error "torch_npu whl文件不存在"; \
        fi && \
        if [ -z "$jupyter_whl" ]; then \
            handle_error "mindstudio_jupyter whl文件不存在"; \
        fi && \
        uv pip install "$torch_whl" --no-cache-dir && \
        uv pip install "$jupyter_whl" --no-cache-dir; \
    fi && \
    uv cache clean && \
    rm -rf /tmp/torch_npu-*.whl /tmp/mindstudio_insight_jupyterlab-*.whl || handle_error "安装torch_npu和mindstudio_jupyter失败"

# 克隆并安装yunchang和diffusers
RUN log_info "克隆并安装yunchang和diffusers" && \
    mkdir -p $WORKSPACE && cd $WORKSPACE && \
    git clone --depth 1 https://gitcode.com/leland17/yunchang.git && \
    cd yunchang && \
    uv pip install -e . --no-cache-dir && \
    cd .. && \
    git clone --depth 1 https://gitcode.com/GitHub_Trending/di/diffusers.git && \
    cd diffusers && \
    uv pip install -e . --no-cache-dir && \
    cd .. && \
    # 清理git仓库
    rm -rf yunchang/.git diffusers/.git && \
    uv cache clean || handle_error "克隆并安装yunchang和diffusers失败"

### 增量复制对应mamba pkgs的内容到新的layer
RUN log_info "增量复制mamba pkgs" && \
    ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/after_pkgs && \
    add_files=$(comm -13 /tmp/before_pkgs /tmp/after_pkgs | awk '{print $4}') && \
    echo "当前新增的pkgs文件为: ${add_files}" && \
    mkdir -p /pkgs && \
    for file in ${add_files}; do \
        if [ "$file" != "cache" ] && [ "$file" != "." ]; then \
            echo "当前遍历的增量文件：$file"; \
            cp -r "/opt/mamba/pkgs/$file" /pkgs/; \
        fi; \
    done && \
    # 清理临时文件
    rm -rf /tmp/before_pkgs /tmp/after_pkgs /tmp/mamba_cache || handle_error "增量复制mamba pkgs失败"

### runtime的镜像把上述内容均拷贝到新的layer
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等

ENV WORKSPACE=/workspace

ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder \
    MAMBA_ENV=place_holder \
    CANN_VERSION=place_holder \
    DEVICE=place_holder

# 错误处理函数
RUN echo '\n# 错误处理函数\nset -e\nset -x\n\n# 日志函数\nlog_info() {\n    echo "[INFO] $(date +\"%Y-%m-%d %H:%M:%S\") $1"\n}\n\nlog_error() {\n    echo "[ERROR] $(date +\"%Y-%m-%d %H:%M:%S\") $1" >&2\n}\n\n# 错误处理函数\nhandle_error() {\n    log_error "构建失败: $1"\n    log_error "错误发生在: $(caller)"\n    # 清理资源\n    rm -rf /tmp/* /var/tmp/*\n    exit 1\n}\n\n# 设置错误陷阱\ntrap "handle_error \"命令执行失败\"" ERR\n' > /etc/profile.d/error_handling.sh && \
    chmod +x /etc/profile.d/error_handling.sh && \
    source /etc/profile.d/error_handling.sh

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

# 设置环境变量和配置
RUN log_info "设置环境变量和配置" && \
    mkdir -p /usr/local/Ascend /etc/Ascend && \
    echo "Install_Path=/usr/local/Ascend" > /etc/Ascend/ascend_cann_install.info && \
    INFO=Toolkit_InstallPath=/usr/local/Ascend/cann-${CANN_VERSION} && \
    echo ${INFO} >> /etc/Ascend/ascend_cann_install.info && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/ascend-toolkit/set_env.sh' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/nnal/atb/set_env.sh' >> ~/.bashrc && \
    echo 'export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH' >> ~/.bashrc || handle_error "设置环境变量和配置失败"

# 复制CANN相关文件
RUN log_info "复制CANN相关文件" && \
    mkdir -p /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/nnal /etc/Ascend || handle_error "创建CANN目录结构失败"

COPY --from=builder /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/ascend-toolkit
COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=builder /tmp/tools /usr/local/Ascend/cann-${CANN_VERSION}/tools
COPY --from=builder /tmp/opp /usr/local/Ascend/cann-${CANN_VERSION}/opp
COPY --from=builder /tmp/ops /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/DEVICE_PLACE_HOLDER
COPY --from=builder /tmp/ops_legacy /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/DEVICE_PLACE_HOLDER/ops_legacy
COPY --from=builder /usr/local/Ascend/nnal /usr/local/Ascend/nnal
COPY --from=builder /etc/Ascend /etc/Ascend

RUN log_info "创建CANN符号链接" && \
    ln -s /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann || handle_error "创建CANN符号链接失败"

## 间接依赖安装搬动
COPY --from=builder $WORKSPACE $WORKSPACE

# 设置环境变量
RUN log_info "设置ASCEND环境变量" && \
    export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH && \
    export LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:$LD_LIBRARY_PATH && \
    export LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/tools/aml/lib64:${ASCEND_TOOLKIT_HOME}/tools/aml/lib64/plugin:$LD_LIBRARY_PATH && \
    export PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:$PYTHONPATH && \
    export PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:${ASCEND_TOOLKIT_HOME}/tools/ccec_compiler/bin:$PATH && \
    export ASCEND_AICPU_PATH=${ASCEND_TOOLKIT_HOME} && \
    export ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME}/opp && \
    export TOOLCHAIN_HOME=${ASCEND_TOOLKIT_HOME}/toolkit && \
    export ASCEND_HOME_PATH=${ASCEND_TOOLKIT_HOME} && \
    export ATB_HOME_PATH=/usr/local/Ascend/nnal/atb/latest/atb/cxx_abi_0 && \
    export LD_LIBRARY_PATH=${ATB_HOME_PATH}/lib:${ATB_HOME_PATH}/examples:${ATB_HOME_PATH}/tests/atbopstest:${LD_LIBRARY_PATH} && \
    export PATH=${ATB_HOME_PATH}/bin:$PATH && \
    export ATB_STREAM_SYNC_EVERY_KERNEL_ENABLE=0 && \
    export ATB_STREAM_SYNC_EVERY_RUNNER_ENABLE=0 && \
    export ATB_STREAM_SYNC_EVERY_OPERATION_ENABLE=0 && \
    export ATB_OPSRUNNER_SETUP_CACHE_ENABLE=1 && \
    export ATB_OPSRUNNER_KERNEL_CACHE_LOCAL_COUNT=1 && \
    export ATB_OPSRUNNER_KERNEL_CACHE_GLOABL_COUNT=5 && \
    export ATB_WORKSPACE_MEM_ALLOC_ALG_TYPE=1 && \
    export ATB_WORKSPACE_MEM_ALLOC_GLOBAL=1 && \
    export ATB_COMPARE_TILING_EVERY_KERNEL=0 && \
    export ATB_HOST_TILING_BUFFER_BLOCK_NUM=128 && \
    export ATB_DEVICE_TILING_BUFFER_BLOCK_NUM=32 && \
    export ATB_SHARE_MEMORY_NAME_SUFFIX="" && \
    export ATB_MATMUL_SHUFFLE_K_ENABLE=1 && \
    export LCCL_DETERMINISTIC=0 && \
    export LCCL_PARALLEL=0 || handle_error "设置ASCEND环境变量失败"

ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/tools/aml/lib64:${ASCEND_TOOLKIT_HOME}/tools/aml/lib64/plugin:$LD_LIBRARY_PATH \
    PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:$PYTHONPATH \
    PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:${ASCEND_TOOLKIT_HOME}/tools/ccec_compiler/bin:$PATH \
    ASCEND_AICPU_PATH=${ASCEND_TOOLKIT_HOME} \
    ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME}/opp \
    TOOLCHAIN_HOME=${ASCEND_TOOLKIT_HOME}/toolkit \
    ASCEND_HOME_PATH=${ASCEND_TOOLKIT_HOME}

ENV ATB_HOME_PATH=/usr/local/Ascend/nnal/atb/latest/atb/cxx_abi_0
ENV LD_LIBRARY_PATH=${ATB_HOME_PATH}/lib:${ATB_HOME_PATH}/examples:${ATB_HOME_PATH}/tests/atbopstest:${LD_LIBRARY_PATH} \
    PATH=${ATB_HOME_PATH}/bin:$PATH \
    ATB_STREAM_SYNC_EVERY_KERNEL_ENABLE=0 \
    ATB_STREAM_SYNC_EVERY_RUNNER_ENABLE=0 \
    ATB_STREAM_SYNC_EVERY_OPERATION_ENABLE=0 \
    ATB_OPSRUNNER_SETUP_CACHE_ENABLE=1 \
    ATB_OPSRUNNER_KERNEL_CACHE_LOCAL_COUNT=1 \
    ATB_OPSRUNNER_KERNEL_CACHE_GLOABL_COUNT=5 \
    ATB_WORKSPACE_MEM_ALLOC_ALG_TYPE=1 \
    ATB_WORKSPACE_MEM_ALLOC_GLOBAL=1 \
    ATB_COMPARE_TILING_EVERY_KERNEL=0 \
    ATB_HOST_TILING_BUFFER_BLOCK_NUM=128 \
    ATB_DEVICE_TILING_BUFFER_BLOCK_NUM=32 \
    ATB_SHARE_MEMORY_NAME_SUFFIX="" \
    ATB_MATMUL_SHUFFLE_K_ENABLE=1 \
    LCCL_DETERMINISTIC=0 \
    LCCL_PARALLEL=0

### mamba环境相关
COPY --from=builder /root/.conda/environments.txt /root/.conda/environments.txt
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_ENV}

## 归档保存让在容器内可以获取到pip的依赖，以便后续使用
ENV REQUIREMENTS_DIR=/tmp/requirements
COPY requirements/ ${REQUIREMENTS_DIR}/

## npm install的时候依赖python的环境，prebuild-install避免wstunnel的源码安装
COPY tmp/nodejs/node-linux-${TARGETARCH} /usr/share/node-linux-${TARGETARCH}
ENV PATH=$PATH:/usr/share/node-linux-${TARGETARCH}/bin

RUN log_info "安装npm包" && \
    echo "registry=https://mirrors.huaweicloud.com/repository/npm/" > ~/.npmrc && \
    npm install -g prebuild-install --build-from-source=false && \
    npm install -g wstunnel && \
    # 清理npm缓存
    npm cache clean --force || handle_error "安装npm包失败"

### 把当前的pip软件导出存档
RUN log_info "导出pip依赖" && \
    mkdir -p /opt/requirements && \
    /opt/mamba/envs/${MAMBA_ENV}/bin/pip freeze > /opt/requirements/${MAMBA_ENV}.txt && \
    # 清理临时文件
    rm -rf /tmp/* /var/tmp/* ~/.npmrc ~/.bash_history || handle_error "导出pip依赖失败"

# 创建并设置必要的目录权限
RUN log_info "设置目录权限" && \
    mkdir -p /workspace /tmp /var/tmp && \
    chown -R ascend:ascend /workspace /tmp /var/tmp && \
    chmod -R 755 /workspace /tmp /var/tmp

# 构建完成后执行健康检查
RUN log_info "构建完成，执行健康检查" && \
    echo "健康检查: 验证环境配置" && \
    echo "ASCEND_TOOLKIT_HOME: $ASCEND_TOOLKIT_HOME" && \
    echo "ATB_HOME_PATH: $ATB_HOME_PATH" && \
    echo "Python版本: $(python --version)" && \
    echo "构建成功完成！"

# 切换到非root用户
USER ascend

# 设置工作目录
WORKDIR /workspace

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import torch; import torch_npu; print('Environment check passed')" || exit 1