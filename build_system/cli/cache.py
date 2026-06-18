#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cache preparation CLI — extracted from cache.sh heredoc."""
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
    from build_system.cli.build import artifact_prepare_tasks, prepare_artifacts
    from build_system.artifacts.manager import list_prepare_artifacts

    context = BuildContext(project_root)

    if not targets:
        targets = [
            str(layer["index"])
            for layer in context.config_data
            if context.prepare_steps(layer["index"])
        ]
    else:
        expanded_targets = []
        for target in targets:
            if target in context.public_targets():
                expanded_targets.extend(context.public_target_indices(target))
            else:
                expanded_targets.append(target)
        targets = list(dict.fromkeys(expanded_targets))

    devices = context.enabled_devices() if device == "all" else [device]
    write_ascend_install_md(context, targets=targets, device=devices[0])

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

        headers = ["layer", "artifact", "kind", "cache_reuse", "arch", "device", "version", "cached", "cache_content"]
        table = []
        for row in rows:
            table.append([
                f"{row['layer']}-{row['layer_name']}",
                row["artifact"],
                row["kind"],
                row["cache_reuse"],
                row["container_arch"],
                row["device"] if row["cache_reuse"] == "device_bound" else "-",
                row["version"],
                "unknown" if row["cached"] is None else ("yes" if row["cached"] else "no"),
                row["cache_content"],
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

    for target in targets:
        if not context.prepare_steps(target):
            print(f"skip layer {target}: no prepare artifacts")

    tasks = artifact_prepare_tasks(context, targets, arch or None, devices)
    print(
        f"prepare cache artifacts, arch={arch or 'all'}, "
        f"devices={','.join(devices)}, cache={os.environ['ASCEND_ARTIFACT_CACHE_DIR']}",
        flush=True,
    )
    prepare_artifacts(context, tasks, arch or None)


if __name__ == "__main__":
    main()
