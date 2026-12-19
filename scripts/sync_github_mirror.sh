#!/usr/bin/env bash
# Sync clean branches & tags from GitCode (origin) to a GitHub mirror remote.
# Runs scripts/pre_release_check.sh before pushing; never prints tokens.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

GITHUB_URL="${GITHUB_MIRROR_URL:-https://github.com/Ascend-SACT/ascend-docker.git}"
DRY_RUN=0
PUSH_ALL=0
BRANCH="main"

usage() {
  cat << 'USAGE'
Usage: scripts/sync_github_mirror.sh [options]
Options:
  --github-url <url>   Target GitHub repository URL (default: env GITHUB_MIRROR_URL or https://github.com/Ascend-SACT/ascend-docker.git)
  --branch <name>      Branch to sync when not using --all (default: main)
  --all                Sync all local/origin branches (refs/heads/*) and all tags (refs/tags/*)
  --dry-run            Run precheck and show what would be pushed without pushing
  -h, --help           Show this help
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --github-url) GITHUB_URL="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --all) PUSH_ALL=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage; exit 2 ;;
  esac
done

echo "=== 1. Running mandatory pre-release hygiene gate ==="
bash "${REPO_ROOT}/scripts/pre_release_check.sh"

echo "=== 2. Preparing GitHub mirror sync ==="
if ! git remote get-url github >/dev/null 2>&1; then
  git remote add github "${GITHUB_URL}"
else
  git remote set-url github "${GITHUB_URL}"
fi

PUSH_FLAGS=()
if [[ "${DRY_RUN}" -eq 1 ]]; then
  PUSH_FLAGS+=(--dry-run)
fi

if [[ "${PUSH_ALL}" -eq 1 ]]; then
  echo "Syncing all branches and tags -> ${GITHUB_URL}"
  git push "${PUSH_FLAGS[@]}" github "refs/heads/*:refs/heads/*"
  git push "${PUSH_FLAGS[@]}" github "refs/tags/*:refs/tags/*"
else
  echo "Syncing branch '${BRANCH}' and tags -> ${GITHUB_URL}"
  git push "${PUSH_FLAGS[@]}" github "refs/heads/${BRANCH}:refs/heads/${BRANCH}"
  git push "${PUSH_FLAGS[@]}" github --tags
fi

echo "=== Mirror sync complete ==="
