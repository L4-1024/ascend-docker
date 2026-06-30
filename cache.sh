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
    cat <<USAGE_END
Prepare all build-time software artifacts into the local cache.

Usage:
  ./cache.sh [options] [target ...]

Options:
  --cache-dir DIR       Artifact cache directory. Defaults to ./tmp.
  --arch amd64|arm64    Prepare only one Docker architecture. Defaults to all.
  --device gpu|a2|a3|a5|all  Device for device-bound artifacts. Defaults to all.
  --list                List required cache artifacts without downloading/building.
  --no-log-file         Do not tee cache output into ./logs.
  -h, --help            Show this help.

Environment:
  ASCEND_ARTIFACT_CACHE_DIR can also set the cache directory.
USAGE_END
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

case "$device" in
    gpu|a2|a3|a5|all) ;;
    *)
        echo "Unsupported --device: $device" >&2
        exit 2
        ;;
esac

mkdir -p "$cache_dir"
export ASCEND_ARTIFACT_CACHE_DIR="$(cd "$cache_dir" && pwd)"

# Join targets with unit separator for safe passing to Python
targets_joined=""
if [ "${#targets[@]}" -gt 0 ]; then
    targets_joined="$(printf '%s\x1f' "${targets[@]}")"
    targets_joined="${targets_joined%$'\x1f'}"
fi

run_cache() {
    export _CACHE_PROJECT_ROOT="$PROJECT_ROOT"
    export _CACHE_ARCH="$arch"
    export _CACHE_DEVICE="$device"
    export _CACHE_LIST_ONLY="$list_only"
    export _CACHE_TARGETS="$targets_joined"
    python3 -m build_system.cli.cache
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
