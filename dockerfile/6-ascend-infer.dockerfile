# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} as builder

ARG MAMBA_ENV=place_holder

ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

ARG MAMBA_INFER=ascend-infer
ARG ASCEND_INFER=$thirdparty_dir/$MAMBA_INFER
RUN conda create -n $MAMBA_INFER --clone $MAMBA_ENV
SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

RUN uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_INFER}.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

####--------- 安装sglang开始 ----------####
RUN mkdir -p $ASCEND_INFER
RUN uv pip install numpy==1.26.4 && \
    uv pip install https://sglang-ascend.obs.cn-east-3.myhuaweicloud.com/sglang/triton_ascend/triton_ascend-3.2.0.dev2025112116-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
    
COPY software/sglang-kernel-npu/. /tmp/
RUN cd $ASCEND_INFER && \
    git clone https://gitcode.com/leland17/sgl-kernel-npu.git && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/ascend-toolkit/latest/runtime/lib64/stub:$LD_LIBRARY_PATH && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    uv pip install numpy==1.26.4 && \
    cd sgl-kernel-npu && \
    sed -i 's#add_compile_options(-hno-unused-parameter -lno-unused-function -Wunused-value -Wcast-align)#add_compile_options( -lno-unused-function -Wunused-value -Wcast-align)#g' CMakeLists.txt && \
    # bash build.sh && \   ####### 当前先规避构建，构建有问题，用直接在其他已有环境已经构建好的包
    # uv pip install output/deep_ep*.whl output/sgl_kernel_npu*.whl --no-cache-dir && \ 
    uv pip install /tmp/deep_ep*.whl /tmp/sgl_kernel_npu*.whl --no-cache-dir && \
    cd "$(pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && ln -s deep_ep/deep_ep_cpp*.so
RUN cd $ASCEND_INFER && \
    git clone -b diffusion_npu https://gitcode.com/leland17/sglang_diffusion_ascend.git && \
    cd sglang_diffusion_ascend/python && rm -rf pyproject.toml && mv pyproject_other.toml pyproject.toml && \
    uv pip install -e .[srt_npu] --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
RUN cd $ASCEND_INFER && \
    git clone https://gitcode.com/leland17/yunchang.git && \
    cd yunchang && uv pip uninstall yunchang && \
    uv pip install -e . --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

## 当前源码安装完成后没有生成sglang的可执行文件，需要手动拷贝
COPY software/sglang /opt/mamba/envs/$MAMBA_INFER/bin/ && chmod +x /opt/mamba/envs/$MAMBA_INFER/bin/sglang
####--------- 安装sglang结束 ----------####

####--------- 安装vllm开始 ----------####
COPY software/vllm /tmp/
RUN uv pip install /tmp/vllm*.whl --index-url https://mirrors.huaweicloud.com/repository/pypi/simple

COPY software/vllm-ascend /tmp/
COPY software/torch/* /tmp/
RUN uv pip install /tmp/torch-*.whl && uv pip install /tmp/vllm_ascend*.whl --index-url https://mirrors.huaweicloud.com/repository/pypi/simple --index-strategy unsafe-best-match

### 重置确认pytorch版本为预期的版本
COPY software/torch/* /tmp/
### +cpu的包提前下载后拷贝到容器内安装
RUN uv pip install /tmp/torchaudio*.whl && uv pip install /tmp/torchvision*.whl && uv pip install /tmp/torch_npu*.whl
### 给当前ascend3.11环境安装通用软件，后续的其他环境均基于此clone出来
RUN uv pip install -r ${REQUIREMENTS_DIR}/common.txt --index-url https://mirrors.huaweicloud.com/repository/pypi/simple
RUN uv pip uninstall -r ${REQUIREMENTS_DIR}/uninstall.txt
####--------- 安装vllm结束 ----------####


###产分当前的envs环境数据（5G），太大了，当前vllm大约1个G，torch大约700M
RUN mv /opt/mamba/envs/${MAMBA_INFER}/lib/python3.11/site-packages/vllm /vllm && \
    mv /opt/mamba/envs/${MAMBA_INFER}/lib/python3.11/site-packages/torch /torch

### 增量复制对应mamba pkgs的内容到新的layer
RUN mkdir -p /pkgs && \
    pkgs_time=$(ls -l /opt/mamba | grep pkgs | awk '{print $6, $7, $8}') && \
    for file in $(ls -l /opt/mamba/pkgs | grep "$pkgs_time" | awk '{print $9}'); do \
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

RUN echo $DEST_DESCRIPTION | sed 's/@/\n/g' > /opt/install.info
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
RUN cd /opt/ && \
    git clone https://gitcode.com/leland17/ascend-test.git