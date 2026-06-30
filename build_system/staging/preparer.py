#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage artifacts into versioned package directories for Docker builds."""
import os
import glob
import shutil
import logging
from typing import List, Dict, Any

from build_system.artifacts.metadata import (
    PROJECT_ROOT,
    SOFTWARE_PATH,
    load_layer_artifact_metadata,
    resolve_env_var,
    artifact_metadata,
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
    
    version_expr = data.get("image_coordinates", {}).get("global_tag", {}).get("version", "${GLOBAL_TAG:-v4.1}")
    return resolve_env_var(version_expr) or "v4.1"


def stage_artifacts_for_build(
    target_layers: List[str],
    device: str,
    arch: str = None,
    project_root: str = PROJECT_ROOT,
) -> str:
    """Stage artifacts into tmp_versions/{version}/{layer}/{arch}/ for Docker builds.
    
    Args:
        target_layers: List of layer indices to stage
        device: Device type (gpu, a2, a3, a5)
        arch: Target architecture (amd64, arm64) or None for all
        project_root: Project root directory
    
    Returns:
        Path to the staging directory (tmp_versions/{version})
    """
    build_version = get_build_version(project_root)
    staging_root = os.path.join(project_root, "tmp_versions", build_version)
    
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
            logger.warning(f"Layer {layer_idx} not found, skipping")
            continue
        
        layer_name = f"{layer['index']}-{layer.get('name', 'unknown')}"
        
        # Load artifact metadata for this layer
        metadata = load_layer_artifact_metadata(layer, project_root)
        all_artifacts = {**metadata.get("download_artifacts", {}), 
                        **metadata.get("source_wheel_artifacts", {})}
        
        if not all_artifacts:
            logger.info(f"Layer {layer_name} has no artifacts to stage")
            continue
        
        for cpu_arch, container_arch in zip(cpu_archs, container_archs):
            stage_dir = os.path.join(staging_root, layer_name, container_arch)
            os.makedirs(stage_dir, exist_ok=True)
            
            logger.info(f"Staging layer {layer_name} for {container_arch} -> {stage_dir}")
            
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
    
    logger.info(f"Staging complete: {staging_root}")
    return staging_root


def _stage_single_artifact(
    artifact_name: str,
    artifact_config: Dict[str, Any],
    cpu_arch: str,
    container_arch: str,
    device: str,
    stage_dir: str,
    project_root: str,
):
    """Stage a single artifact to the staging directory."""
    try:
        # Use the passed artifact_config (already merged from software.json)
        # instead of looking up from global registry
        full_artifact = artifact_config
        
        # Get cache directory for this artifact
        cache_dir = artifact_cache_dir(artifact_name, full_artifact, cpu_arch, device)
        
        if not os.path.exists(cache_dir):
            logger.warning(f"Cache directory not found for {artifact_name}: {cache_dir}")
            return
        
        # Get output_files to find the actual files
        output_files = full_artifact.get("output_files", [])
        if not output_files:
            logger.warning(f"No output_files for {artifact_name}")
            return
        
        # Build context for template substitution
        ctx = template_context(cpu_arch, full_artifact, device)
        
        # Find and copy all matching files
        files_copied = 0
        for pattern in output_files:
            full_pattern = os.path.join(cache_dir, format_template(pattern, ctx))
            matched_files = glob.glob(full_pattern)
            
            if not matched_files:
                logger.debug(f"No files matched pattern: {full_pattern}")
                continue
            
            for src_file in matched_files:
                if not os.path.isfile(src_file):
                    continue
                
                # Copy to staging directory (flatten, no subdirectory)
                filename = os.path.basename(src_file)
                dst_file = os.path.join(stage_dir, filename)
                
                if os.path.exists(dst_file):
                    logger.debug(f"File already staged: {filename}")
                    continue
                
                logger.info(f"  Staging {filename}")
                shutil.copy2(src_file, dst_file)
                files_copied += 1
        
        if files_copied == 0:
            logger.warning(f"No files staged for {artifact_name}")
    
    except Exception as e:
        logger.error(f"Failed to stage {artifact_name}: {e}")
        raise
