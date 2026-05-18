
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG SOURCE_ARTIFACT=place_holder
ARG CANN_VERSION=place_holder
ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=ascend-torch
ARG TORCH_VERSION=place_holder
ARG MINDIE_VERSION=place_holder
ARG DEVICE=place_holder
ARG SOURCE_ARTIFACT_VERSION=place_holder
ARG SOURCE_ARTIFACT_SCRIPT=place_holder
ARG SOURCE_REPO=place_holder
ARG SOURCE_REF=
ARG SOURCE_DEPTH=

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV WORKSPACE=/workspace
ENV SOURCE_DIR=/workspace/source
ENV OUT_DIR=/out
ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=${MAMBA_INSTALL_PATH}/bin:${PATH}

RUN command -v uv >/dev/null && \
    command -v mamba >/dev/null && \
    if ! mamba env list | awk '{print $1}' | grep -qx "${MAMBA_ENV}"; then \
      mamba create -n ${MAMBA_ENV} --clone base -y; \
    fi && \
    mamba run -n ${MAMBA_ENV} python -c "import sys; assert sys.version_info[:2] == tuple(map(int, '${PYTHON_VERSION}'.split('.')[:2]))" && \
    mamba clean -a -y

COPY config/artifacts/${SOURCE_ARTIFACT_SCRIPT} /usr/local/bin/build-source-artifact.sh
RUN chmod +x /usr/local/bin/build-source-artifact.sh
COPY requirements/* /tmp/requirements/

RUN --mount=type=bind,from=artifact_cache,source=.,target=/host_tmp \
    mamba run -n "${MAMBA_ENV}" /bin/bash -o pipefail -c 'if [ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ]; then source /usr/local/Ascend/ascend-toolkit/set_env.sh; fi && \
    if [ -f /usr/local/Ascend/nnal/atb/set_env.sh ]; then source /usr/local/Ascend/nnal/atb/set_env.sh; fi && \
    if [ -f /usr/local/Ascend/nnal/asdsip/set_env.sh ]; then source /usr/local/Ascend/nnal/asdsip/set_env.sh; fi && \
    if [ "${TARGETARCH}" = "amd64" ]; then export CANN_ARCH_DIR=x86_64-linux; else export CANN_ARCH_DIR=aarch64-linux; fi && \
    export LD_LIBRARY_PATH=/opt/mamba/envs/${MAMBA_ENV}/lib:/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64:${LD_LIBRARY_PATH:-} && \
    mkdir -p "${OUT_DIR}" "${WORKSPACE}" && \
    rm -rf "${SOURCE_DIR}" && \
    clone_args=(); \
    if [ -n "${SOURCE_DEPTH}" ]; then clone_args+=(--depth "${SOURCE_DEPTH}"); fi; \
    if [ -n "${SOURCE_REF}" ]; then clone_args+=(-b "${SOURCE_REF}"); fi; \
    git clone "${clone_args[@]}" "${SOURCE_REPO}" "${SOURCE_DIR}" && \
    export SOURCE_ARTIFACT_VERSION="${SOURCE_ARTIFACT_VERSION}" SOURCE_DIR="${SOURCE_DIR}" OUT_DIR="${OUT_DIR}" && \
    /usr/local/bin/build-source-artifact.sh'

FROM scratch AS output
COPY --from=builder /out/ /
