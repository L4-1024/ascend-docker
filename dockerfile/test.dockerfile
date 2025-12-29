# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
    
FROM local/py311-ubuntu24.04:v1.0

SHELL ["conda","run","-n","ascend311","/bin/bash", "-c"]

ENV PYTHON_VERSION=3.11

RUN mkdir -p /usr/local/Ascend && script -q -c "bash -c 'cd /usr/local/Ascend && \
    git clone https://gitcode.com/Ascend/MindSpeed-MM.git && cd ./MindSpeed-MM && \
    git clone --depth 1 --branch core_v0.12.1 https://gitcode.com/GitHub_Trending/me/Megatron-LM.git && cp -r ./Megatron-LM/megatron ./ && rm -rf Megatron-LM && \
    git clone https://gitcode.com/Ascend/MindSpeed.git && \
    git clone --depth 1 --branch master https://gitcode.com/Ascend/apex.git'" /dev/null

COPY software/constraints.txt /tmp/constraints.txt
####--------- 安装MindSpeed-MM开始 ----------####
# 克隆并安装训练MindSpeed-MM Master版本及其配套
RUN --mount=type=cache,target=/root/.cache/pip \
    script -q -c "bash -c 'cd /usr/local/Ascend/MindSpeed-MM && \
    cd MindSpeed && pip install -r requirements.txt && pip3 install -c /tmp/constraints.txt -e . && cd .. && \   ### 安装MindSpeed依赖 \
    cd apex && bash scripts/build.sh --python=${PYTHON_VERSION} && pip3 install --upgrade apex/dist/apex-0.1+ascend-*.whl && \  ## 源码安装apex \
    pip3 install -c /tmp/constraints.txt -e .[evaluate] && \   ### 安装MindSpeed-MM依赖 \
    pip3 cache purge'" /dev/null