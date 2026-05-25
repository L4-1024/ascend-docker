# 构建完成后可使用以下命令保存镜像，此处仅为示例说明，实际使用需在命令行执行
## 参考 https://github.com/docker/buildx/releases
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG CANN_VERSION=place_holder
ARG DEVICE=place_holder
ARG CANN_OPS_PACKAGE=place_holder

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY tmp/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run /tmp/cann/

RUN set -eux; \
    export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh; \
    ops_run="$(find /tmp/cann -maxdepth 1 -name "${CANN_OPS_PACKAGE}_${CANN_VERSION}_linux-*.run" | head -n 1)"; \
    test -n "${ops_run}"; \
    bash "${ops_run}" --install --force --nox11 --quiet --install-for-all; \
    rm -rf /tmp/cann

# Device ops update more than opp/tools: the installer also refreshes package
# scripts, share/info metadata, arch-specific libraries, and uninstall hooks.
# Move the largest payloads into staging so the final image can reconstruct the
# exact installed tree across several smaller layers.
RUN set -eux; \
    cann_root="/usr/local/Ascend/cann-${CANN_VERSION}"; \
    split_root="/tmp/cann-layer-split"; \
    mkdir -p \
      "${split_root}/opp-rest" \
      "${split_root}/opp-tbe-kernel-device-rest" \
      "${split_root}/opp-tbe-kernel-legacy-a-m" \
      "${split_root}/opp-tbe-kernel-legacy-n-z" \
      "${split_root}/tools"; \
    move_contents() { \
      local src_dir="$1"; \
      local dst_dir="$2"; \
      test -d "${src_dir}" || return 0; \
      mkdir -p "${dst_dir}"; \
      find "${src_dir}" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do \
        mv "${path}" "${dst_dir}/"; \
      done; \
      rmdir "${src_dir}"; \
    }; \
    move_legacy_partition() { \
      local src_dir="$1"; \
      local device_kernel="$2"; \
      test -d "${src_dir}" || return 0; \
      find "${src_dir}" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do \
        local name first bucket dst_dir; \
        name="$(basename "${path}")"; \
        first="$(printf '%s' "${name:0:1}" | tr '[:upper:]' '[:lower:]')"; \
        case "${first}" in \
          [a-m]) bucket="legacy-a-m" ;; \
          *) bucket="legacy-n-z" ;; \
        esac; \
        dst_dir="${split_root}/opp-tbe-kernel-${bucket}/${device_kernel}/ops_legacy"; \
        mkdir -p "${dst_dir}"; \
        mv "${path}" "${dst_dir}/"; \
      done; \
      rmdir "${src_dir}"; \
    }; \
    move_device_kernel_contents() { \
      local src_dir="$1"; \
      local device_kernel; \
      device_kernel="$(basename "${src_dir}")"; \
      move_legacy_partition "${src_dir}/ops_legacy" "${device_kernel}"; \
      move_contents "${src_dir}" "${split_root}/opp-tbe-kernel-device-rest/${device_kernel}"; \
    }; \
    tbe_root="${cann_root}/opp/built-in/op_impl/ai_core/tbe"; \
    kernel_root="${tbe_root}/kernel"; \
    if [ -d "${kernel_root}" ]; then \
      find "${kernel_root}" -mindepth 1 -maxdepth 1 -type d -print0 | while IFS= read -r -d '' device_kernel_dir; do \
        [ -d "${device_kernel_dir}/ops_legacy" ] || continue; \
        move_device_kernel_contents "${device_kernel_dir}"; \
      done; \
    fi; \
    move_contents "${cann_root}/opp" "${split_root}/opp-rest"; \
    move_contents "${cann_root}/tools" "${split_root}/tools"; \
    find "${split_root}" -type d -empty -exec touch "{}/.ascend-docker-empty" \;

ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    CANN_VERSION=place_holder

RUN rm -rf /usr/local/Ascend/cann-${CANN_VERSION}/opp /usr/local/Ascend/cann-${CANN_VERSION}/tools

COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=builder /tmp/cann-layer-split/opp-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/
COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-device-rest/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-legacy-a-m/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-legacy-n-z/ /usr/local/Ascend/cann-${CANN_VERSION}/opp/built-in/op_impl/ai_core/tbe/kernel/
COPY --from=builder /tmp/cann-layer-split/tools/ /usr/local/Ascend/cann-${CANN_VERSION}/tools/
COPY --from=builder /etc/Ascend /etc/Ascend

RUN find /usr/local/Ascend/cann-${CANN_VERSION} -name .ascend-docker-empty -delete

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
