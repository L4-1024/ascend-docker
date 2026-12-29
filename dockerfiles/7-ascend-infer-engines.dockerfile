# Layer 7: Ascend-Infer-Engines
# NPU 强依赖层：MindSpeed/MindIE + 推理引擎
# 所有包安装到 mamba base 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH
ARG BUILD_VERSION=place_holder
ARG PYTHON_VERSION=place_holder

ARG thirdparty_dir=/usr/local/Ascend/thirdparty
RUN mkdir -p $thirdparty_dir

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Build-time only (installer stage): bypass pytorch/cpuinfo#457 SIGSEGV on ARM64 64KB-page hosts
ENV OMP_NUM_THREADS=4

# 快照当前 /opt/mamba，用于后续提取增量
RUN cp -al /opt/mamba /opt/mamba-snapshot

# Refresh NPU requirements from current build context.

# --- 通过 BuildKit bind mount 读取 staging + uv 缓存（含设备无关的 workspace 仓库安装） ---
RUN --mount=type=bind,source=stage/${BUILD_VERSION}/7-ascend-infer-engines/${TARGETARCH},target=/tmp/stage,ro \
    --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv \
    (for f in /root/.config/uv/uv.toml /etc/uv/uv.toml; do [ ! -f "$f" ] || sed -i 's|https://pypi.tuna.tsinghua.edu.cn/simple|https://mirrors.ustc.edu.cn/pypi/simple|g' "$f"; done) && \
    /tmp/stage/install/01-mindspeed-training.sh && \
    /tmp/stage/install/02-npu-toolkit-base-deps.sh && \
    /tmp/stage/install/03-mooncake-transfer-engine.sh && \
    /tmp/stage/install/04-memfabric-vllm-ascend.sh && \
    /tmp/stage/install/05-sglang-kernel-extension.sh && \
    /tmp/stage/install/06-mindiesd-profiler-pipcheck.sh && \
    /tmp/stage/install/07-workspace-repos.sh

# 提取增量文件（相比 base image 的 /opt/mamba）
RUN rsync -a --compare-dest=/opt/mamba-snapshot/ /opt/mamba/ /opt/mamba-delta/ && \
    rm -rf /opt/mamba-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}
RUN for f in /root/.config/uv/uv.toml /etc/uv/uv.toml; do [ ! -f "$f" ] || sed -i 's|https://pypi.tuna.tsinghua.edu.cn/simple|https://mirrors.ustc.edu.cn/pypi/simple|g' "$f"; done

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    PYTHON_VERSION=place_holder \
    WORKSPACE=/workspace

# 复制更新后的 mamba base 环境
COPY --from=installer /opt/mamba-delta /opt/mamba
COPY --from=installer /workspace/ascend-sact /workspace/ascend-sact
COPY --from=installer /workspace/thirdparty /workspace/thirdparty

# Mooncake native libraries
COPY --from=installer /usr/local/lib/libmooncake* /usr/local/lib/
COPY --from=installer /usr/local/include/mooncake /usr/local/include/mooncake
RUN rm -f /usr/local/lib/.mooncake-lib-placeholder /usr/local/lib/libmooncake-no-native.so && \
    if ls /usr/local/lib/libmooncake*.so* >/dev/null 2>&1; then ldconfig; fi

## 在 workspace 下保留常用推理软件入口
RUN set -eux; \
    site_packages="/opt/mamba/lib/python${PYTHON_VERSION}/site-packages"; \
    link_site_package() { \
        package_path="${site_packages}/$1"; \
        workspace_path="$2"; \
        if [ ! -e "${package_path}" ]; then \
            echo "WARN: ${package_path} not found, skipping symlink"; \
            return 0; \
        fi; \
        rm -rf "${workspace_path}"; \
        ln -s "${package_path}" "${workspace_path}"; \
        test "$(readlink "${workspace_path}")" = "${package_path}"; \
    }; \
    mkdir -p "${WORKSPACE}" "${WORKSPACE}/sgl-kernel-npu"; \
    link_site_package sglang "${WORKSPACE}/sglang"; \
    link_site_package deep_ep "${WORKSPACE}/sgl-kernel-npu/deep_ep"; \
    link_site_package sgl_kernel_npu "${WORKSPACE}/sgl-kernel-npu/sgl_kernel_npu"; \
    link_site_package mooncake "${WORKSPACE}/mooncake";

COPY config/layers/7-ascend-infer-engines/test/ /opt/smoke-tests/7-ascend-infer-engines/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
