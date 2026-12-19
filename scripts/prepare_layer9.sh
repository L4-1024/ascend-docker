#!/usr/bin/env bash
# Prepare a reproducible, SHA-256 verified Layer 9 staging directory from manifest.json.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

MANIFEST="${REPO_ROOT}/config/layers/9-ascend-release/manifest.json"
VERSION=""
DEVICE=""
ARCH=""
ASSETS_DIR=""
SKIP_SHA256=0

usage() {
  cat << 'USAGE'
Usage: scripts/prepare_layer9.sh --assets-dir <dir> [options]
Options:
  --manifest <path>    Layer 9 manifest.json (default: config/layers/9-ascend-release/manifest.json)
  --version <tag>      Override version tag (default: manifest.version)
  --device <dev>       Override device (default: manifest.device)
  --arch <arch>        Override arch (default: manifest.arch)
  --assets-dir <dir>   Local directory containing wheels/ and ops/ referenced by manifest.json
  --skip-sha256        Skip SHA-256 verification (for local dev only)
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --manifest) MANIFEST="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    --device) DEVICE="$2"; shift 2 ;;
    --arch) ARCH="$2"; shift 2 ;;
    --assets-dir) ASSETS_DIR="$2"; shift 2 ;;
    --skip-sha256) SKIP_SHA256=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ -z "${ASSETS_DIR}" || ! -d "${ASSETS_DIR}" ]]; then
  echo "ERROR: --assets-dir must point to an existing directory." >&2
  exit 2
fi
if [[ ! -f "${MANIFEST}" ]]; then
  echo "ERROR: manifest not found: ${MANIFEST}" >&2
  exit 2
fi

read -r M_VER M_DEV M_ARCH < <(
  python3 - "${MANIFEST}" << 'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
print(d["version"], d["device"], d["arch"])
PY
)

VERSION="${VERSION:-${M_VER}}"
DEVICE="${DEVICE:-${M_DEV}}"
ARCH="${ARCH:-${M_ARCH}}"

STAGE_TARGET="${REPO_ROOT}/stage/${VERSION}/9-ascend-release/${DEVICE}/${ARCH}"
echo "=== Preparing Layer 9 stage: ${STAGE_TARGET} ==="

# Verify all declared assets exist and match sha256 before modifying stage/
python3 - "${MANIFEST}" "${ASSETS_DIR}" "${SKIP_SHA256}" << 'PY'
import hashlib, json, pathlib, sys

manifest = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
assets_dir = pathlib.Path(sys.argv[2])
skip_sha = sys.argv[3] == "1"

errors = []
items = []
for grp in ("local_wheels_nodeps", "local_wheels_with_deps", "custom_ops"):
    items.extend(manifest.get(grp, []))

for item in items:
    rel = item["file"]
    fp = assets_dir / rel
    if not fp.is_file():
        errors.append(f"MISSING: {fp}")
        continue
    if not skip_sha and item.get("sha256"):
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        if actual != item["sha256"]:
            errors.append(f"SHA256 MISMATCH for {rel}: expected {item['sha256']}, got {actual}")
        else:
            print(f"[OK] {rel} ({actual[:12]}...)")
    else:
        print(f"[OK] {rel} (sha256 skipped)")

if errors:
    for e in errors:
        print(f"[FAIL] {e}", file=sys.stderr)
    sys.exit(1)
PY

rm -rf "${STAGE_TARGET}"
mkdir -p "${STAGE_TARGET}/install" "${STAGE_TARGET}/requirements" "${STAGE_TARGET}/scripts" "${STAGE_TARGET}/assets/wheels" "${STAGE_TARGET}/assets/ops"

cp "${REPO_ROOT}/config/layers/9-ascend-release/install/install.sh" "${STAGE_TARGET}/install/install.sh"
chmod +x "${STAGE_TARGET}/install/install.sh"
cp "${MANIFEST}" "${STAGE_TARGET}/manifest.json"
cp "${REPO_ROOT}/scripts/verify_image.py" "${STAGE_TARGET}/scripts/verify_image.py"
chmod +x "${STAGE_TARGET}/scripts/verify_image.py"
cp "${REPO_ROOT}/config/layers/common/npu-exclude.txt" "${STAGE_TARGET}/requirements/npu-exclude.txt"
cp "${REPO_ROOT}/config/layers/common/download.sh" "${STAGE_TARGET}/requirements/download.sh"

# Copy ONLY files explicitly declared in manifest.json (prevents stray customer files)
python3 - "${MANIFEST}" "${ASSETS_DIR}" "${STAGE_TARGET}/assets" << 'PY'
import json, pathlib, shutil, sys

manifest = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
src_root = pathlib.Path(sys.argv[2])
dst_root = pathlib.Path(sys.argv[3])

for grp in ("local_wheels_nodeps", "local_wheels_with_deps", "custom_ops"):
    for item in manifest.get(grp, []):
        rel = item["file"]
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_root / rel, dst)
print("Copied only manifest-declared assets into stage.")
PY

echo "=== Layer 9 stage ready: ${STAGE_TARGET} ==="
