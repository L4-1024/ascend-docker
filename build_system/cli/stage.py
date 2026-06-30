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

    if project_root not in sys.path:
        sys.path.insert(0, project_root)

    from build_system.core.context import BuildContext
    from build_system.staging import stage_artifacts_for_build

    context = BuildContext(project_root)

    # Determine target layers based on device type
    if device == "gpu":
        target_layers = context.public_target_indices("gpu")
    else:
        # a2/a3/a5 all use npu target chain
        target_layers = context.public_target_indices("npu")

    logger.info(f"Staging artifacts for device={device}, arch={arch or 'all'}")
    logger.info(f"Target layers: {target_layers}")

    staging_root = stage_artifacts_for_build(
        target_layers=target_layers,
        device=device,
        arch=arch or None,
        project_root=project_root,
    )

    logger.info(f"Staging complete: {staging_root}")
    logger.info(f"Directory structure: tmp_versions/{{version}}/{{layer}}/{{arch}}/")


if __name__ == "__main__":
    main()
