# Build Recovery & Troubleshooting Notes

Practical fixes captured from multi-arch (`linux/amd64` + `linux/arm64`) NPU image builds. Consult this guide before restarting expensive builds.

## Multi-Node Buildx Operation

- Select the named builder explicitly before long runs: `docker buildx use multi-arch-builder`.
- For combined `linux/amd64` + `linux/arm64` builds, do **not** pass `--arch`; passing a single `--arch` creates single-arch images.
- Keep BuildKit cache enabled (`DISABLE_DOCKER_BUILD_CACHE=0`). Do not confuse Python/pip `--no-cache-dir` with Docker `--no-cache`.
- Registry cache is controlled by `ENABLE_REGISTRY_BUILD_CACHE` and `BUILD_CACHE_REF_PREFIX`.
- Resume from the first missing layer instead of rebuilding the full chain. The runner skips target images that already contain all expected platforms unless `--force` is passed.
- Before declaring completion, inspect every expected image with `docker buildx imagetools inspect` and verify both `linux/amd64` and `linux/arm64`.
- A missing wrapper `.rc` file beside a build log usually indicates an interrupted run; treat that log as partial evidence only.

## Registry & Remote ARM Node

- The remote ARM node has its own Docker daemon, auth, proxy, BuildKit state, and network path. Check directly with `ssh arm` from the builder host.
- Shell `curl https://<registry>/v2/` only proves shell reachability; Docker daemon proxy config can still break pushes.
- On `proxyconnect ... connect: connection refused`, inspect Docker daemon proxy settings on the affected node, then verify with `docker info | grep -i Proxy` and a small non-empty scratch push probe (`COPY probe.txt /probe.txt`).

## CANN Installation Notes

- Offline `.run` files live under `cache/cann_common/${CANN_VERSION}/${TARGETARCH}/` and `cache/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/` and install with `bash <runfile> --install --force --nox11 --quiet --install-for-all`.
- Historical note (CANN 9.0.0): deb `postinst` invoked embedded `.run` installers and could hang on EULA/non-interactive configure. If using `apt-get install ascend-cann-*` on newer CANN versions, verify non-interactive installation (`DEBIAN_FRONTEND=noninteractive apt-get install -y`) does not block.
- Install order matters: toolkit first, then device-bound ops, then NNAL.
- Before installing NNAL, export/source toolkit environment so nested ATB checks pass:
  - `export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest`
  - `export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest`
  - `source /usr/local/Ascend/ascend-toolkit/set_env.sh`
- `set_env.sh` may print unbound-variable warnings for empty `LD_LIBRARY_PATH`, `PYTHONPATH`, or `CMAKE_PREFIX_PATH`; these are non-fatal if execution continues.

## Python 3.13 Dependency Preflight

- Preflight blockers in the base image with `uv pip install --dry-run` for both `--python-platform x86_64-manylinux_2_28` and `--python-platform aarch64-manylinux_2_28`.
- Treat `--only-binary :all:` failures as a queue of packages needing source builds, not automatic blockers.
- Known cp313 fixes:
  - `descript-audiotools==0.7.2` conflicts with `protobuf>=3.20`; build current audiotools from `git+https://github.com/descriptinc/audiotools`.
  - `opencompass` pulls `tree-sitter-languages` without cp313 wheels; keep out of the cp313 path or isolate in Python `<=3.12`.
  - Pin `pandas==2.3.2` for cp313 wheels on both x86_64 and aarch64 (including MindSpeed-MM `.[evaluate]` and `msprof-analyze`).

## Layer-Specific Notes

- **Layer 3 (`3-node-toolkit.dockerfile`)**: On arm64, after adjusting `wstunnel` proxy-agent versions, run `npm install --omit=optional --ignore-scripts` to avoid fragile optional native addon rebuilds.
- **Layer 7 (`7-ascend-infer-engines.dockerfile`)**:
  - Avoid heredocs inside backslash-continued Docker `RUN` blocks; prefer `sed -i` or `python -c`.
  - SGLang `outlines-core` needs rustup stable (`edition2024`) plus `libssl-dev` / `pkg-config`.
  - For `sgl-kernel-npu` when DeepEP fails on `moe_distribute_comm_ctx.h`, build DeepEP2 (`bash build.sh -a deepep2`, `bash build.sh -a kernels`).
  - For `vllm-ascend` on Python 3.13, patch self-pins for `torch`/`torch_npu`/`triton-ascend`/`memfabric_hybrid` and use `uv pip install -e . --no-build-isolation`.

## Builder VM Lifecycle

- If using the workspace VM helper (`vm_manager.py`), invoke with `/opt/mamba/bin/python3` so `huaweicloudsdkcore` and `huaweicloudsdkecs` are on `sys.path`:
  - status: `printf '3\n' | /opt/mamba/bin/python3 vm_manager.py`
  - start: `printf '1\n' | /opt/mamba/bin/python3 vm_manager.py`
  - stop: `printf '2\n' | /opt/mamba/bin/python3 vm_manager.py`
- After starting, verify both VM status (`ACTIVE`) and `ssh builder 'hostname; date'`.
