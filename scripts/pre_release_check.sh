#!/usr/bin/env bash
# Pre-release hygiene, sensitive-info/secret interception, and config/docs consistency gate.
# Can be run standalone or installed as .git/hooks/pre-commit.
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

echo "=== 2. Scanning tracked files & staged diff for sensitive paths, IDs, and secrets ==="
python3 - << 'PY' || FAIL=1
import re, subprocess, sys

# Build internal-path patterns without embedding literal sensitive paths in this script
internal_mount = "/" + "inspire" + "/"
internal_proj = "embodied-" + "multimodality" + "-ascend"
internal_reg = "shaipower" + r"\.online"

patterns = [
    ("private_key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("hf_token", re.compile(r"\bhf_[A-Za-z0-9]{24,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9\-_]{32,}\b")),
    ("generic_secret_assign", re.compile(r"(?i)(gitcode_token|github_token|hf_token|api_secret|access_key_secret|password|passwd)\s*[:=]\s*['\"][A-Za-z0-9_\-/@+=]{12,}['\"]")),
    ("bearer_token", re.compile(r"(?i)Authorization\s*:\s*Bearer\s+[A-Za-z0-9._\-]{20,}")),
    ("internal_mount_path", re.compile(re.escape(internal_mount))),
    ("internal_project_name", re.compile(re.escape(internal_proj), re.IGNORECASE)),
    ("internal_registry", re.compile(internal_reg, re.IGNORECASE)),
    ("workspace_uuid", re.compile(r"\bws-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")),
    ("corp_employee_id", re.compile(r"\b[Ww][0-9]{5}\b")),
]

files = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
hits = []
for f in files:
    if f == "scripts/pre_release_check.sh":
        continue
    try:
        text = open(f, "r", encoding="utf-8", errors="ignore").read()
    except OSError:
        continue
    for label, pat in patterns:
        m = pat.search(text)
        if m:
            hits.append((f, label, m.group(0)[:48]))

# Also scan staged additions (git diff --cached)
staged = subprocess.check_output(["git", "diff", "--cached", "--unified=0", "--", ":!scripts/pre_release_check.sh"], text=True, errors="ignore")
for line in staged.splitlines():
    if not line.startswith("+") or line.startswith("+++"):
        continue
    for label, pat in patterns:
        m = pat.search(line[1:])
        if m:
            hits.append(("<staged-diff>", label, m.group(0)[:48]))

if hits:
    for f, label, sample in hits:
        print(f"[FAIL] Sensitive pattern ({label}) found in {f}: {sample!r}", file=sys.stderr)
    sys.exit(1)
print(f"[PASS] Scanned {len(files)} tracked files + staged diff; zero sensitive paths, IDs, or secrets.")
PY

echo "=== 3. Validating JSON & Python syntax ==="
python3 - << 'PY' || FAIL=1
import json, pathlib, py_compile

json_files = sorted(pathlib.Path("config").rglob("*.json"))
for jf in json_files:
    json.loads(jf.read_text(encoding="utf-8"))

py_files = sorted(
    list(pathlib.Path("build_system").rglob("*.py"))
    + list(pathlib.Path("scripts").glob("*.py"))
    + list(pathlib.Path("test").glob("*.py"))
)
for pf in py_files:
    py_compile.compile(str(pf), doraise=True)

print(f"[PASS] Validated {len(json_files)} JSON configs and {len(py_files)} Python files (build_system/scripts/test).")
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
