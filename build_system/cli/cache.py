#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cache preparation CLI — software.json-driven artifact discovery and preparation."""
import os
import sys
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def main():
    project_root = os.environ.get("_CACHE_PROJECT_ROOT", os.getcwd())
    arch = os.environ.get("_CACHE_ARCH", "")
    device = os.environ.get("_CACHE_DEVICE", "all")
    list_only = os.environ.get("_CACHE_LIST_ONLY", "0") == "1"
    targets_raw = os.environ.get("_CACHE_TARGETS", "")
    targets = [t for t in targets_raw.split("\x1f") if t]

    if project_root not in sys.path:
        sys.path.insert(0, project_root)

    from build_system.core.context import BuildContext
    from build_system.execution.runner import write_ascend_install_md
    from build_system.artifacts.manager import (
        list_prepare_artifacts,
        discover_artifacts_from_software,
        prepare_build_dependencies,
        build_source_wheel_artifacts,
        container_to_cpu_arch,
        supported_cpu_arches,
    )
    from build_system.cli.build import source_artifact_env

    context = BuildContext(project_root)

    # Determine target layers based on device type
    if device == "gpu":
        target_layer_indices = context.public_target_indices("gpu")
    elif device == "all":
        # Process all layers
        target_layer_indices = [str(layer["index"]) for layer in context.config_data]
    else:
        # a2/a3/a5 use npu target chain
        target_layer_indices = context.public_target_indices("npu")

    if not targets:
        targets = [
            str(layer["index"])
            for layer in context.config_data
            if str(layer["index"]) in target_layer_indices and context.prepare_steps(layer["index"])
        ]
    else:
        expanded_targets = []
        for target in targets:
            if target in context.public_targets():
                expanded_targets.extend(context.public_target_indices(target))
            else:
                expanded_targets.append(target)
        targets = list(dict.fromkeys(expanded_targets))

    # Determine devices to process
    if device == "gpu":
        devices = ["gpu"]
    elif device == "all":
        devices = context.enabled_devices()
    else:
        devices = [device]

    for prepare_device in devices:
        write_ascend_install_md(context, targets=targets, device=prepare_device, arch=arch or None)

    if list_only:
        rows = []
        seen = set()
        for target in targets:
            if not context.prepare_steps(target):
                continue
            for prepare_device in devices:
                for row in list_prepare_artifacts(int(target), arch or None, prepare_device):
                    row_device = row["device"] if row["cache_reuse"] == "device_bound" else "common"
                    key = (row["layer"], row["artifact"], row["cpu_arch"], row_device)
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append(row)

        if not rows:
            print("no cache artifacts")
            return

        headers = ["layer", "artifact", "kind", "cache_reuse", "arch", "device", "version", "cached", "size"]
        table = []
        for row in rows:
            # Format file size
            size_str = "-"
            if row.get("cache_size") is not None:
                size_bytes = row["cache_size"]
                # Format size in human-readable format
                if size_bytes < 1024:
                    size_str = f"{size_bytes}B"
                elif size_bytes < 1024 * 1024:
                    size_str = f"{size_bytes / 1024:.1f}KB"
                elif size_bytes < 1024 * 1024 * 1024:
                    size_str = f"{size_bytes / (1024 * 1024):.1f}MB"
                else:
                    size_str = f"{size_bytes / (1024 * 1024 * 1024):.2f}GB"
            
            table.append([
                f"{row['layer']}-{row['layer_name']}",
                row["artifact"],
                row["kind"],
                row["cache_reuse"],
                row["container_arch"],
                row["device"] if row["cache_reuse"] == "device_bound" else "-",
                row["version"],
                "unknown" if row["cached"] is None else ("yes" if row["cached"] else "no"),
                size_str,
            ])
        widths = [
            max(len(str(item)) for item in [header] + [r[idx] for r in table])
            for idx, header in enumerate(headers)
        ]
        print("  ".join(header.ljust(widths[idx]) for idx, header in enumerate(headers)))
        print("  ".join("-" * width for width in widths))
        for row in table:
            print("  ".join(str(item).ljust(widths[idx]) for idx, item in enumerate(row)))
        return

    # Software.json-driven artifact discovery and preparation
    target_layers = [layer for layer in context.config_data if str(layer["index"]) in targets]
    discovered = discover_artifacts_from_software(target_layers)

    if not discovered["download"] and not discovered["build"]:
        print("no cache artifacts")
        return

    print(
        f"prepare cache artifacts, arch={arch or 'all'}, "
        f"devices={','.join(devices)}, cache={os.environ['ASCEND_ARTIFACT_CACHE_DIR']}",
        flush=True,
    )

    # Determine architectures to process
    if arch:
        cpu_archs = [container_to_cpu_arch(arch)]
    else:
        cpu_archs = supported_cpu_arches()

    # Phase 1: Process all download artifacts first
    if discovered["download"]:
        logger.info("Phase 1: Processing %d download artifacts", len(discovered["download"]))
        for layer_idx, artifact_name, artifact_config in discovered["download"]:
            cache_reuse = artifact_config.get("cache_reuse", "arch_bound")
            task_devices = devices if cache_reuse == "device_bound" else ["a2"]
            task_archs = cpu_archs if cache_reuse != "project_bound" else [cpu_archs[0]]

            for prepare_device in task_devices:
                for cpu_arch in task_archs:
                    logger.info(
                        "download artifact: layer=%s artifact=%s arch=%s device=%s",
                        layer_idx, artifact_name, cpu_arch, prepare_device
                    )
                    prepare_build_dependencies(
                        layer_idx,
                        cpu_arch if arch else None,
                        prepare_device,
                        steps=[artifact_name],
                    )

    # Phase 2: Process all build artifacts
    if discovered["build"]:
        logger.info("Phase 2: Processing %d build artifacts", len(discovered["build"]))
        for layer_idx, artifact_name, artifact_config in discovered["build"]:
            cache_reuse = artifact_config.get("cache_reuse", "arch_bound")
            task_devices = devices if cache_reuse == "device_bound" else ["a2"]
            task_archs = cpu_archs if cache_reuse != "project_bound" else [cpu_archs[0]]

            for prepare_device in task_devices:
                with source_artifact_env(context, str(layer_idx), prepare_device):
                    for cpu_arch in task_archs:
                        logger.info(
                            "build artifact: layer=%s artifact=%s arch=%s device=%s",
                            layer_idx, artifact_name, cpu_arch, prepare_device
                        )
                        build_source_wheel_artifacts(
                            [artifact_name],
                            cpu_arch,
                            prepare_device,
                        )


if __name__ == "__main__":
    main()
