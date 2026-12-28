# Layer 6: Infer-Deps
# 共享通用 Python 依赖层
# 所有包安装到 mamba base 环境
# 参考 https://github.com/Ascend-SACT/ascend-docker

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS installer

ARG TARGETARCH BUILD_VERSION

# 快照当前 /opt/mamba，用于后续提取增量
RUN cp -al /opt/mamba /opt/mamba-snapshot

# --- 通过 BuildKit bind mount 读取 staging + uv 缓存 ---
RUN --mount=type=bind,source=stage/${BUILD_VERSION}/6-infer-deps/${TARGETARCH},target=/tmp/stage,ro \
    --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv \
    (for f in /root/.config/uv/uv.toml /etc/uv/uv.toml; do [ ! -f "$f" ] || sed -i 's|https://pypi.tuna.tsinghua.edu.cn/simple|https://mirrors.ustc.edu.cn/pypi/simple|g' "$f"; done) && \
    /tmp/stage/install/install_vllm.sh && \
    /tmp/stage/install/install_common_deps.sh && \
    /tmp/stage/install/install_alt_versions.sh

# 提取增量文件（相比 base image 的 /opt/mamba）
RUN rsync -a --compare-dest=/opt/mamba-snapshot/ /opt/mamba/ /opt/mamba-delta/ && \
    rm -rf /opt/mamba-snapshot

### runtime 镜像
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    PYTHON_VERSION=place_holder \
    WORKSPACE=/workspace

# 复制更新后的 mamba base 环境
COPY --from=installer /opt/mamba-delta /opt/mamba
COPY --from=installer /opt/pip/alt-versions /opt/pip/alt-versions

# 在 workspace 下保留常用推理软件入口
RUN set -eux; \
    for f in /root/.config/uv/uv.toml /etc/uv/uv.toml; do [ ! -f "$f" ] || sed -i 's|https://pypi.tuna.tsinghua.edu.cn/simple|https://mirrors.ustc.edu.cn/pypi/simple|g' "$f"; done; \
    site_packages="/opt/mamba/lib/python${PYTHON_VERSION}/site-packages"; \
    link_site_package() { \
        package_path="${site_packages}/$1"; \
        workspace_path="$2"; \
        test -e "${package_path}"; \
        rm -rf "${workspace_path}"; \
        ln -s "${package_path}" "${workspace_path}"; \
        test "$(readlink "${workspace_path}")" = "${package_path}"; \
    }; \
    mkdir -p "${WORKSPACE}"; \
    link_site_package vllm "${WORKSPACE}/vllm"; \
    link_site_package vllm_omni "${WORKSPACE}/vllm_omni"

COPY config/layers/6-infer-deps/test/ /opt/smoke-tests/6-infer-deps/

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
