#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage artifacts into versioned directories for Docker builds.

Creates tmp_versions/{version}/{layer}/{arch}/ with symlinks to:
- install/ scripts from config/artifacts/<layer>/install/
- package files from tmp/<artifact>/<version>/<arch>/

Dockerfiles use a single COPY --follow-symlinks to get everything.
"""
import os
import shutil
import glob
import logging
from typing import List, Dict, Any

from build_system.artifacts.metadata import (
    PROJECT_ROOT,
    load_layer_artifact_metadata,
    resolve_env_var,
)
from build_system.artifacts.paths import (
    artifact_cache_dir,
    container_to_cpu_arch,
    format_template,
    template_context,
)
from build_system.config.loader import load_config_data

logger = logging.getLogger(__name__)


def get_build_version(project_root: str = PROJECT_ROOT) -> str:
    """Get the build version from global config."""
    global_config_path = os.path.join(project_root, "config", "artifacts", "global-config.json")
    if not os.path.exists(global_config_path):
        return "v4.1"

    import json
    with open(global_config_path) as f:
        data = json.load(f)

    version_expr = data.get("image_coordinates", {}).get("global_tag", {}).get(
        "version", "${GLOBAL_TAG:-v4.1}"
    )
    return resolve_env_var(version_expr) or "v4.1"


def stage_artifacts_for_build(
    target_layers: List[str],
    device: str,
    arch: str = None,
    project_root: str = PROJECT_ROOT,
) -> str:
    """Stage install scripts and packages into tmp_versions/{version}/{layer}/{arch}/.

    Creates symlinks to both install/ scripts and package files.
    Dockerfiles use COPY --follow-symlinks to resolve symlinks during build.

    Args:
        target_layers: List of layer indices to stage
        device: Device type (gpu, a2, a3, a5)
        arch: Target architecture (amd64, arm64) or None for all
        project_root: Project root directory

    Returns:
        Path to the stage directory (tmp_versions/{version})
    """
    build_version = get_build_version(project_root)
    stage_root = os.path.join(project_root, "tmp_versions", build_version)

    # Clean stage directory — no stale files
    if os.path.exists(stage_root):
        logger.info("Cleaning stage directory: %s", stage_root)
        shutil.rmtree(stage_root)
    os.makedirs(stage_root, exist_ok=True)

    layers = load_config_data(project_root)
    layer_map = {str(layer["index"]): layer for layer in layers}

    # Determine architectures to process
    if arch:
        cpu_archs = [container_to_cpu_arch(arch)]
        container_archs = [arch]
    else:
        cpu_archs = ["x86_64", "aarch64"]
        container_archs = ["amd64", "arm64"]

    for layer_idx in target_layers:
        layer = layer_map.get(str(layer_idx))
        if not layer:
            logger.warning("Layer %s not found, skipping", layer_idx)
            continue

        layer_name = f"{layer['index']}-{layer.get('name', 'unknown')}"

        # Load artifact metadata for this layer
        metadata = load_layer_artifact_metadata(layer, project_root)
        all_artifacts = {**metadata.get("download_artifacts", {}),
                        **metadata.get("source_wheel_artifacts", {})}

        for cpu_arch, container_arch in zip(cpu_archs, container_archs):
            stage_dir = os.path.join(stage_root, layer_name, container_arch)
            os.makedirs(stage_dir, exist_ok=True)

            # Stage install scripts
            _stage_install_scripts(layer_name, stage_dir, project_root)

            # Stage package files
            if all_artifacts:
                logger.info("Staging layer %s for %s -> %s", layer_name, container_arch, stage_dir)
                for artifact_name, artifact_config in all_artifacts.items():
                    _stage_single_artifact(
                        artifact_name,
                        artifact_config,
                        cpu_arch,
                        container_arch,
                        device,
                        stage_dir,
                        project_root,
                    )

    logger.info("Staging complete: %s", stage_root)
    return stage_root


def _stage_install_scripts(
    layer_name: str,
    stage_dir: str,
    project_root: str,
):
    """Symlink install/ scripts to stage directory."""
    layer_src = os.path.join(project_root, "config", "artifacts", layer_name)
    install_src = os.path.join(layer_src, "install")

    if not os.path.isdir(install_src):
        return

    dst_install = os.path.join(stage_dir, "install")
    os.makedirs(dst_install, exist_ok=True)

    for filename in sorted(os.listdir(install_src)):
        src_file = os.path.join(install_src, filename)
        if not os.path.isfile(src_file):
            continue

        dst_file = os.path.join(dst_install, filename)
        rel_path = os.path.relpath(os.path.abspath(src_file),
                                   os.path.abspath(dst_install))

        if os.path.islink(dst_file):
            if os.readlink(dst_file) == rel_path:
                logger.debug("  Script symlink already correct: %s", filename)
                continue
            os.remove(dst_file)
        elif os.path.exists(dst_file):
            os.remove(dst_file)

        os.symlink(rel_path, dst_file)
        logger.info("  Staged install/%s (symlink)", filename)


def _stage_single_artifact(
    artifact_name: str,
    artifact_config: Dict[str, Any],
    cpu_arch: str,
    container_arch: str,
    device: str,
    stage_dir: str,
    project_root: str,
):
    """Symlink artifact files to stage directory."""
    try:
        # Get cache directory for this artifact
        cache_dir = artifact_cache_dir(artifact_name, artifact_config, cpu_arch, device)

        if not os.path.exists(cache_dir):
            logger.warning("Cache directory not found for %s: %s", artifact_name, cache_dir)
            return

        # Get output_files to find the actual files
        output_files = artifact_config.get("output_files", [])
        if not output_files:
            logger.warning("No output_files for %s", artifact_name)
            return

        # Build context for template substitution
        ctx = template_context(cpu_arch, artifact_config, device)

        # Find and symlink all matching files
        files_staged = 0
        for pattern in output_files:
            full_pattern = os.path.join(cache_dir, format_template(pattern, ctx))
            matched_files = glob.glob(full_pattern)

            if not matched_files:
                logger.debug("No files matched pattern: %s", full_pattern)
                continue

            for src_file in matched_files:
                if not os.path.isfile(src_file):
                    continue

                # Symlink to stage directory (flatten, no subdirectory)
                filename = os.path.basename(src_file)
                dst_file = os.path.join(stage_dir, filename)

                # Calculate relative path from stage_dir to src_file
                abs_src = os.path.abspath(src_file)
                abs_stage_dir = os.path.abspath(stage_dir)
                rel_path = os.path.relpath(abs_src, abs_stage_dir)

                if os.path.islink(dst_file):
                    if os.readlink(dst_file) == rel_path:
                        logger.debug("  Package symlink already correct: %s", filename)
                        files_staged += 1
                        continue
                    os.remove(dst_file)
                elif os.path.exists(dst_file):
                    logger.info("  Replacing regular file with symlink: %s", filename)
                    os.remove(dst_file)
                else:
                    logger.info("  Staging %s (relative symlink)", filename)

                os.symlink(rel_path, dst_file)
                files_staged += 1

        if files_staged == 0:
            logger.warning("No files staged for %s", artifact_name)

    except Exception as e:
        logger.error("Failed to stage %s: %s", artifact_name, e)
        raise
