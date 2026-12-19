#!/usr/bin/env bash
# Pre-release hygiene, secret/leak scan, and config/docs consistency gate.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

PREV_TAG=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release-notes) PREV_TAG="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: scripts/pre_release_check.sh [--release-notes <prev_tag>]"
      exit 0
      ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

FAIL=0

echo "=== 1. Checking forbidden tracked/staged paths & large binaries ==="
FORBIDDEN_PATHS=$(git ls-files | grep -E '(^\.omx/|^stage/|^cache/|\.whl$|\.run$|\.tar\.gz$)' || true)
if [[ -n "${FORBIDDEN_PATHS}" ]]; then
  echo "[FAIL] Forbidden artifacts tracked in git:" >&2
  echo "${FORBIDDEN_PATHS}" >&2
  FAIL=1
else
  echo "[PASS] No forbidden runtime dirs or binary packages tracked."
fi

UNTRACKED_OMX=$(git status --porcelain | grep -E '^\?\? \.omx/' || true)
if [[ -n "${UNTRACKED_OMX}" ]]; then
  echo "[FAIL] .omx/ is untracked (ensure it is cleaned and ignored)." >&2
  FAIL=1
fi

echo "=== 2. Scanning tracked files for private keys / token patterns ==="
python3 - << 'PY' || FAIL=1
import re, subprocess, sys

files = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
patterns = [
    ("private_key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("generic_secret_assign", re.compile(r"(?i)(gitcode_token|github_token|hf_token|api_secret)\s*=\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("private_registry_hint", re.compile(r"\.corp\.local|ws-[0-9a-f]{8}-[0-9a-f]{4}")),
]
hits = []
for f in files:
    if f == "scripts/pre_release_check.sh":
        continue
    try:
        text = open(f, "r", encoding="utf-8", errors="ignore").read()
    except OSError:
        continue
    for label, pat in patterns:
        if pat.search(text):
            hits.append((f, label))

if hits:
    for f, label in hits:
        print(f"[FAIL] Leak pattern ({label}) found in {f}", file=sys.stderr)
    sys.exit(1)
print(f"[PASS] Scanned {len(files)} tracked files; zero secret/customer-env leaks.")
PY

echo "=== 3. Validating JSON & Python syntax ==="
python3 - << 'PY' || FAIL=1
import json, pathlib, py_compile, sys

json_files = sorted(pathlib.Path("config").rglob("*.json"))
for jf in json_files:
    json.loads(jf.read_text(encoding="utf-8"))

py_files = sorted(pathlib.Path("scripts").glob("*.py"))
for pf in py_files:
    py_compile.compile(str(pf), doraise=True)

print(f"[PASS] Validated {len(json_files)} JSON configs and {len(py_files)} Python scripts.")
PY

echo "=== 4. Checking GLOBAL_TAG consistency across config & docs ==="
python3 - << 'PY' || FAIL=1
import json, pathlib, re, sys

gcfg = json.loads(pathlib.Path("config/global-config.json").read_text(encoding="utf-8"))
raw_tag = gcfg["image_coordinates"]["global_tag"]["version"]
m = re.search(r":-([^}]+)\}", raw_tag)
global_tag = m.group(1) if m else raw_tag

manifest = json.loads(pathlib.Path("config/layers/9-ascend-release/manifest.json").read_text(encoding="utf-8"))
m_ver = manifest["version"]

errs = []
if m_ver != global_tag:
    errs.append(f"manifest.json version ({m_ver}) != global-config.json ({global_tag})")

for doc in ("README.md", "supported-image.md"):
    txt = pathlib.Path(doc).read_text(encoding="utf-8")
    if global_tag not in txt:
        errs.append(f"{doc} does not mention current GLOBAL_TAG {global_tag}")

if errs:
    for e in errs:
        print(f"[FAIL] {e}", file=sys.stderr)
    sys.exit(1)
print(f"[PASS] GLOBAL_TAG={global_tag} is consistent across global-config.json, manifest.json, README.md, and supported-image.md.")
PY

if [[ -n "${PREV_TAG}" ]]; then
  echo "=== Release Notes Draft (since ${PREV_TAG}) ==="
  git log "${PREV_TAG}..HEAD" --oneline
fi

if [[ "${FAIL}" -ne 0 ]]; then
  echo "Pre-release check FAILED." >&2
  exit 1
fi
echo "All pre-release checks PASSED."
