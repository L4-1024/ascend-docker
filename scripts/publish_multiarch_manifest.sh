#!/usr/bin/env bash
# Combine amd64 + arm64 image tags into a single unified multi-arch manifest list.
set -euo pipefail

IMAGE_BASE=""
TAG=""
AMD64_REF=""
ARM64_REF=""
DRY_RUN=0

usage() {
  cat << 'USAGE'
Usage: scripts/publish_multiarch_manifest.sh --image <repo/name> --tag <tag> [options]
Options:
  --image <repo/name>    Target image repository (e.g. swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu)
  --tag <tag>            Unified release tag (e.g. v4.9.3)
  --amd64-ref <ref>      Optional explicit amd64 image ref/digest (default: <image>:<tag>-amd64)
  --arm64-ref <ref>      Optional explicit arm64 image ref/digest (default: <image>:<tag>-arm64)
  --dry-run              Print the imagetools create command without pushing
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --image) IMAGE_BASE="$2"; shift 2 ;;
    --tag) TAG="$2"; shift 2 ;;
    --amd64-ref) AMD64_REF="$2"; shift 2 ;;
    --arm64-ref) ARM64_REF="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ -z "${IMAGE_BASE}" || -z "${TAG}" ]]; then
  echo "ERROR: --image and --tag are required." >&2
  usage
  exit 2
fi

AMD64_REF="${AMD64_REF:-${IMAGE_BASE}:${TAG}-amd64}"
ARM64_REF="${ARM64_REF:-${IMAGE_BASE}:${TAG}-arm64}"
TARGET="${IMAGE_BASE}:${TAG}"

CMD=(docker buildx imagetools create -t "${TARGET}" "${AMD64_REF}" "${ARM64_REF}")
if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] ${CMD[*]}"
  exit 0
fi

echo "=== Publishing multi-arch manifest: ${TARGET} ==="
"${CMD[@]}"
docker buildx imagetools inspect "${TARGET}"
