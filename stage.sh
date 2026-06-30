#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

cache_dir="${ASCEND_ARTIFACT_CACHE_DIR:-$PROJECT_ROOT/tmp}"
arch=""
device="a2"
log_to_file=1

usage() {
    cat <<'STAGE_EOF'
Stage cached artifacts into versioned package directories for Docker builds.

Usage:
  ./stage.sh [options]

Options:
  --cache-dir DIR       Artifact cache directory. Defaults to ./tmp.
  --arch amd64|arm64    Stage only one Docker architecture. Defaults to all.
  --device gpu|a2|a3|a5 Device type for staging. Defaults to a2.
  --no-log-file         Do not tee stage output into ./logs.
  -h, --help            Show this help.

Environment:
  ASCEND_ARTIFACT_CACHE_DIR can also set the cache directory.
  GLOBAL_TAG overrides the build version (defaults to v4.1).

This script creates tmp_versions/{version}/{layer}/{arch}/ directories
containing all packages needed for each Docker layer build.
STAGE_EOF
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
        --no-log-file)
            log_to_file=0
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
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
    gpu|a2|a3|a5) ;;
    *)
        echo "Unsupported --device: $device" >&2
        exit 2
        ;;
esac

mkdir -p "$cache_dir"
export ASCEND_ARTIFACT_CACHE_DIR="$(cd "$cache_dir" && pwd)"

run_stage() {
    export _STAGE_PROJECT_ROOT="$PROJECT_ROOT"
    export _STAGE_ARCH="$arch"
    export _STAGE_DEVICE="$device"
    python3 -m build_system.cli.stage
}

if [ "$log_to_file" = "1" ]; then
    mkdir -p "$PROJECT_ROOT/logs"
    timestamp="$(date +%Y%m%d_%H%M%S)"
    log_file="$PROJECT_ROOT/logs/run-stage-${device}-${timestamp}.out"
    rc_file="${log_file%.out}.rc"
    current_link="$PROJECT_ROOT/logs/current-stage-${device}.ts"
    printf '%s\n' "$log_file" > "$current_link"
    set +e
    run_stage 2>&1 | tee "$log_file"
    rc=${PIPESTATUS[0]}
    set -e
    printf '%s\n' "$rc" > "$rc_file"
    exit "$rc"
else
    run_stage
fi
