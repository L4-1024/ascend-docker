#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage artifacts into versioned directories for Docker builds.

Creates stage/{version}/{layer}/{arch}/ with:
- install/ scripts copied from config/layers/<layer>/install/ (always overwrite)
- package files hardlinked from cache/<artifact>/<version>/<arch>/ (zero disk space)

Hardlinks share the same inode as source files, and Docker COPY treats them
as regular files (unlike symlinks which are preserved as-is when copying
directories).

Dockerfiles use a single COPY to get everything.
"""
import hashlib
import json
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
    global_config_path = os.path.join(project_root, "config", "global-config.json")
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
    clean_all: bool = True,
) -> str:
    """Stage install scripts and packages into stage/{version}/{layer}/{arch}/.

    Install scripts are copied (always overwrite).
    Package files are hardlinked (zero disk overhead).
    Docker COPY treats both as regular files.

    Args:
        target_layers: List of layer indices to stage
        device: Device type (gpu, a2, a3, a5)
        arch: Target architecture (amd64, arm64) or None for all
        project_root: Project root directory
        clean_all: When True (default), clean the entire stage root before
            staging. When False, only clean directories for the specified
            layers — used by per-layer build flow to preserve previously
            staged layers.

    Returns:
        Path to the stage directory (stage/{version})
    """
    build_version = get_build_version(project_root)
    stage_root = os.path.join(project_root, "stage", build_version)

    if clean_all:
        # Clean entire stage directory — no stale files
        if os.path.exists(stage_root):
            logger.info("Cleaning stage directory: %s", stage_root)
            shutil.rmtree(stage_root)
        os.makedirs(stage_root, exist_ok=True)
    else:
        # Per-layer mode: only clean directories for the layers being staged
        os.makedirs(stage_root, exist_ok=True)
        layers = load_config_data(project_root)
        layer_name_map = {
            str(layer["index"]): f"{layer['index']}-{layer.get('name', 'unknown')}"
            for layer in layers
        }
        layer_by_idx = {str(layer["index"]): layer for layer in layers}
        for layer_idx in target_layers:
            layer_name = layer_name_map.get(str(layer_idx))
            layer_obj = layer_by_idx.get(str(layer_idx), {})
            if layer_name:
                if layer_obj.get("device_variant", False):
                    layer_stage = os.path.join(stage_root, layer_name, device)
                else:
                    layer_stage = os.path.join(stage_root, layer_name)
                if os.path.exists(layer_stage):
                    logger.info("Cleaning layer stage: %s", layer_stage)
                    shutil.rmtree(layer_stage)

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
            if layer.get("device_variant", False):
                stage_dir = os.path.join(stage_root, layer_name, device, container_arch)
            else:
                stage_dir = os.path.join(stage_root, layer_name, container_arch)
            os.makedirs(stage_dir, exist_ok=True)

            # Stage install scripts
            _stage_install_scripts(layer_name, stage_dir, project_root)
            _stage_requirements(layer_name, stage_dir, project_root)
            if layer_name == "9-ascend-release":
                _stage_layer9_manifest_assets(device, container_arch, stage_dir, project_root)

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
    """Copy install/ scripts to stage directory (always overwrite)."""
    layer_src = os.path.join(project_root, "config", "layers", layer_name)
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
        
        # Always copy (overwrite if exists)
        shutil.copy2(src_file, dst_file)
        logger.info("  Staged install/%s (copy)", filename)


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

        # Find and hardlink all matching files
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

                # Hardlink to stage directory (flatten, no subdirectory)
                filename = os.path.basename(src_file)
                dst_file = os.path.join(stage_dir, filename)

                # Check if hardlink already exists and points to same inode
                if os.path.exists(dst_file):
                    if os.path.samefile(src_file, dst_file):
                        logger.debug("  Package hardlink already correct: %s", filename)
                        files_staged += 1
                        continue
                    os.remove(dst_file)
                else:
                    logger.info("  Staging %s (hardlink)", filename)

                # Resolve symlink if needed (hardlink the target, not the symlink)
                actual_src = os.path.realpath(src_file)
                
                # Create hardlink (shares inode, zero disk space)
                try:
                    os.link(actual_src, dst_file)
                    files_staged += 1
                except OSError as e:
                    # Fallback to copy if hardlink fails (e.g., cross-device)
                    logger.warning("  Hardlink failed for %s, falling back to copy: %s", filename, e)
                    shutil.copy2(actual_src, dst_file)
                    files_staged += 1

        if files_staged == 0:
            logger.warning("No files staged for %s", artifact_name)

    except Exception as e:
        logger.error("Failed to stage %s: %s", artifact_name, e)
        raise


def _stage_requirements(
    layer_name: str,
    stage_dir: str,
    project_root: str,
):
    """Copy requirements files to stage directory.
    
    Copies config/layers/common/* and config/layers/<layer>/requirements/*
    into stage_dir/requirements/.
    """
    requirements_dst = os.path.join(stage_dir, "requirements")
    os.makedirs(requirements_dst, exist_ok=True)
    
    files_copied = 0
    
    # Copy common requirements
    common_src = os.path.join(project_root, "config", "layers", "common")
    if os.path.isdir(common_src):
        for filename in os.listdir(common_src):
            src_file = os.path.join(common_src, filename)
            if os.path.isfile(src_file):
                dst_file = os.path.join(requirements_dst, filename)
                shutil.copy2(src_file, dst_file)
                logger.info("  Staged artifacts/common/%s (copy)", filename)
                files_copied += 1
    
    # Copy layer-specific requirements
    layer_src = os.path.join(project_root, "config", "layers", layer_name, "requirements")
    if os.path.isdir(layer_src):
        for filename in os.listdir(layer_src):
            src_file = os.path.join(layer_src, filename)
            if os.path.isfile(src_file):
                dst_file = os.path.join(requirements_dst, filename)
                shutil.copy2(src_file, dst_file)
                logger.info("  Staged artifacts/%s/requirements/%s (copy)", layer_name, filename)
                files_copied += 1
    
    if files_copied == 0:
        logger.debug("  No requirements files for layer %s", layer_name)


def _stage_layer9_manifest_assets(
    device: str,
    container_arch: str,
    stage_dir: str,
    project_root: str,
):
    """Stage declarative manifest.json, verify_image.py, and SHA-256 verified Layer 9 assets."""
    manifest_path = os.path.join(project_root, "config", "layers", "9-ascend-release", "manifest.json")
    assets_dir = os.environ.get(
        "LAYER9_ASSETS_DIR",
        os.path.join(project_root, "cache", "layer9_assets"),
    )
    if not os.path.isfile(manifest_path):
        return

    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    required_items = []
    for grp in ("local_wheels_nodeps", "local_wheels_with_deps", "custom_ops"):
        for item in manifest.get(grp, []):
            if device and item.get("devices") and device not in item["devices"]:
                continue
            if container_arch and item.get("arches") and container_arch not in item["arches"]:
                continue
            required_items.append(item)

    if not os.path.isdir(assets_dir):
        if required_items and os.environ.get("ALLOW_LEGACY_LAYER9", "0") != "1":
            raise FileNotFoundError(
                f"Layer 9 assets directory missing for {device}/{container_arch}: {assets_dir} "
                f"({len(required_items)} manifest assets required; run scripts/prepare_layer9.sh "
                f"or set ALLOW_LEGACY_LAYER9=1 to opt into legacy latest.txt fallback)"
            )
        return

    shutil.copy2(manifest_path, os.path.join(stage_dir, "manifest.json"))
    verify_src = os.path.join(project_root, "scripts", "verify_image.py")
    if os.path.isfile(verify_src):
        scripts_dst = os.path.join(stage_dir, "scripts")
        os.makedirs(scripts_dst, exist_ok=True)
        shutil.copy2(verify_src, os.path.join(scripts_dst, "verify_image.py"))

    assets_dst = os.path.join(stage_dir, "assets")
    os.makedirs(assets_dst, exist_ok=True)

    for grp in ("local_wheels_nodeps", "local_wheels_with_deps", "custom_ops"):
        for item in manifest.get(grp, []):
            if device and item.get("devices") and device not in item["devices"]:
                continue
            if container_arch and item.get("arches") and container_arch not in item["arches"]:
                continue
            rel = item["file"]
            src_fp = os.path.join(assets_dir, rel)
            if not os.path.isfile(src_fp):
                raise FileNotFoundError(f"Layer 9 asset missing for {device}/{container_arch}: {src_fp}")
            expected_sha = item.get("sha256")
            if expected_sha:
                actual_sha = hashlib.sha256(open(src_fp, "rb").read()).hexdigest()
                if actual_sha != expected_sha:
                    raise ValueError(
                        f"Layer 9 asset SHA-256 mismatch for {rel}: expected {expected_sha}, got {actual_sha}"
                    )
            dst_fp = os.path.join(assets_dst, rel)
            os.makedirs(os.path.dirname(dst_fp), exist_ok=True)
            shutil.copy2(src_fp, dst_fp)
            logger.info("  Staged Layer 9 manifest asset (%s/%s): %s", device, container_arch, rel)
