# AGENTS.md

Governs the `ascend-docker` repository. Read this contract first before editing files or running builds.

## 1. Quick Task-to-File Router

| Task | Authoritative Files |
| :--- | :--- |
| Bump global release tag (`GLOBAL_TAG`) | `config/global-config.json`, `config/layers/9-ascend-release/manifest.json`, `supported-image.md`, `README.md`, `docs/selector/index.html` |
| Change software/wheel versions | `config/layers/<layer>/software.json`, `download/meta.json`, `build/meta.json` (single source of truth) |
| Add/update Layer 9 hotfix wheels or custom ops | `config/layers/9-ascend-release/manifest.json`, `scripts/prepare_layer9.sh`, `scripts/verify_image.py` |
| Modify layer chain, base refs, or `device_variant` | `config/layers/layers-{common,gpu,npu}.json`, `build_system/planning/{dependencies,image}.py` |
| Change device metadata (A2/A3/A5) or arch mapping | `config/manifests/{devices,architecture}.json`, `build_system/artifacts/paths.py` |
| Modify Dockerfiles or install/build scripts | `dockerfiles/<N>-*.dockerfile`, `config/layers/<layer>/{install,build,download}/` |
| Modify cache, staging, or build execution | `build_system/artifacts/`, `build_system/stage/preparer.py`, `build_system/execution/runner.py` |
| Inspect latest build outcome / failure logs | `logs/build-report-latest.json`, `logs/{cache,stage}/`, `logs/*.log` |

## 2. One-Command Verification (Run Before Finishing)

```bash
# Full fast static + unit + schema + dry-run check (~1s, zero network)
./scripts/agent_check.sh

# Machine-readable JSON output for agents
./scripts/agent_check.sh --json

# Inspect exact build plan without executing Docker
./build.sh --dry-run --device a2 npu
```

## 3. Architecture: Three-Phase, 9-Layer Chain

Evaluate changes globally across all three phases:

1. **Cache (`cache.sh` -> `build_system/artifacts/`)**: Host-side binary downloads & source-wheel builds (`config/forge/build.dockerfile`) into `cache/<artifact>/<version>/<TARGETARCH>/...`. Fanout is controlled by `cache_reuse` (`project_bound`, `arch_bound`, `device_bound`).
2. **Stage (`stage.sh` -> `build_system/stage/preparer.py`)**: Hardlinks cached packages and copies install/requirements/manifest assets into `stage/${BUILD_VERSION}/<layer>/<TARGETARCH>/` (or `/<DEVICE>/<TARGETARCH>/` for device variants).
3. **Build (`build.sh` -> `build_system/cli/build.py`)**: Docker Buildx builds layers consuming staged inputs via `RUN --mount=type=bind,source=stage/...,target=/tmp/stage,ro` and extracts deltas (`cp -al` + `rsync --compare-dest`) for slim images.

| Layer | Scope | Ownership |
| :--- | :--- | :--- |
| `1-ubuntu` | Shared | Ubuntu 24.04 base, rustup, Node, uv/uvx, `start.sh` entrypoint, SSH/ma-user setup |
| `2-python-runtime` | Shared | Miniforge/mamba base, Python 3.13, uv/pip CPU PyTorch index config |
| `3-node-toolkit` | Shared | Agent CLIs & tunneling (`wstunnel`, `pm2`, Codex, Claude Code, OpenCode) |
| `4-nvidia-cuda-torch` | GPU only | CUDA toolkit + CUDA PyTorch (excluded from `npu` target) |
| `5-ascend-cann-torch` | Shared NPU | CANN toolkit + NNAL, CPU PyTorch + `torch_npu` |
| `6-infer-deps` | Shared NPU | vLLM, vLLM-Omni, torchcodec, yunchang, audiotools, grouped requirements, alt versions |
| `7-ascend-infer-engines` | Shared NPU | MindSpeed/MM, MindIE-SD, SGLang, sgl-kernel-npu, memfabric-zbal, mooncake, triton-ascend |
| `8-ascend-device` | Per-device (`a2`/`a3`/`a5`) | Device-specific CANN ops (`split_cann_layers.sh`) + device-specific `vllm-ascend` |
| `9-ascend-release` | Per-device (`release_image`) | Declarative `manifest.json` patches/custom ops, `verify_image.py` CPU gate, `ascend-{device}-ubuntu:{tag}` |

## 4. Hard Invariants (Test-Enforced)

- **CPU PyTorch only in NPU layers**: NPU images use `https://download.pytorch.org/whl/cpu/` for `torch`/`torchvision`/`torchaudio`; never leak CUDA PyTorch indexes (`download.pytorch.org/whl/cu*`) outside Layer 4.
- **`torch_npu` offline wheel**: Install `torch_npu` separately from the prepared arch-bound wheel under `cache/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/`.
- **Centralized arch mapping**: Keep `x86_64 <-> amd64` and `aarch64 <-> arm64` conversion in `build_system/artifacts/paths.py` / `manager.py`; avoid ad hoc arch branches in Dockerfiles.
- **Fail-fast staging & verification**: Staging errors (missing files, SHA-256 mismatch, missing `cache/layer9_assets`) must fail fast—never silently fall back unless explicitly opted in (`ALLOW_LEGACY_LAYER9=1`).
- **Keep base image SSH & `ma-user` setup intact**: Do not remove `config/secrets/id_ed25519_ascend.pub` or `ma-user` group configuration in `dockerfiles/1-ubuntu.dockerfile`.
- **Zero secret or internal-path leaks**: `scripts/pre_release_check.sh` must pass before any commit or PR.

## 5. Defaults & Flexible Policies

- **CANN installation**: Prefer local offline `.run` packages under `cache/cann_common/` and `cache/cann_device_ops/` for cross-arch cache reuse and deterministic builds. Installing CANN via `apt` is permitted when explicitly needed and verified non-interactive (`DEBIAN_FRONTEND=noninteractive apt-get install -y` without EULA hang); see `docs/troubleshooting/build-recovery-notes.md`.
- **Cache-first acquisition**: Move slow or fragile downloads/source builds into `cache/` via `download/meta.json` or `build/meta.json`. Any temporary Docker-time clone for reusable content should carry a `TODO(cache-phase)` comment.
- **Layer reuse**: Keep `device_variant: true` restricted to Layers 8–9; place shared packages in Layers 1–3 or 5–7. Use `config/layers/6-infer-deps/requirements/layer-*.txt` for shared pins.
- **Progress reporting**: Summarize phase/action in Chinese rather than pasting raw logs (layer, arch, phase, latest meaningful error, action needed).

## 6. Repo-Local Skills & Reference Docs

- **`.codex/skills/build-a2-npu-dual-arch/SKILL.md`**: End-to-end multi-arch NPU build, push & verification.
- **`.codex/skills/bump-version-release/SKILL.md`**: Bump `GLOBAL_TAG`, sync docs/selector, run pre-release checks.
- **`.codex/skills/add-layer9-patch/SKILL.md`**: Add Layer 9 wheels/custom ops to `manifest.json` with SHA-256 & CPU gate.
- **`.codex/skills/debug-build-failure/SKILL.md`**: Triage cache/stage/buildx failures via `logs/build-report-latest.json` and resume single layer.
- **`docs/troubleshooting/build-recovery-notes.md`**: Multi-node buildx, ARM proxy, CANN, cp313, Layer 3/7 & VM recovery notes.
- **`docs/ARCHITECTURE.md`** & **`docs/ARTIFACT_SCHEMA.md`**: Deep architecture & artifact metadata contracts.

## 7. Change Discipline

- Keep diffs minimal and reversible; never revert unrelated dirty changes.
- Do not add third-party Python dependencies for build/test tooling; stick to stdlib `unittest`.
- Update tests (`test/test_build_script.py`) and docs whenever changing public build behavior or invariants.
