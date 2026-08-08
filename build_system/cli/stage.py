#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage CLI — prepare versioned package directories for Docker builds."""
import os
import sys
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def main():
    project_root = os.environ.get("_STAGE_PROJECT_ROOT", os.getcwd())
    arch = os.environ.get("_STAGE_ARCH", "")
    device = os.environ.get("_STAGE_DEVICE", "a2")
    targets_raw = os.environ.get("_STAGE_TARGETS", "")
    clean_all = os.environ.get("_STAGE_CLEAN_ALL", "1") == "1"

    if project_root not in sys.path:
        sys.path.insert(0, project_root)

    from build_system.core.context import BuildContext
    from build_system.stage import stage_artifacts_for_build

    context = BuildContext(project_root)

    # Parse targets
    targets = [t for t in targets_raw.split("\x1f") if t] if targets_raw else []

    # Determine target layers
    if targets:
        # Expand targets to layer indices
        expanded_targets = []
        for target in targets:
            if target in context.public_targets():
                expanded_targets.extend(context.public_target_indices(target))
            else:
                expanded_targets.append(target)
        target_layers = list(dict.fromkeys(expanded_targets))
    else:
        # Default: determine based on device type
        if device == "gpu":
            target_layers = context.public_target_indices("gpu")
        else:
            # a2/a3/a5 all use npu target chain
            target_layers = context.public_target_indices("npu")

    logger.info(f"Staging artifacts for device={device}, arch={arch or 'all'}")
    logger.info(f"Target layers: {target_layers}")

    stage_root = stage_artifacts_for_build(
        target_layers=target_layers,
        device=device,
        arch=arch or None,
        project_root=project_root,
        clean_all=clean_all,
    )

    logger.info(f"Staging complete: {stage_root}")
    logger.info(f"Directory structure: stage/{{version}}/{{layer}}/{{arch}}/ (hardlinks to cache/)")


if __name__ == "__main__":
    main()
