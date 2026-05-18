# Artifact Schema

Artifact metadata is split by Docker layer under `config/artifacts/<layer>/`.
Each layer keeps direct-download metadata in `download.json` and source-build
metadata in `build.json`; implementation scripts stay separately under
`download/` and `build/`. The build-prep loader consumes two
different artifact maps: `download_artifacts` and `source_wheel_artifacts`.

These two maps intentionally do not share one forced schema. Direct downloads
describe how to acquire existing files and delegate normalization to an
artifact script. Source wheel artifacts describe how to clone source, run a
build script, and validate exported wheels.

## Shared Conventions

`version`

- Optional string.
- Used by template fields.
- May use environment-default syntax, for example `${TORCH_VERSION:-2.10.0}`.

`cache_reuse`

- Required string.
- Defines host cache reuse boundaries.
- Enum values:
  - `project_bound`: one cache entry shared by all architectures and devices.
  - `arch_bound`: one cache entry per Docker architecture, such as `amd64` or
    `arm64`.
  - `device_bound`: one cache entry per architecture and NPU device, such as
    `amd64/a2`.

## `download_artifacts`

Download artifacts prepare existing files under `tmp/` before Docker build.

### JSONC Shape

```jsonc
{
  "download_artifacts": {
    "<artifact_name>": {
      // Required `method`. Selects the direct-download handler.
      // Enum:
      // - "url"
      // - "pip_wheel"
      "method": "url",

      // Optional. Template-visible artifact version.
      "version": "1.0.0",

      // Required. Cache reuse boundary: "project_bound", "arch_bound", or "device_bound".
      "cache_reuse": "arch_bound",

      // Required for "url". Path under config/artifacts/.
      // The script receives ARTIFACT_*, CPU_ARCH, CONTAINER_ARCH, DEVICE,
      // PROJECT_ROOT, SOFTWARE_PATH, DOWNLOAD_URL, DOWNLOAD_URL_TEMPLATE, and
      // DOWNLOAD_BASE_URL. It must download and normalize files into the tmp/
      // path consumed by the owning Dockerfile.
      "download_script": "1-ubuntu/download/tool.sh",

      // Optional. Acquisition inputs for the selected method.
      "source": {
        // Direct download URL.
        "url": "https://example.invalid/file.bin",

        // Template URL. Available variables include version, cpu_arch,
        // container_arch, wheel, package, device, device_<field>, and values
        // from arch_aliases.
        "url_template": "https://example.invalid/{version}/{wheel}",

        // Base URL used by url_template through {download_base_url}.
        "base_url": "https://example.invalid/releases",

        // Ordered dist mirrors for artifact-specific download scripts.
        "dist_base_urls": ["https://repo.huaweicloud.com/rustup/dist"],

        // Artifact-bound architecture aliases exposed to templates.
        "arch_aliases": {
          "node_arch": {
            "x86_64": "x64",
            "aarch64": "arm64"
          }
        },

        // Rust target triples keyed by CPU architecture.
        "targets": {
          "x86_64": "x86_64-unknown-linux-gnu",
          "aarch64": "aarch64-unknown-linux-gnu"
        },

        // Release tag or other URL-template variable.
        "release_tag": "v1.0.0"
      },

      // Required for "pip_wheel". Python package requirement and cache
      // validation glob. URL artifacts should put output handling in
      // download_script instead.
      "package": "tool=={version}",
      "wheel_glob": "tool-*.whl",

      // Optional. Resolver inputs for pip-based downloads.
      "build": {
        "python_version": "${PYTHON_VERSION:-3.13}",
        // Python runtime implementation. Human-readable names such as
        // "CPython" are converted to pip tags such as "cp".
        "implementation": "CPython",
        "abi": "cp313",
        "platform_template": "manylinux_2_28_{cpu_arch}",
        "index_url": "https://download.pytorch.org/whl/cpu/",
        "extra_index_urls": ["https://pypi.tuna.tsinghua.edu.cn/simple"]
      }
    }
  }
}
```

### Download Method Semantics

`url`

- Runs `download_script` to download files and normalize them into the cache
  paths consumed by Dockerfiles.
- Script-owned normalization handles file suffix checks, extraction, chmod,
  package fanout, architecture-specific filenames, and final cache naming.

`pip_wheel`

- Uses `pip download` to fetch one exact wheel for a package/version/platform
  tuple.
- Each package that must be cached for Docker build should be declared as a
  separate artifact.

Rust toolchain downloads are a normal `url` artifact. The Rust-specific mirror
fallback, manifest parsing, and install layout live in
`config/artifacts/1-ubuntu/download/rustup.sh`.

### Cache Naming Standard

All offline artifacts are prepared under the repository-local `tmp/` directory
before Docker build. Dockerfiles consume these paths through build context
`COPY`, so the cache name is part of the build contract.

Architecture directory names use Docker `TARGETARCH` values:

- `amd64` for x86_64 downloads and wheels.
- `arm64` for aarch64 downloads and wheels.

The source URL may still use CPU, package, or vendor architecture names such as
`x86_64`, `aarch64`, `x64`, or Rust target triples. Those names must be
converted during preparation; Dockerfiles should consume only normalized
`amd64` / `arm64` directories or package filenames.

General rules:

- Every prepared artifact uses `tmp/<software_name>/<version>/<arch>/`.
- `device_bound` artifacts add one device segment:
  `tmp/<software_name>/<version>/<arch>/<device>/`.
- `version` is the resolved artifact version. Artifacts without an upstream
  pinned version use a stable logical value such as `latest` or `stable`.
- Direct binary, archive, wheel, `pip_wheel`, and source-built wheel artifacts
  all write into this standard directory. Files keep their original upstream
  filenames unless the Dockerfile intentionally consumes a normalized name.
- CANN toolkit and NNAL are the `arch_bound` `cann_common` package set:
  `tmp/cann_common/<CANN_VERSION>/<arch>/`.
- Dockerfiles should consume only these normalized paths.

Current cache paths:

| Artifact | cache_reuse | Cache path |
| --- | --- | --- |
| `uv` | arch_bound | `tmp/uv/${UV_VERSION}/{amd64,arm64}/uv`, `uvx` |
| `rustup` | arch_bound | `tmp/rustup/stable/{amd64,arm64}/rust/` |
| `nodejs` | arch_bound | `tmp/nodejs/${NODEJS_VERSION}/{amd64,arm64}/bin/node` |
| `miniforge` | arch_bound | `tmp/miniforge/latest/{amd64,arm64}/Miniforge3-Linux-{amd64,arm64}.sh` |
| `cann_common` | arch_bound | `tmp/cann_common/${CANN_VERSION}/{amd64,arm64}/Ascend-cann-*.run` |
| `torch_cpu` | arch_bound | `tmp/torch_cpu/${TORCH_VERSION}/{amd64,arm64}/torch-*.whl` |
| `torchvision_cpu` | arch_bound | `tmp/torchvision_cpu/${TORCHVISION_VERSION}/{amd64,arm64}/torchvision-*.whl` |
| `torchaudio_cpu` | arch_bound | `tmp/torchaudio_cpu/${TORCH_VERSION}/{amd64,arm64}/torchaudio-*.whl` |
| `diffusers` | arch_bound | `tmp/diffusers/${DIFFUSERS_VERSION}/{amd64,arm64}/diffusers-*.whl` |
| `mindstudio_jupyter` | arch_bound | `tmp/mindstudio_jupyter/${MINDSTUDIO_JUPYTER_VERSION}/{amd64,arm64}/mindstudio_insight_jupyterlab-*.whl` |
| `torch_npu` | arch_bound | `tmp/torch_npu/${TORCH_VERSION}/{amd64,arm64}/torch_npu-*.whl` |
| `onnxruntime_cann` | arch_bound | `tmp/onnxruntime_cann/${ONNXRUNTIME_CANN_VERSION}/{amd64,arm64}/onnxruntime_cann-*.whl` |
| `torchvision_npu` | arch_bound | `tmp/torchvision_npu/${TORCHVISION_VERSION}/{amd64,arm64}/torchvision_npu*.whl` |
| `torchcodec` | arch_bound | `tmp/torchcodec/${TORCHCODEC_VERSION}/{amd64,arm64}/torchcodec-*.whl` |
| `yunchang` | arch_bound | `tmp/yunchang/latest/{amd64,arm64}/yunchang-*.whl` |
| `mindie_sd` | arch_bound | `tmp/mindie_sd/${MINDIE_VERSION}/{amd64,arm64}/mindiesd-*.whl` |
| `mindspeed` | arch_bound | `tmp/mindspeed/${MINDSPEED_CORE_VERSION}/{amd64,arm64}/mindspeed-*.whl` |
| `mindspeed_mm` | arch_bound | `tmp/mindspeed_mm/${MINDSPEED_VERSION}/{amd64,arm64}/mindspeed_mm-*.whl` |
| `sii` | arch_bound | `tmp/sii/latest/{amd64,arm64}/sii` |
| `triton_ascend` | arch_bound | `tmp/triton_ascend/${TRITON_ASCEND_VERSION}/{amd64,arm64}/triton_ascend-*.whl` |
| `sgl_kernel_npu` | arch_bound | `tmp/sgl_kernel_npu/latest/{amd64,arm64}/deep_ep*.whl`, `sgl_kernel_npu*.whl` |
| `sglang` | arch_bound | `tmp/sglang/${SGLANG_VERSION}/{amd64,arm64}/sglang-*.whl` |
| `vllm` | arch_bound | `tmp/vllm/${VLLM_VERSION}/{amd64,arm64}/vllm-*.whl` |
| `vllm_ascend` | device_bound | `tmp/vllm_ascend/${VLLM_ASCEND_VERSION}/{amd64,arm64}/{a2,a3,a5}/vllm_ascend-*.whl` |
| `mindstudio_service_profiler` | arch_bound | `tmp/mindstudio_service_profiler/latest/{amd64,arm64}/*.whl` |

When adding a new artifact, choose one of these shapes and make the Dockerfile
`COPY` path match the normalized cache path exactly.

## `source_wheel_artifacts`

Source wheel artifacts build wheels from source before Docker build. Special
package behavior belongs in `config/artifacts/<layer>/build/<script>`. The
`<layer>` directory should match the Dockerfile layer that owns the artifact,
for example `4-ascend-torch`.

Every Dockerfile layer has a matching `config/artifacts/<index>-<name>/`
directory. Each layer keeps two script subdirectories:

- `download/` for direct-download normalization scripts.
- `build/` for source-build wheel scripts.

Empty subdirectories keep a `.gitkeep` file so new scripts have a stable home.

### JSONC Shape

```jsonc
{
  "source_wheel_artifacts": {
    "<artifact_name>": {
      // Optional. Template-visible source version.
      "version": "1.0.0",

      // Required. Cache reuse boundary: "project_bound", "arch_bound", or "device_bound".
      "cache_reuse": "arch_bound",

      // Required `repo`. Source repository input.
      "repo": {
        // Required. Git repository URL.
        "url": "https://example.invalid/project.git",

        // Optional. Git ref template. {version} is supported.
        "ref": "v{version}",

        // Optional. Environment variable name used to override the ref.
        "ref_env": "PROJECT_REF",

        // Optional. git clone depth.
        "depth": 1
      },

      // Required `build_script`. Path under config/artifacts/.
      // Use <layer>/build/<script>.sh.
      // The script runs inside dockerfiles/build-source-artifact.dockerfile.
      // Input: cloned source tree.
      // Output: wheel files in /out.
      "build_script": "4-ascend-torch/build/project.sh",

      // Required `wheel`. Wheel export and cache validation contract.
      "wheel": {
        // Required `glob`. Primary wheel glob expected in the host cache.
        "glob": "project-*.whl",

        // Optional `required_globs`. Multiple wheel families that must all exist.
        "required_globs": [
          "project_core-*.whl",
          "project_plugin-*.whl"
        ]
      }
    }
  }
}
```
