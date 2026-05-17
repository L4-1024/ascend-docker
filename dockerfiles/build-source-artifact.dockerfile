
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

RUN command -v uv >/dev/null && \
    command -v mamba >/dev/null && \
    if ! mamba env list | awk '{print $1}' | grep -qx "${MAMBA_ENV}"; then \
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

RUN if [ "${SOURCE_ARTIFACT}" = "torchcodec" ] && [ "${TARGETARCH}" = "arm64" ]; then \
      apt-get update && \
      apt-get install -y --no-install-recommends \
        pkg-config \
        libavdevice-dev \
        libavfilter-dev \
        libavformat-dev \
        libavcodec-dev \
        libavutil-dev \
        libswresample-dev \
        libswscale-dev && \
      rm -rf /var/lib/apt/lists/*; \
    elif [ "${SOURCE_ARTIFACT}" = "mindie_sd" ]; then \
      apt-get update && \
      apt-get install -y --no-install-recommends liblzo2-2 && \
      rm -rf /var/lib/apt/lists/*; \
    fi

RUN --mount=type=bind,source=tmp,target=/host_tmp \
    mamba run -n "${MAMBA_ENV}" /bin/bash -o pipefail -c 'if [ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ]; then source /usr/local/Ascend/ascend-toolkit/set_env.sh; fi && \
    if [ -f /usr/local/Ascend/nnal/atb/set_env.sh ]; then source /usr/local/Ascend/nnal/atb/set_env.sh; fi && \
    if [ -f /usr/local/Ascend/nnal/asdsip/set_env.sh ]; then source /usr/local/Ascend/nnal/asdsip/set_env.sh; fi && \
    if [ "${TARGETARCH}" = "amd64" ]; then cann_arch_dir=x86_64-linux; else cann_arch_dir=aarch64-linux; fi && \
    export LD_LIBRARY_PATH=/opt/mamba/envs/${MAMBA_ENV}/lib:/usr/local/Ascend/cann-${CANN_VERSION}/${cann_arch_dir}/lib64:${LD_LIBRARY_PATH:-} && \
    mkdir -p /out ${WORKSPACE} && \
    if [ "${SOURCE_ARTIFACT}" = "onnxruntime_cann" ]; then \
      cd ${WORKSPACE} && \
      uv pip install /host_tmp/pypi/${TARGETARCH}/numpy-*.whl --no-cache-dir && \
      cd ${WORKSPACE} && \
      git clone --depth 1 -b v1.24.4 https://gitcode.com/gh_mirrors/on/onnxruntime.git && \
      cd onnxruntime && \
      ./build.sh --config Release --build_shared_lib --parallel --use_cann --build_wheel --allow_running_as_root --skip_tests --cmake_extra_defines onnxruntime_BUILD_UNIT_TESTS=OFF onnxruntime_BUILD_BENCHMARKS=OFF Python_NumPy_INCLUDE_DIR=$(python -c "import numpy; print(numpy.get_include())") && \
      cp build/Linux/Release/dist/onnxruntime_cann-*.whl /out/ && \
      cp build/Linux/Release/dist/onnxruntime_cann-*.whl /out/onnxruntime_cann.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "torchvision_npu" ]; then \
      torch_npu_wheel=; \
      if [ "${TARGETARCH}" = "amd64" ]; then torch_npu_suffix=x86_64; else torch_npu_suffix=aarch64; fi && \
      for candidate in /host_tmp/torch_npu/${TARGETARCH}/torch_npu-*${torch_npu_suffix}.whl /host_tmp/torch_npu/torch_npu-*${torch_npu_suffix}.whl; do if [ -f "${candidate}" ]; then torch_npu_wheel="${candidate}"; break; fi; done && \
      test -n "${torch_npu_wheel}" && \
      uv pip install torch==${TORCH_VERSION} torchvision==0.25.0 PyYAML "${torch_npu_wheel}" --no-cache-dir && \
      cd ${WORKSPACE} && \
      git clone https://gitcode.com/Ascend/vision.git && \
      cd vision && \
      cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${cann_arch_dir}/lib64 && \
      if [ ! -e "${cann_lib_dir}/libhccl.so" ] && [ -e "${cann_lib_dir}/libhcomm.so" ]; then ln -s libhcomm.so "${cann_lib_dir}/libhccl.so"; fi && \
      TORCH_DEVICE_BACKEND_AUTOLOAD=0 python setup.py bdist_wheel && \
      cp dist/torchvision_npu*.whl /out/ && \
      cp dist/torchvision_npu*.whl /out/torchvision_npu.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "torchcodec" ]; then \
      cd ${WORKSPACE} && \
      export I_CONFIRM_THIS_IS_NOT_A_LICENSE_VIOLATION=1 && \
      if [ "${TARGETARCH}" = "arm64" ]; then \
        uv pip install torch==${TORCH_VERSION} pybind11 --no-cache-dir && \
        export CMAKE_PREFIX_PATH=$(python -c "import pybind11, pathlib; print(pathlib.Path(pybind11.__file__).resolve().parents[1])"):${CMAKE_PREFIX_PATH:-} && \
        python -m pip wheel --no-build-isolation --no-deps -w /out git+https://gitcode.com/gh_mirrors/to/torchcodec.git@v0.10.0; \
      else \
        python -m pip wheel --no-deps -w /out torchcodec==0.10.0; \
      fi && \
      cp /out/torchcodec-*.whl /out/torchcodec.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "yunchang" ]; then \
      cd ${WORKSPACE} && \
      git clone --depth 1 https://gitcode.com/leland17/yunchang.git && \
      cd yunchang && \
      python -m pip wheel --no-deps -w /out . && \
      cp /out/yunchang-*.whl /out/yunchang.whl; \
    elif [ "${SOURCE_ARTIFACT}" = "mindie_sd" ]; then \
      cd ${WORKSPACE} && \
      cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${cann_arch_dir}/lib64 && \
      if [ ! -e "${cann_lib_dir}/libopapi.so" ] && [ -e "${cann_lib_dir}/libopapi_oam.so" ]; then ln -s libopapi_oam.so "${cann_lib_dir}/libopapi.so"; fi && \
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
