# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG MAMBA_ENV=place_holder

ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

ARG MAMBA_INFER=ascend-infer
ARG ASCEND_INFER=$thirdparty_dir/$MAMBA_INFER
## 获取当前pkgs目录下的所有文件信息，后续使用作为增量对比
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/before_pkgs
RUN conda create -n $MAMBA_INFER --clone $MAMBA_ENV
SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

ENV UV_HTTP_TIMEOUT=60

RUN uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_INFER}.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple;

####--------- 安装sglang开始 ----------####
RUN mkdir -p $ASCEND_INFER
RUN uv pip install numpy==1.26.4 && \
    uv pip install triton-ascend==3.2.0
    
RUN cd $ASCEND_INFER && \
    git clone https://gitcode.com/leland17/sglang.git && \
    cd sglang/python && rm -rf pyproject.toml && mv pyproject_npu.toml pyproject.toml && \
    uv pip install -e .[all_npu] --index-url https://mirrors.huaweicloud.com/repository/pypi/simple --exclude ${REQUIREMENTS_DIR}/exclude.txt

RUN mkdir -p /etc/Ascend/ && echo "Install_Path=/usr/local/Ascend" > /etc/Ascend/ascend_cann_install.info && \
echo "Toolkit_InstallPath=/usr/local/Ascend/cann-8.5.0" >> /etc/Ascend/ascend_cann_install.info 
#export LD_LIBRARY_PATH=/usr/local/Ascend/ascend-toolkit/latest/runtime/lib64/stub:$LD_LIBRARY_PATH && \
RUN cd $ASCEND_INFER && \
    git clone https://gitcode.com/leland17/sgl-kernel-npu.git && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    uv pip install numpy==1.26.4 && \
    cd sgl-kernel-npu && \
    sed -i 's#add_compile_options(-hno-unused-parameter -lno-unused-function -Wunused-value -Wcast-align)#add_compile_options( -lno-unused-function -Wunused-value -Wcast-align)#g' CMakeLists.txt && \
    bash build.sh && \ 
    uv pip install output/deep_ep*.whl output/sgl_kernel_npu*.whl --no-cache-dir && \ 
    cd "$(pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && ln -s deep_ep/deep_ep_cpp*.so

## 当前源码安装完成后没有生成sglang的可执行文件，需要手动拷贝
COPY bin/sglang /opt/mamba/envs/$MAMBA_INFER/bin/
RUN chmod +x /opt/mamba/envs/$MAMBA_INFER/bin/sglang
####--------- 安装sglang结束 ----------####

####--------- 安装vllm开始 ----------####
RUN uv pip install vllm==0.14.0 --exclude ${REQUIREMENTS_DIR}/exclude.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

RUN uv pip install -r ${REQUIREMENTS_DIR}/torch.txt  --index-url  https://download.pytorch.org/whl/cpu
### 给当前ascend-torch环境安装通用软件，后续的其他环境均基于此clone出来
RUN uv pip install -r ${REQUIREMENTS_DIR}/common.txt

RUN uv pip install vllm-ascend==0.14.0rc1 --exclude ${REQUIREMENTS_DIR}/exclude.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
####--------- 安装vllm结束 ----------####

###产分当前的envs环境数据（5G），太大了，当前vllm大约1个G，torch大约700M
RUN mv /opt/mamba/envs/${MAMBA_INFER}/lib/python3.11/site-packages/vllm /vllm && \
    mv /opt/mamba/envs/${MAMBA_INFER}/lib/python3.11/site-packages/torch /torch

### 增量复制对应mamba pkgs的内容到新的layer
RUN ls -l /opt/mamba/pkgs/ | awk '{print $6, $7, $8, $9}' | sort > /tmp/after_pkgs && \
    add_files=$(comm -13 /tmp/before_pkgs /tmp/after_pkgs |awk '{print $4}') && \
    echo "当前新增的pkgs文件为: ${add_files}" && \
    for file in ${add_files}; do \
        if [ "$file" != "cache" ] && [ "$file" != "." ]; then \
            echo "当前遍历的增量文件：$file"; \
            cp -r "/opt/mamba/pkgs/$file" /pkgs/; \
        fi; \
    done

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder \
    MAMBA_INFER=ascend-infer \
    thirdparty_dir=/usr/local/Ascend/thirdparty \
    ASCEND_INFER=$thirdparty_dir/$MAMBA_INFER 

COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

## 拷贝ascend-infer三方软件安装包
COPY --from=builder $ASCEND_INFER $ASCEND_INFER
##拷贝mamba的ascend-infer环境
COPY --from=builder ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER} ${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER}
COPY --from=builder /vllm/ /opt/mamba/envs/${MAMBA_INFER}/lib/python3.11/site-packages/vllm/
COPY --from=builder /torch/ /opt/mamba/envs/${MAMBA_INFER}/lib/python3.11/site-packages/torch/
COPY --from=builder /pkgs/ ${MAMBA_INSTALL_PATH}/pkgs/

## 配套测试用例可以运行
RUN cd /usr/local/Ascend && \
    git clone -b dev https://gitcode.com/Ascend-SACT/ascend-test.git
RUN echo "alias run='python /usr/local/Ascend/ascend-test/main.py'" >> ~/.bashrc

### 把当前的pip软件导出存档
RUN mkdir -p /opt/requirements && /opt/mamba/envs/${MAMBA_INFER}/bin/pip freeze > /opt/requirements/${MAMBA_INFER}.txt