# AGENTS.md

This file governs the `ascend-docker` repository. Follow it for all files under this directory.

## Project Goal

Build reproducible Ascend Docker images for A2, A3, and A5 devices with a layered image chain optimized for cache reuse, small final images, and clear ownership per layer.

The build system is intentionally two-phase and must be evaluated globally, not layer-by-layer in isolation:

1. Host-side software cache preparation: `cache.sh` and the build preflight call `build_system/artifacts/manager.py`, which reads `config/layers/<layer>/download/meta.json` and `build/meta.json`, then downloads binary packages or prebuilds source wheels into normalized `cache/<artifact>/<version>/<TARGETARCH>/...` directories. This phase is where most network access, fragile source builds, and multi-task download acceleration belong. It must skip valid existing files, validate cached wheels/runfiles where possible, and fan out across architectures/devices only when the artifact `cache_reuse` requires it.
2. Docker image construction from the prepared software cache: Dockerfiles consume the prepared cache with `COPY cache/...` paths and use the same artifact version metadata as Docker build args. Image builds should not repeat heavyweight downloads, git clones, or source builds when a reusable artifact can be prepared first. Multi-arch and multi-device builds should maximize reuse of the same prepared artifact versions and the same shared image layers.

The intended optimization direction is: move complex, slow, or network-heavy software acquisition/build work into the cache phase first; keep Docker layers focused on deterministic installation from local cache; reuse architecture-bound artifacts across A2/A3/A5; restrict device-bound artifacts to packages that truly differ by device; and preserve the same version source of truth between cache preparation and image construction. End-to-end build speed and stable multi-device reuse matter more than local simplifications inside one Dockerfile.

Current layer targets:

1. `1-ubuntu`: shared OS/tooling base. Owns Ubuntu 24.04 base packages, rustup stable, Node runtime files, prepared uv/uvx binaries, and the real `start.sh` entrypoint. This layer should remain device-agnostic.
2. `2-python`: shared Python/Miniforge base. Owns the base conda/mamba Python environment, uv/pip configuration, CPU PyTorch package index configuration for NPU descendants, and generic Python bootstrap behavior. This layer should remain device-agnostic.
3. `3-node`: shared agent tooling layer. Owns stable agent CLI/tooling setup such as proxy/tunnel tooling, pm2, Codex/OMX, Claude Code, and OpenCode. It should stay device-agnostic.
4. `4-cuda-torch`: GPU/CUDA side branch. Owns CUDA-specific PyTorch installation only. It is not part of the NPU `npu` target chain and must not leak CUDA package/index decisions into Ascend layers.
5. `5-cann-torch`: shared NPU torch layer. Owns offline CANN toolkit/NNAL `.run` installation from `cache/cann_common/${CANN_VERSION}/${TARGETARCH}/`, CPU PyTorch plus prepared `torch_npu`, MindStudio JupyterLab wheel, common NPU Python dependencies, `torchvision_npu`, yunchang, and diffusers. This is the main shared torch/CANN foundation for later NPU layers and must remain device-agnostic.
6. `6-python-base`: shared general Python dependency baseline. Owns the npu-*.txt grouped package installation (core, media, modeling, data-tools, dev-tools) on top of `cann-torch`. This layer should remain device-agnostic.
7. `7-python-npu`: NPU strong-dependency layer. Owns MindIE, MindSpeed, MindSpeed-MM, vLLM Ascend, SGLang, sgl-kernel-npu, memfabric-zbal, mooncake, and other NPU-framework/inference-engine packages that build on `python-base`.
8. `8-git-source`: shared runtime/validation layer. Owns model validation/runtime repositories, `npu-adapter`, temporary side-by-side package exports such as `transformers==4.57.6` and `numpy==1.26.4`, third-party model assets/tools, msmodelslim, and shared frozen requirement snapshots.
9. `9-ascend-device`: thin device-specific CANN ops layer. Owns only normalized device-bound ops installation from `cache/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run`.
10. `10-ascend-latest`: thin device-specific release patch layer. Owns day-to-day dependency fixes from `config/requirements/10-ascend-latest/latest.txt`, final image metadata, smoke-test packaging, and publishing `ascend-{device}-ubuntu:{tag}` without rebuilding the heavy infer stack.

Keep changes focused on faster builds, smaller images, and maximum Docker layer reuse across devices.

## Hard Requirements

- Do not install CANN through apt in NPU Dockerfiles.
- CANN packages must be prepared under normalized `cache/` artifact directories before Docker build.
- Dockerfiles must install CANN from local `.run` files copied from `cache/cann_common/...` or `cache/cann_device_ops/...`.
- If a required CANN package already exists locally and is non-empty, tools should skip downloading it.
- PyTorch in Ascend/NPU images is the CPU build. Keep the PyTorch CPU index in the uv configuration and do not switch NPU images to CUDA wheels.
- Install `torch_npu` separately from the prepared offline wheel under `cache/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/torch_npu-*.whl`.
- Keep architecture-specific package selection in preparation scripts when possible; Dockerfiles should consume architecture-bound cache directories with valid original wheel filenames.
- Keep architecture conversion centralized in `build_system/artifacts/manager.py`; do not reintroduce scattered `x86_64 -> amd64`, `aarch64 -> arm64`, or Node architecture conditionals.
- Avoid adding new dependencies unless explicitly requested.

## PyTorch And NPU Rules

- `config/requirements/6-python-base/all-layer.txt` owns the PyTorch package pins for NPU images.
- PyTorch packages must resolve from `https://download.pytorch.org/whl/cpu/` for Ascend/NPU images.
- Keep `https://pypi.org/simple` as a fallback index in Python/uv configuration unless there is a concrete reason to remove it.
- `torch`, `torchvision`, and `torchaudio` are CPU wheels in NPU images.
- `torch_npu` is not a replacement for PyTorch. It is installed after CPU PyTorch from the prepared wheel.
- Do not use CUDA PyTorch indexes in `dockerfiles/5-cann-torch.dockerfile`, `dockerfiles/7-python-npu.dockerfile`, `dockerfiles/3-node.dockerfile`, `dockerfiles/8-git-source.dockerfile`, or `dockerfiles/10-ascend-latest.dockerfile`.
- CUDA-specific PyTorch installation belongs only in `dockerfiles/4-cuda-torch.dockerfile`.

## CANN Rules

- CANN offline package names follow:
  - `Ascend-cann-toolkit_<version>_linux-<arch>.run`
  - `Ascend-cann-nnal_<version>_linux-<arch>.run`
  - Device ops package:
    - A2: `Ascend-cann-910b-ops_<version>_linux-<arch>.run`
    - A3: `Ascend-cann-A3-ops_<version>_linux-<arch>.run`
    - A5: `Ascend-cann-950-ops_<version>_linux-<arch>.run`
- `build_system/artifacts/manager.py` is the preferred place for package download, validation, source-wheel prebuilds, and normalized copy paths.
- Dockerfiles should fail fast if the expected local runfile is absent.
- Do not reintroduce `apt-get install ascend-cann-*` or `apt-get download ascend-cann-*` in NPU layers.

## Local Package Cache

- `build_system/artifacts/manager.py` owns local package preparation under `cache/`; `cache.sh` is the operator entry point for warming, listing, or relocating that cache.
- Cache phase should prepare heavyweight or fragile inputs first: CANN runfiles, uv/rustup/Node/Miniforge, CPU PyTorch wheels, `torch_npu`, MindStudio JupyterLab, triton-ascend, and source-built wheels such as onnxruntime-cann, torchvision_npu, torchcodec, yunchang, MindIE/MindSpeed, SGLang, vLLM, vLLM Ascend, and sgl-kernel-npu.
- Treat `config/layers/<layer>/download/meta.json` and `build/meta.json` as the software/version source of truth. Docker build args such as `CANN_VERSION`, `TORCH_VERSION`, `TRITON_ASCEND_VERSION`, and source-wheel versions should be derived from artifact metadata instead of duplicated manually in layer JSON.
- Artifact metadata `cache_reuse` controls fanout: `project_bound` once per project/version, `arch_bound` once per CPU/container architecture, and `device_bound` once per architecture/device. Do not make shared heavy artifacts device-bound without evidence; doing so multiplies work across A2/A3/A5 and breaks the cache-reuse goal.
- During `./build.sh` execution, artifact preparation should operate on the already-deduplicated `(artifact, arch, device)` task set. Do not call a whole layer's prepare list when only one pending artifact is being warmed, because that rechecks/rebuilds unrelated heavy artifacts.
- Use these Dockerfile inputs:
  - `cache/uv/${UV_VERSION}/${TARGETARCH}/` for uv/uvx binaries.
  - `cache/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/torch_npu-*.whl` for torch-npu.
  - `cache/mindstudio_jupyter/${MINDSTUDIO_JUPYTER_VERSION}/${TARGETARCH}/mindstudio_insight_jupyterlab-*.whl` for MindStudio JupyterLab.
  - `cache/triton_ascend/${TRITON_ASCEND_VERSION}/${TARGETARCH}/triton_ascend-*.whl` for triton-ascend.
  - `cache/cann_common/${CANN_VERSION}/${TARGETARCH}/` for shared CANN toolkit/NNAL runfiles.
  - `cache/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run` for device-specific CANN ops.
- Do not put shell architecture branches in Dockerfiles when an architecture-bound cache path can be prepared by `build_system/artifacts/manager.py`.
- For `TARGETARCH`, Dockerfile paths use Docker names: `amd64` and `arm64`.
- For package download URLs and wheel names, use the central mapping helpers in `build_system/artifacts/manager.py` for CPU names such as `x86_64` and `aarch64`.
- If a Dockerfile needs a complex upstream repository, generated wheel, or model/tool archive, first consider declaring it as `download_artifacts` or `source_wheel_artifacts` and consuming it from `cache/`; leave direct `git clone`, `wget`, or heavyweight `uv pip install` in Dockerfiles only when the content is intentionally image-local and cannot be reused as a cache artifact. Any remaining Docker-time network clone for reusable content must carry a `TODO(cache-phase)` comment that names the target artifact directory for later migration.

## Layer Reuse Guidance

- Prefer extracting common content into earlier shared layers before device-specific layers.
- The public `npu` target expands to `1,2,3,5,6,7,8,9,10`. Target `4` is a separate CUDA branch and is intentionally excluded from the NPU chain.
- `device_variant` is the only config marker for layers that fan out per device. Do not add compatibility aliases for old marker names.
- Treat CANN toolkit, CANN nnal, PyTorch CPU wheels, `torch_npu`, and common Python dependencies as shared unless evidence shows a device-specific mutation.
- Keep device-specific content limited to CANN ops packages, SOC-specific build flags, runtime metadata, and layer outputs that necessarily differ by `DEVICE`.
- Layers 3, 5, 6, 7, and 8 are shared across A2/A3/A5. Put reusable torch/framework/CLI/runtime dependencies before the thin device-bound layer.
- Only layer 10 should set `release_image` for the published `ascend-{device}-ubuntu` image; layer 9 is the reusable device ops baseline.
- Avoid copying broad package directories when a normalized file path is enough.
- Avoid rebuilding or reinstalling `config/requirements/6-python-base/all-layer.txt` in later layers unless the behavior is explicitly needed.
- When changing `device_variant` behavior, check the split config files under `config/`, `build_system/planning/dependencies.py`, `build_system/planning/image.py`, and the multi-device tests together.
- Keep `dockerfiles/1-ubuntu.dockerfile` responsible for base system packages, rustup stable, prepared uv binaries, and a real `start.sh` entrypoint. Later NPU layers should not add general apt packages without explicit justification.

## Dependency Notes

- `config/requirements/6-python-base/all-layer.txt` is the shared NPU install manifest and should only include grouped NPU files. Put actual shared package pins in `layer-core.txt`, `layer-media.txt`, `layer-modeling.txt`, `layer-data-tools.txt`, or `layer-dev-tools.txt`.
- Keep one-off build helpers such as `setuptools-scm` and `nanobind` in `config/requirements/6-python-base/layer-dev-tools.txt`; avoid ad hoc installs for these in later Dockerfiles.
- Avoid empty architecture-specific requirements files; use them only when an architecture has real package ownership that cannot be normalized through prepared wheels.
- TorchCodec is installed from the prepared local wheel because arm64 has no matching published wheel for this stack; shared video packages such as `decord2==3.3.0` belong under `config/requirements/6-python-base/layer-media.txt`.
- `config/requirements/7-python-npu/infer.txt` uses `memfabric-zbal==1.1.0`; do not reintroduce `memfabric-hybrid`.
- `triton-ascend` for Python 3.13 is installed from the prepared local cp313 wheel in layer 5, not from the old PyPI pin.

## Build System Map

- `build_system/cli/build.py`: CLI entry point.
- `build_system/execution/runner.py`: pre-download and Docker build execution.
- `build_system/planning/image.py`: image names, build args, base image resolution, Docker command generation.
- `build_system/planning/dependencies.py`: dependency graph and device-specific classification.
- `build_system/artifacts/manager.py`: local package preparation, source-wheel prebuilds, normalization, and artifact metadata loading.
- `config/layers/common.json`, `config/layers/gpu.json`, `config/layers/npu.json`: common/GPU/NPU image chains and build args.
- `config/manifests/devices.json`: NPU device metadata, CANN ops packages, SOC versions, release suffixes, and enabled flags.
- `config/manifests/architecture.json`: shared architecture mapping between Docker `TARGETARCH` names and CPU package names.
- `config/global-config.json`: project_bound artifact defaults and software coordinates; per-layer artifact metadata lives under `config/layers/<index>-<name>/`.
- `config/layers/<layer>/requirements/*.txt`: Python dependency surfaces.
- `dockerfiles/*.dockerfile`: image layer definitions.

## Testing And Verification

For build-system changes, prefer targeted tests first:

```bash
python test/test_build_script.py
python -m py_compile build_system/artifacts/manager.py build_system/execution/runner.py build_system/planning/image.py build_system/cli/build.py
```

If `pytest` is unavailable, use the repository's direct `unittest` style tests instead of adding pytest as an environment dependency.

For Dockerfile behavior changes, add or update tests that inspect the Dockerfile text for important invariants, especially:

- CANN is installed from local runfiles, not apt.
- PyTorch CPU index remains configured for NPU images.
- `torch_npu` is copied from the normalized versioned target-arch wheel path.
- `mindstudio_jupyter`, `triton_ascend`, and uv are copied from normalized target-arch paths.
- Late NPU layers do not install general apt packages unless explicitly justified.
- Architecture mapping remains centralized in `build_system/artifacts/manager.py`.

## Learned Build Recovery Notes: CANN 9.0.0 Multi-Arch NPU Images

These notes capture practical fixes from the recent `CANN_VERSION=9.0.0`, `DOCKER_TAG=v3.7`, `--device a2` multi-node buildx work. Prefer these checks before restarting expensive builds.

### Multi-Node Buildx Operation

- Use the named builder explicitly before long runs: `docker buildx use multi-arch-builder`.
- For combined `linux/amd64` + `linux/arm64` builds, do **not** pass `--arch`; passing a single `--arch` intentionally creates single-arch images.
- Keep BuildKit cache enabled. `DISABLE_DOCKER_BUILD_CACHE=0` should produce docker buildx commands without Docker's `--no-cache`. Do not confuse Python/pip `--no-cache-dir` with Docker/BuildKit `--no-cache`.
- Buildx commands use registry cache by default. Set `ENABLE_REGISTRY_BUILD_CACHE=0` only when debugging cache problems, and use `BUILD_CACHE_REF_PREFIX` only when deliberately moving cache refs.
- Resume from the first missing layer instead of rebuilding the full chain. The build runner skips target images that already contain the expected platforms; use `--force` only when a rebuild is required.
- Before declaring completion, inspect every expected image with `docker buildx imagetools inspect` and require both `linux/amd64` and `linux/arm64`. No active process is not proof of success.
- A missing wrapper `.rc` file beside a build log usually means the run was interrupted; treat that log as partial evidence only.
- In progress reports, summarize phase/action in Chinese rather than pasting raw logs: current layer, architecture, build/export/push phase, latest meaningful error, and whether action is required.

### Registry And Remote ARM Node

- In multi-node buildx, the remote ARM node has its own Docker daemon, auth, proxy, BuildKit state, and network path. Check it directly with `ssh arm` from `builder`.
- A successful shell `curl https://<registry>/v2/` only proves shell reachability; Docker daemon proxy/config can still break pushes.
- If push fails with `proxyconnect ... connect: connection refused`, inspect and fix Docker daemon proxy config on the affected node, then verify with `docker info | grep -i Proxy` and a small non-empty scratch push probe.
- Use a non-empty scratch probe (`COPY probe.txt /probe.txt`); metadata-only scratch images can be rejected by some registries.

### CANN 9.0.0 Installation Rules

- Do not use `apt-get install ascend-cann-*` in NPU Dockerfiles. CANN 9.0.0 deb `postinst` can invoke embedded `.run` installers and hang/fail around EULA/non-interactive configure.
- Use local `.run` files from `cache/cann_common/${CANN_VERSION}/${TARGETARCH}/` and `cache/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/` and install with `bash <runfile> --install --force --nox11 --quiet --install-for-all`.
- Install order matters: toolkit first, then device-bound ops, then NNAL.
- Before installing NNAL, export/source toolkit environment so nested ATB checks pass:
  - `export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest`
  - `export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest`
  - `source /usr/local/Ascend/ascend-toolkit/set_env.sh`
- Map Docker `TARGETARCH` directly to current runfile names used here: `linux-amd64.run` and `linux-arm64.run`. Do not reintroduce stale `x86_64`/`aarch64` assumptions unless package naming changes.
- `set_env.sh` can print unbound-variable style warnings for empty `LD_LIBRARY_PATH`, `PYTHONPATH`, or `CMAKE_PREFIX_PATH`; those are not necessarily fatal if the command continues.

### Python 3.13 Dependency Preflight

- If repeated Docker retries expose dependency blockers one at a time, stop the expensive loop and preflight in the same Python base image with `uv pip install --dry-run` for both platforms: `--python-platform x86_64-manylinux_2_28` and `--python-platform aarch64-manylinux_2_28`.
- Treat `--only-binary :all:` results as a warning queue for packages lacking cp313 wheels, not as an automatic failure; some packages can build from source.
- Known Python 3.13 blockers/fixes encountered:
  - `descript-audiotools==0.7.2` requires `protobuf<3.20` while `streamlit==1.57.0` requires `protobuf>=3.20`; install current audiotools from `git+https://github.com/descriptinc/audiotools` instead of reintroducing the old PyPI pin.
  - `opencompass` is not suitable in this cp313 image path because it pulls packages such as `tree-sitter-languages` whose wheels stop before cp313 and older versions conflict with existing pins. Remove or isolate it, or use a Python <=3.12 environment.
  - `msprof-analyze` can allow old `pandas` versions; pin `pandas==2.3.2` for cp313 wheels on both x86_64 and aarch64.

### Layer 7: `7-python-npu.dockerfile` (MindSpeed/MindIE section)

- MindSpeed-MM `.[evaluate]` can fail on Python 3.13 because upstream pins `pandas==2.0.3`. Patch the cloned `pyproject.toml` to `pandas==2.3.2` before editable install.
- Avoid heredocs inside backslash-continued Docker `RUN` blocks; they can produce Dockerfile parse errors such as `unknown instruction: git`. Prefer `sed -i` or a one-line `python -c`.

### Layer 7: `7-python-npu.dockerfile` (inference engine section)

- Refresh requirements in the layer with `COPY config/requirements/common/* ${REQUIREMENTS_DIR}/` and `COPY config/requirements/7-python-npu/* ${REQUIREMENTS_DIR}/` before installing `infer.txt`; otherwise the layer may use stale `/cache/requirements` inherited from the base image.
- Gate cp313-incompatible wheels in `config/requirements/7-python-npu/infer.txt` when needed. Observed blockers include `triton-ascend==3.2.0`, `memfabric-hybrid`, and `memcache-hybrid`.
- SGLang `outlines-core` may require a modern Rust/Cargo toolchain. Ubuntu 24.04 apt Cargo 1.75 can fail with `feature edition2024 is required`; use rustup stable. If `openssl-sys` fails, add `libssl-dev` along with `pkg-config` and build tools.
- For `sgl-kernel-npu` on CANN 9.0.0, if DeepEP build fails with missing `moe_distribute_comm_ctx.h`, build the repository's DeepEP2 path instead: `bash build.sh -a deepep2`, then `bash build.sh -a kernels`, then install `output/deep_ep*.whl` and `output/sgl_kernel_npu*.whl`.
- For `vllm-ascend` on Python 3.13, avoid build isolation when the base image already contains the intended torch/torch_npu stack:
  - patch cloned `requirements.txt` to skip stale self-pins for `torch`, `torchvision`, `torchaudio`, `torch-npu`, `triton-ascend`, `memfabric_hybrid`, and `memcache_hybrid`;
  - ensure build helpers such as `setuptools-scm`/`nanobind` are available if required;
  - use `uv pip install -e . --no-build-isolation`;
  - if CMake hard-checks an older PyTorch version but the base intentionally has the current CPU PyTorch stack, patch the cloned `CMakeLists.txt` check to allow the intended version and plan runtime validation of custom ops.

### Layer 3/8: `3-node.dockerfile` and `8-git-source.dockerfile`

- If installing `npu-adapter` on Python 3.13 pulls stale `torch==2.9.0` / `torch_npu==2.9.0rc1` pins from its `pyproject.toml`, patch/remove those pins and install with `--no-build-isolation` or `--no-deps` when the base already provides the torch stack.
- On arm64, reinstalling `wstunnel` can trigger optional native addon rebuilds (`utf-8-validate`, `node-gyp-build`) and Node header downloads. After adjusting proxy-agent package versions, run `npm install --omit=optional --ignore-scripts` to avoid fragile optional native rebuilds.

### VM Lifecycle Tool Used For Builder Machines

- The workspace VM tool is under `1-ascend/ascend/tools/vm_manager.py`.
- It is menu-driven and can be called non-interactively:
  - status: `printf '3\n' | /opt/mamba/bin/python3 vm_manager.py`
  - start: `printf '1\n' | /opt/mamba/bin/python3 vm_manager.py`
  - stop: `printf '2\n' | /opt/mamba/bin/python3 vm_manager.py`
- If running through a stripped login/SSH environment, use `/opt/mamba/bin/python3` explicitly so `huaweicloudsdkcore` and `huaweicloudsdkecs` are found.
- After stopping the VM that hosts `builder`, SSH timeout is expected and is valid shutdown evidence. After starting, verify with both VM status (`ACTIVE`) and `ssh builder 'hostname; date'`.

## Change Discipline

- Keep diffs small and reversible.
- Respect existing dirty worktree changes; do not revert unrelated edits.
- Prefer deleting duplication over adding new wrappers.
- Preserve current local package cache conventions under `cache/`.
- Update docs or tests when changing public build behavior.
