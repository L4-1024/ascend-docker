# Staging System for Ascend Docker Builds

## Overview

The stage system prepares versioned package directories for Docker builds, organizing all artifacts by version, layer, and architecture. This enables unified COPY operations in Dockerfiles and supports both GPU and NPU device types.

## Directory Structure

```
tmp_versions/
└── {version}/                    # e.g., v4.1
    ├── {layer}/                  # e.g., 1-ubuntu, 5-cann-torch
    │   ├── amd64/               # Architecture-specific packages
    │   │   ├── package1.whl
    │   │   ├── package2.run
    │   │   └── ...
    │   └── arm64/
    │       └── ...
    └── ...
```

## Device Types

The system supports two main device categories:

### GPU (CUDA)
- Device: `gpu`
- Layers: 1-ubuntu → 2-python → 4-cuda-torch
- Target: `gpu`
- Use case: NVIDIA GPU acceleration with CUDA

### NPU (Ascend)
- Devices: `a2`, `a3`, `a5`
- Layers: 1-ubuntu → 2-python → 3-node → 5-cann-torch → 6-python-base → 7-python-npu → 8-git-source → 9-ascend-device → 10-ascend-latest
- Target: `npu`
- Use case: Huawei Ascend NPU acceleration with CANN

## Usage

### 1. Cache Artifacts

Download and build all required artifacts:

```bash
# Cache for NPU (all devices)
./cache.sh --device all

# Cache for GPU only
./cache.sh --device gpu

# Cache for specific NPU device
./cache.sh --device a2

# List cached artifacts
./cache.sh --list --device gpu
```

### 2. Stage Artifacts

Symlink cached artifacts into versioned directories:

```bash
# Stage for NPU (a2 device)
./stage.sh --device a2

# Stage for GPU
./stage.sh --device gpu

# Stage for specific architecture
./stage.sh --device a2 --arch amd64
```

### 3. Build Images

Build Docker images using staged artifacts:

```bash
# Build NPU images
./build.sh npu --device a2

# Build GPU images
./build.sh gpu --device gpu

# Build with specific architecture
./build.sh npu --device a2 --arch amd64
```

## Configuration Files

### software.json (Index File)

Each layer has a `software.json` that serves as the artifact index:

```json
{
  "_comment": "Layer description",
  "artifact_name": {
    "version": "${VERSION_VAR:-default}",
    "method": "download|build",
    "cache_reuse": "arch_bound|device_bound|project_bound",
    "description": "Artifact description"
  }
}
```

### download/meta.json

Detailed download configuration for binary artifacts:

```json
{
  "artifact_name": {
    "method": "url|pip_wheel",
    "download_script": "layer/download/script.sh",
    "required_globs": ["pattern*.whl"],
    "source": {
      "base_url": "https://...",
      "url_template": "{download_base_url}/{package}"
    }
  }
}
```

### build/meta.json

Detailed build configuration for source artifacts:

```json
{
  "artifact_name": {
    "repo": {
      "url": "https://github.com/...",
      "ref": "v{version}"
    },
    "build_script": "layer/build/script.sh",
    "required_globs": ["pattern*.whl"]
  }
}
```

## Cache Process Flow

1. **Phase 1: Download Artifacts**
   - Process all artifacts with `method: download`
   - Execute download scripts or pip download
   - Store in `tmp/{artifact}/{version}/{arch}/`

2. **Phase 2: Build Artifacts**
   - Process all artifacts with `method: build`
   - Execute build scripts in Docker containers
   - Store in `tmp/{artifact}/{version}/{arch}/`

## Staging Process Flow

1. Load `software.json` for each target layer
2. For each artifact:
   - Locate cached files in `tmp/{artifact}/{version}/{arch}/`
   - Create symlinks in `tmp_versions/{version}/{layer}/{arch}/` pointing to `tmp/` cache
   - Flatten directory structure (no artifact subdirectories)

## Benefits

1. **Unified COPY**: Dockerfiles can use simple `COPY tmp_versions/{version}/{layer}/{arch}/* /dest/`
2. **Version Isolation**: Different versions coexist without conflicts
3. **Architecture Separation**: amd64 and arm64 packages kept separate
4. **Device Flexibility**: GPU and NPU builds use different layer chains
5. **Cache Reuse**: Shared artifacts (e.g., ubuntu, python) reused across devices

## Implementation Details

### Key Modules

- `build_system/stage/preparer.py`: Staging logic
- `build_system/cli/stage.py`: Stage CLI entry point
- `build_system/cli/cache.py`: Cache CLI with device support
- `build_system/artifacts/metadata.py`: Artifact metadata loading
- `build_system/core/context.py`: Build context with device support

### Device-Aware Logic

- `device_choices()`: Returns `[a2, a3, a5, gpu, all]`
- `public_target_indices("gpu")`: Returns `[1, 2, 4]`
- `public_target_indices("npu")`: Returns `[1, 2, 3, 5, 6, 7, 8, 9, 10]`
- CANN build args only added for NPU devices (a2, a3, a5)

## Migration Notes

### From Old Structure

Old: `tmp/{artifact}/{version}/{arch}/{artifact_name}/files`
New: `tmp_versions/{version}/{layer}/{arch}/files` (flattened symlinks to `tmp/`)

### Dockerfile Updates

Old:
```dockerfile
COPY tmp/torch/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY tmp/torchvision/${TORCHVISION_VERSION}/${TARGETARCH}/*.whl /tmp/
```

New:
```dockerfile
COPY tmp_versions/${BUILD_VERSION}/5-cann-torch/${TARGETARCH}/*.whl /tmp/
```

## Troubleshooting

### Missing Artifacts

If stage reports missing artifacts:
1. Run `./cache.sh --list --device {device}` to check cache status
2. Run `./cache.sh --device {device}` to download/build missing artifacts
3. Re-run `./stage.sh --device {device}`

### Build Failures

If Docker build fails:
1. Check staged files: `ls -la tmp_versions/{version}/{layer}/{arch}/`
2. Verify Dockerfile COPY paths match staged structure
3. Check build args are correctly passed

### Device Mismatch

If wrong device type is used:
1. Verify `--device` flag in cache.sh, stage.sh, and build.sh
2. Check layer chain matches device type (gpu vs npu)
