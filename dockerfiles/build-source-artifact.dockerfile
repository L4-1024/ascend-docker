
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
ARG INSTALL_CANN=1
ARG PACKAGE_SUFFIX=_linux-${TARGETARCH}.run
ARG CANN_PREFIX=Ascend-cann-

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV WORKSPACE=/workspace
ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=${MAMBA_INSTALL_PATH}/bin:${PATH}

RUN --mount=type=bind,source=tmp,target=/host_tmp \
    if ! command -v uv >/dev/null 2>&1; then \
      test -x /host_tmp/uv/${TARGETARCH}/uv; \
      cp /host_tmp/uv/${TARGETARCH}/uv /usr/local/bin/uv; \
      if [ -x /host_tmp/uv/${TARGETARCH}/uvx ]; then cp /host_tmp/uv/${TARGETARCH}/uvx /usr/local/bin/uvx; fi; \
    fi

RUN if ! mamba env list | awk '{print $1}' | grep -qx "${MAMBA_ENV}"; then \
      mamba create -n ${MAMBA_ENV} --clone base -y; \
    fi && \
    mamba run -n ${MAMBA_ENV} python -c "import sys; assert sys.version_info[:2] == tuple(map(int, '${PYTHON_VERSION}'.split('.')[:2]))" && \
    mamba clean -a -y

RUN --mount=type=bind,source=tmp,target=/host_tmp \
    mamba run -n "${MAMBA_ENV}" /bin/bash -o pipefail -c 'set -eux; \
    if [ "${INSTALL_CANN}" = "1" ]; then \
      cd /host_tmp/cann${CANN_VERSION}; \
      install_run() { \
        local run_path="$1"; \
        test -f "$run_path"; \
        bash "$run_path" --install --force --nox11 --quiet --install-for-all; \
      }; \
      install_run "Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"; \
      export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
      export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
      source /usr/local/Ascend/ascend-toolkit/set_env.sh; \
      install_run "Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"; \
    fi'

RUN --mount=type=bind,source=tmp,target=/host_tmp \
    mamba run -n "${MAMBA_ENV}" /bin/bash -o pipefail -c 'if [ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ]; then source /usr/local/Ascend/ascend-toolkit/set_env.sh; fi && \
    mkdir -p /out ${WORKSPACE} && \
    if [ "${SOURCE_ARTIFACT}" = "onnxruntime_cann" ]; then \
      uv pip install /host_tmp/pypi/${TARGETARCH}/numpy-*.whl --no-cache-dir && \
      cd ${WORKSPACE} && \
      git config --global http.version HTTP/1.1 && \
      for i in 1 2 3 4 5; do git clone --depth 1 -b v1.24.4 https://gitcode.com/gh_mirrors/on/onnxruntime.git && break || { rm -rf onnxruntime; echo onnxruntime clone retry $i; sleep $((i*10)); }; done && \
      test -d onnxruntime/.git && \
      cd onnxruntime && \
      ./build.sh --config Release --build_shared_lib --parallel --use_cann --build_wheel --allow_running_as_root --skip_tests && \
      cp build/Linux/Release/dist/onnxruntime_cann-*.whl /out/ && \
      cp build/Linux/Release/dist/onnxruntime_cann-*.whl /out/onnxruntime_cann.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "torchvision_npu" ]; then \
      uv pip install torch==${TORCH_VERSION} torchvision==0.25.0 /host_tmp/torch_npu/${TARGETARCH}/torch_npu.whl --no-cache-dir && \
      cd ${WORKSPACE} && \
      git clone https://gitcode.com/Ascend/vision.git && \
      cd vision && \
      python setup.py bdist_wheel && \
      cp dist/torchvision_npu*.whl /out/ && \
      cp dist/torchvision_npu*.whl /out/torchvision_npu.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "torchcodec" ]; then \
      cd ${WORKSPACE} && \
      if [ "${TARGETARCH}" = "arm64" ]; then \
        python -m pip wheel --no-deps -w /out git+https://gitcode.com/gh_mirrors/to/torchcodec.git@v0.10.0; \
      else \
        python -m pip wheel --no-deps -w /out torchcodec==0.10.0; \
      fi && \
      cp /out/torchcodec-*.whl /out/torchcodec.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "mindie_sd" ]; then \
      cd ${WORKSPACE} && \
      git clone -b ${MINDIE_VERSION} https://gitcode.com/Ascend/MindIE-SD.git && \
      cd MindIE-SD && \
      python setup.py bdist_wheel && \
      cp dist/mindiesd-*.whl /out/ && \
      cp dist/mindiesd-*.whl /out/mindiesd.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "sgl_kernel_npu" ]; then \
      cd ${WORKSPACE} && \
      git clone https://gitcode.com/leland17/sgl-kernel-npu.git && \
      source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
      cd sgl-kernel-npu && \
      sed -i "s#add_compile_options(-hno-unused-parameter -lno-unused-function -Wunused-value -Wcast-align)#add_compile_options( -lno-unused-function -Wunused-value -Wcast-align)#g" CMakeLists.txt && \
      bash build.sh -a deepep2 && \
      bash build.sh -a kernels && \
      cp output/deep_ep*.whl /out/ && \
      cp output/sgl_kernel_npu*.whl /out/ && \
      cp output/deep_ep*.whl /out/deep_ep.whl && \
      cp output/sgl_kernel_npu*.whl /out/sgl_kernel_npu.whl; \
    else \
      echo "Unsupported SOURCE_ARTIFACT=${SOURCE_ARTIFACT}" >&2; \
      exit 1; \
    fi'

FROM scratch AS output
COPY --from=builder /out/ /
