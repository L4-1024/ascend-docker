#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Public API facade for artifact management.

Re-exports from paths, metadata, and prepare sub-modules so that existing
imports like ``from build_system.artifacts.manager import X`` continue to work.
"""
import os  # noqa: F401 — tests mock build_system.artifacts.manager.os.path.exists

__all__ = [
    "CACHE_REUSE_MODES",
    "DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE",
    "DOWNLOAD_ARTIFACT_METHODS",
    "DOWNLOAD_ARTIFACTS",
    "SOURCE_WHEEL_ARTIFACTS",
    "artifact_image_coordinates",
    "build_source_wheel_artifacts",
    "container_arch_path",
    "container_to_cpu_arch",
    "cpu_to_container_arch",
    "discover_artifacts_from_software",
    "existing_container_arch_path",
    "is_direct_download_prepare_step",
    "is_source_artifact_prepare_step",
    "layer_artifact_build_args",
    "layer_artifact_report_rows",
    "list_prepare_artifacts",
    "artifact_cache_size",
    "load_layer_software_index",
    "prepare_build_dependencies",
    "prepare_steps_for_layer",
    "resolve_env_var",
    "source_artifact_cache_reuse",
    "supported_cpu_arches",
    "supported_prepare_steps",
]

from build_system.artifacts.env import resolve_env_var  # noqa: F401
from build_system.artifacts.metadata import (
    artifact_cache_size,  # noqa: F401
    CACHE_REUSE_MODES,
    DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE,
    DOWNLOAD_ARTIFACT_METHODS,
    DOWNLOAD_ARTIFACTS,
    SOURCE_WHEEL_ARTIFACTS,
    artifact_image_coordinates,
    discover_artifacts_from_software,
    is_direct_download_prepare_step,
    is_source_artifact_prepare_step,
    layer_artifact_build_args,
    layer_artifact_report_rows,
    list_prepare_artifacts,
    load_layer_software_index,
    prepare_steps_for_layer,
    resolve_env_var,
    source_artifact_cache_reuse,
    supported_prepare_steps,
)
from build_system.artifacts.paths import (  # noqa: F401
    container_arch_path,
    container_to_cpu_arch,
    cpu_to_container_arch,
    existing_container_arch_path,
    supported_cpu_arches,
)
from build_system.artifacts.prepare import (  # noqa: F401
    build_source_wheel_artifacts,
    prepare_build_dependencies,
)

# Compatibility aliases for test imports
from build_system.artifacts.prepare import (
    _run_direct_download_artifact,
    _build_source_wheel_artifact_single as _build_source_wheel_artifact,
)
from build_system.artifacts.paths import (
    source_artifact_required_wheel_patterns as _artifact_required_patterns,
)

def _download_cpu_arch_file(url, target_path):
    """Download a file from URL to target path (compatibility wrapper)."""
    import urllib.request
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    urllib.request.urlretrieve(url, target_path)

def _download_pip_wheel_artifact(name, artifact, cpu_arch):
    """Download a pip wheel artifact (compatibility wrapper)."""
    return _run_direct_download_artifact(name, cpu_arch)

def _run_streaming_command(cmd, **kwargs):
    """Run a command with streaming output (compatibility wrapper)."""
    import subprocess
    return subprocess.run(cmd, **kwargs)

# Additional compatibility aliases for test mocks
from build_system.artifacts.metadata import SOFTWARE_PATH as _SOFTWARE_PATH  # noqa: F401
from build_system.artifacts.paths import artifact_cache_exists as _artifact_cache_exists  # noqa: F401
from build_system.artifacts.prepare import _run_prepare_step  # noqa: F401
from build_system.artifacts.prepare import _run_command  # noqa: F401
from build_system.artifacts.prepare import _docker_config_can_record_activity  # noqa: F401
from build_system.artifacts.prepare import _source_artifact_batch_output_dir  # noqa: F401
from build_system.artifacts.prepare import _source_artifact_docker_env  # noqa: F401
from build_system.artifacts.prepare import _source_artifact_host_context_dir  # noqa: F401
from build_system.artifacts.prepare import _valid_cached_file  # noqa: F401
from build_system.artifacts.prepare import _valid_wheel  # noqa: F401
