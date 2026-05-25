#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

cache_dir="${ASCEND_ARTIFACT_CACHE_DIR:-$PROJECT_ROOT/tmp}"
arch=""
device="all"
list_only=0
log_to_file=1
targets=()

usage() {
    cat <<'EOF'
Prepare all build-time software artifacts into the local cache.

Usage:
  ./cache.sh [options] [target ...]

Options:
  --cache-dir DIR       Artifact cache directory. Defaults to ./tmp.
  --arch amd64|arm64    Prepare only one Docker architecture. Defaults to all.
  --device DEVICE       Device for device-bound artifacts. Defaults to all enabled devices.
  --list                List required cache artifacts without downloading/building.
  --no-log-file         Do not tee cache output into ./logs.
  -h, --help            Show this help.

Environment:
  ASCEND_ARTIFACT_CACHE_DIR can also set the cache directory.
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --cache-dir)
            cache_dir="$2"
            shift 2
            ;;
        --cache-dir=*)
            cache_dir="${1#*=}"
            shift
            ;;
        --arch|-a)
            arch="$2"
            shift 2
            ;;
        --arch=*)
            arch="${1#*=}"
            shift
            ;;
        --device|-d)
            device="$2"
            shift 2
            ;;
        --device=*)
            device="${1#*=}"
            shift
            ;;
        --list)
            list_only=1
            shift
            ;;
        --no-log-file)
            log_to_file=0
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            targets+=("$1")
            shift
            ;;
    esac
done

case "$arch" in
    ""|amd64|arm64) ;;
    *)
        echo "Unsupported --arch: $arch" >&2
        exit 2
        ;;
esac

mkdir -p "$cache_dir"
export ASCEND_ARTIFACT_CACHE_DIR="$(cd "$cache_dir" && pwd)"

run_cache() {
python3 - "$PROJECT_ROOT" "$arch" "$device" "$list_only" "${targets[@]}" <<'PY'
import os
import sys

project_root, arch, device, list_only, *targets = sys.argv[1:]
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from build_system.core.context import BuildContext
from build_system.execution.runner import write_ascend_install_md
from build_system.cli.build import artifact_prepare_tasks
from build_system.cli.build import prepare_artifacts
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

if list_only == "1":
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
        raise SystemExit(0)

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
        max(len(str(item)) for item in [header] + [row[index] for row in table])
        for index, header in enumerate(headers)
    ]
    print("  ".join(header.ljust(widths[index]) for index, header in enumerate(headers)))
    print("  ".join("-" * width for width in widths))
    for row in table:
        print("  ".join(str(item).ljust(widths[index]) for index, item in enumerate(row)))
    raise SystemExit(0)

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
PY
}

if [ "$log_to_file" = "1" ]; then
    mkdir -p "$PROJECT_ROOT/logs"
    timestamp="$(date +%Y%m%d_%H%M%S)"
    target_label="all"
    if [ "${#targets[@]}" -gt 0 ]; then
        target_label="$(printf '%s-' "${targets[@]}")"
        target_label="${target_label%-}"
        target_label="${target_label//[^A-Za-z0-9_.-]/_}"
    fi
    log_file="$PROJECT_ROOT/logs/run-cache-${target_label}-${timestamp}.out"
    rc_file="${log_file%.out}.rc"
    current_link="$PROJECT_ROOT/logs/current-cache-${target_label}.ts"
    printf '%s\n' "$log_file" > "$current_link"
    set +e
    run_cache 2>&1 | tee "$log_file"
    rc=${PIPESTATUS[0]}
    set -e
    printf '%s\n' "$rc" > "$rc_file"
    exit "$rc"
else
    run_cache
fi
