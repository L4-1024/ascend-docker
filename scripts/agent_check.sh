#!/usr/bin/env bash
# Fast, low-noise verification entrypoint for coding agents and CI.
# Usage: ./scripts/agent_check.sh [--json]
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

JSON_MODE=0
if [[ "${1:-}" == "--json" ]]; then
    JSON_MODE=1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

RESULTS_FILE="${TMP_DIR}/results.tsv"
: > "${RESULTS_FILE}"
OVERALL_RC=0

run_step() {
    local name="$1"
    shift
    local out_file="${TMP_DIR}/${name}.log"
    local start_ts end_ts rc
    start_ts="$(date +%s)"
    set +e
    "$@" > "${out_file}" 2>&1
    rc=$?
    set -e
    end_ts="$(date +%s)"
    printf '%s\t%s\t%s\t%s\n' "${name}" "${rc}" "$((end_ts - start_ts))" "${out_file}" >> "${RESULTS_FILE}"
    if [[ "${rc}" -ne 0 ]]; then
        OVERALL_RC=1
    fi
    if [[ "${JSON_MODE}" -eq 0 ]]; then
        if [[ "${rc}" -eq 0 ]]; then
            echo "[PASS] ${name} ($((end_ts - start_ts))s)"
        else
            echo "[FAIL] ${name} (rc=${rc})" >&2
            sed -n '1,80p' "${out_file}" >&2
        fi
    fi
}

run_step "config_schema" python3 scripts/validate_configs.py
run_step "unit_tests" python3 -m unittest discover -s test
run_step "pre_release_check" bash scripts/pre_release_check.sh
run_step "shell_syntax" bash -n build.sh stage.sh cache.sh scripts/pre_release_check.sh scripts/prepare_layer9.sh scripts/agent_check.sh config/layers/4-nvidia-cuda-torch/install/install.sh config/layers/9-ascend-release/install/install.sh
run_step "dry_run_plan" bash -c './build.sh --dry-run --device a2 npu | python3 -m json.tool >/dev/null'

if [[ "${JSON_MODE}" -eq 1 ]]; then
    python3 - "${RESULTS_FILE}" "${OVERALL_RC}" << 'PY'
import json, pathlib, sys
rows = []
for line in pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    name, rc, dur, log_path = line.split("\t", 3)
    rc_int = int(rc)
    entry = {"check": name, "status": "pass" if rc_int == 0 else "fail", "rc": rc_int, "duration_seconds": int(dur)}
    if rc_int != 0:
        entry["output_tail"] = pathlib.Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
    rows.append(entry)
print(json.dumps({"overall": "pass" if int(sys.argv[2]) == 0 else "fail", "checks": rows}, ensure_ascii=False, indent=2))
PY
fi

exit "${OVERALL_RC}"
