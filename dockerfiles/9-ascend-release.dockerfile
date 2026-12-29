# Layer 9: Ascend-Release
# 薄发布层：latest.txt 补丁 + pip freeze + smoke 工具 + 最终镜像元数据
# （设备无关的 workspace 仓库安装已前置至 Layer 7，三卡共享）
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG DEVICE=place_holder
ARG BUILD_VERSION=place_holder
ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

SHELL ["/bin/bash", "-c"]

# 通过 BuildKit bind mount 读取 staging 并应用 latest.txt 补丁 + 生成 pip freeze
ENV ASCEND_IMAGE_DEVICE="${DEVICE}"
RUN --mount=type=bind,source=stage/${BUILD_VERSION}/9-ascend-release/${DEVICE}/${TARGETARCH},target=/tmp/stage,ro \
    --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv \
    OMP_NUM_THREADS=4 DEVICE="${DEVICE}" TARGETARCH="${TARGETARCH}" /tmp/stage/install/install.sh

# 安装 smoke test 工具
COPY config/layers/common/test/ascend_container_smoke.py /opt/smoke-tests/ascend_container_smoke.py
RUN ln -sf /opt/smoke-tests/ascend_container_smoke.py /usr/local/bin/smoke

# 增量兜底：确保登录/非登录 shell、SSH 及 ma-user 均默认解析到 /opt/mamba/bin/python，并修复 myenv.sh 中未展开的 TARGETARCH
RUN printf 'export MAMBA_INSTALL_PATH=/opt/mamba\nexport PATH="/opt/mamba/bin:${PATH}"\n' > /etc/profile.d/mamba.sh && \
    chmod 644 /etc/profile.d/mamba.sh && \
    if [ -f /etc/environment ] && ! grep -q '/opt/mamba/bin' /etc/environment; then \
      sed -i 's|^PATH="|PATH="/opt/mamba/bin:|' /etc/environment; \
    fi && \
    for bin in python python3 pip pip3 conda mamba; do \
      if [ -x "/opt/mamba/bin/${bin}" ]; then \
        ln -sf "/opt/mamba/bin/${bin}" "/usr/local/bin/${bin}"; \
      fi; \
    done && \
    if [ -f /etc/profile.d/myenv.sh ] && grep -q '\${TARGETARCH}' /etc/profile.d/myenv.sh; then \
      sed -i "s|\\\${TARGETARCH}|${TARGETARCH}|g" /etc/profile.d/myenv.sh; \
    fi

# 确保 yq 在系统默认 PATH (/usr/bin 或 /usr/local/bin) 中可用，避免增量构建或非 mamba shell 缺失 yq
RUN if [ ! -x /usr/bin/yq ] && [ -x /opt/mamba/bin/yq ]; then \
      ln -sf /opt/mamba/bin/yq /usr/local/bin/yq; \
    fi && \
    for bin in rustc cargo; do \
      if [ -x "/usr/share/rust/bin/${bin}" ]; then \
        ln -sf "/usr/share/rust/bin/${bin}" "/usr/local/bin/${bin}"; \
      fi; \
    done

# 镜像元信息
RUN mkdir -p /etc/Ascend
COPY cache/ascend_install/${DEVICE}/${TARGETARCH}/ascend_install.md /opt/ascend_install.md

# 为 ma-user 配置 CANN 环境自动加载（CANN 已在下游层安装完毕）
RUN echo "source /usr/local/Ascend/ascend-toolkit/set_env.sh" >> /home/ma-user/.bashrc && \
    echo "source /usr/local/Ascend/ascend-toolkit/latest/share/info/ascendnpu-ir/bin/set_env.sh" >> /home/ma-user/.bashrc && \
    echo "source /usr/local/Ascend/nnal/atb/set_env.sh" >> /home/ma-user/.bashrc

COPY config/layers/9-ascend-release/test/ /opt/smoke-tests/9-ascend-release/
COPY config/layers/9-ascend-release/manifest.json /opt/smoke-tests/9-ascend-release/manifest.json
COPY scripts/verify_image.py /opt/smoke-tests/verify_image.py
RUN chmod +x /opt/smoke-tests/verify_image.py && ln -sf /opt/smoke-tests/verify_image.py /usr/local/bin/verify-ascend-image

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
