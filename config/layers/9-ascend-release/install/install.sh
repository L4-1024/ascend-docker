#!/usr/bin/env bash
# Layer 9: Ascend-Release installer
# Supports:
#   1) Declarative manifest.json mode (when ${STAGE_DIR}/manifest.json is present)
#   2) Legacy latest.txt patch mode (backward-compatible fallback)
set -euo pipefail

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
MANIFEST_FILE="${STAGE_DIR}/manifest.json"

if [[ -f "${MANIFEST_FILE}" ]]; then
    echo "=== Layer 9 (Declarative Manifest Mode): ${MANIFEST_FILE} ==="
    ASSETS_DIR="${STAGE_DIR}/assets"
    if [[ ! -d "${ASSETS_DIR}" && -d "${STAGE_DIR}/v491_assets" ]]; then
        ASSETS_DIR="${STAGE_DIR}/v491_assets"
    fi

    PY="$(python3 -c "import json; print(json.load(open('${MANIFEST_FILE}'))['python'])")"
    SITE_PKGS="$(python3 -c "import json; print(json.load(open('${MANIFEST_FILE}'))['site_packages'])")"
    CANN_ROOT="$(python3 -c "import json; print(json.load(open('${MANIFEST_FILE}'))['cann_root'])")"
    export PATH="$(dirname "${PY}"):${PATH}"

    # 1. Remove blacklisted packages
    while IFS= read -r glob; do
        [[ -z "${glob}" ]] && continue
        rm -rf "${SITE_PKGS}"/${glob}
    done < <(python3 - "${MANIFEST_FILE}" << 'PY'
import json, sys
for pkg in json.load(open(sys.argv[1])).get("remove_packages", []):
    for g in pkg.get("purge_globs", []):
        print(g)
PY
    )

    # 2. Clean & reinstall pinned packages (e.g. scipy)
    while IFS='|' read -r name ver globs; do
        [[ -z "${name}" ]] && continue
        for g in ${globs}; do
            rm -rf "${SITE_PKGS}"/${g}
        done
        uv pip install --python "${PY}" --no-deps --force-reinstall "${name}==${ver}"
    done < <(python3 - "${MANIFEST_FILE}" << 'PY'
import json, sys
for pkg in json.load(open(sys.argv[1])).get("reinstall_clean", []):
    print(f"{pkg['name']}|{pkg['version']}|{' '.join(pkg.get('purge_globs', []))}")
PY
    )

    # 3. Install verified local wheels (no-deps)
    mapfile -t NODEPS_WHLS < <(python3 - "${MANIFEST_FILE}" "${ASSETS_DIR}" "${DEVICE:-}" "${TARGETARCH:-}" << 'PY'
import json, os, sys
dev, arch = sys.argv[3], sys.argv[4]
for item in json.load(open(sys.argv[1])).get("local_wheels_nodeps", []):
    if dev and item.get("devices") and dev not in item["devices"]:
        continue
    if arch and item.get("arches") and arch not in item["arches"]:
        continue
    print(os.path.join(sys.argv[2], item["file"]))
PY
    )
    if [[ ${#NODEPS_WHLS[@]} -gt 0 ]]; then
        uv pip install --python "${PY}" --no-deps --force-reinstall "${NODEPS_WHLS[@]}"
    fi

    # 4. Install verified local wheels with lightweight deps (respecting npu-exclude.txt)
    mapfile -t DEPS_WHLS < <(python3 - "${MANIFEST_FILE}" "${ASSETS_DIR}" "${DEVICE:-}" "${TARGETARCH:-}" << 'PY'
import json, os, sys
dev, arch = sys.argv[3], sys.argv[4]
for item in json.load(open(sys.argv[1])).get("local_wheels_with_deps", []):
    if dev and item.get("devices") and dev not in item["devices"]:
        continue
    if arch and item.get("arches") and arch not in item["arches"]:
        continue
    print(os.path.join(sys.argv[2], item["file"]))
PY
    )
    if [[ ${#DEPS_WHLS[@]} -gt 0 ]]; then
        uv pip install --python "${PY}" --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt" "${DEPS_WHLS[@]}"
    fi

    # 5. Install / build CANN custom operator packages
    set +u
    source "${CANN_ROOT}/set_env.sh"
    set -u
    echo "ASCEND_OPP_PATH=${ASCEND_OPP_PATH}"

    while IFS='|' read -r vendor op_type rel_file subdir; do
        [[ -z "${vendor}" ]] && continue
        src_file="${ASSETS_DIR}/${rel_file}"
        if [[ "${op_type}" == "run" ]]; then
            cp "${src_file}" "/tmp/${vendor}.run"
            chmod +x "/tmp/${vendor}.run"
            bash "/tmp/${vendor}.run" --quiet
            rm -f "/tmp/${vendor}.run"
        elif [[ "${op_type}" == "source_tar_gz" ]]; then
            build_dir="/tmp/${vendor}_build"
            rm -rf "${build_dir}" && mkdir -p "${build_dir}"
            tar -xzf "${src_file}" -C "${build_dir}"
            pushd "${build_dir}/${subdir}" >/dev/null
            sed -i "s|/usr/local/Ascend/ascend-toolkit/latest|${CANN_ROOT}|g" CMakePresets.json
            sed -i "s|\"value\": \"python3\"|\"value\": \"${PY}\"|g" CMakePresets.json
            export PATH="/opt/mamba/bin:${PATH}"
            chmod +x build.sh cmake/util/*.sh scripts/*.sh cmake/util/makeself/makeself.sh 2>/dev/null || true
            bash build.sh
            OP_RUN=$(ls build_out/custom_opp_*.run | head -n 1)
            chmod +x "${OP_RUN}"
            bash "${OP_RUN}" --quiet
            popd >/dev/null
            rm -rf "${build_dir}"
        fi
    done < <(python3 - "${MANIFEST_FILE}" "${DEVICE:-}" "${TARGETARCH:-}" << 'PY'
import json, sys
dev, arch = sys.argv[2], sys.argv[3]
for op in json.load(open(sys.argv[1])).get("custom_ops", []):
    if dev and op.get("devices") and dev not in op["devices"]:
        continue
    if arch and op.get("arches") and arch not in op["arches"]:
        continue
    print(f"{op['vendor']}|{op['type']}|{op['file']}|{op.get('subdir', '')}")
PY
    )

    # 6. Build-time CPU-safe verification gate
    VERIFY_SCRIPT="${STAGE_DIR}/scripts/verify_image.py"
    if [[ -f "${VERIFY_SCRIPT}" ]]; then
        "${PY}" "${VERIFY_SCRIPT}" --mode build-cpu --manifest "${MANIFEST_FILE}" --device "${DEVICE:-}" --arch "${TARGETARCH:-}"
    fi

    mkdir -p /opt/pip /opt/smoke-tests /usr/local/bin
    /opt/mamba/bin/pip freeze > /opt/pip/pip.txt
    echo "=== Layer 9 (Declarative Manifest Mode): Complete ==="
    exit 0
fi

# Legacy latest.txt patch fallback
echo "=== Layer 9: Applying latest patches (legacy mode) ==="
latest_file="${REQUIREMENTS_DIR}/latest.txt"
patch_file="/tmp/latest-requirements/all.txt"
rm -rf /tmp/latest-requirements && mkdir -p /tmp/latest-requirements
: > "${patch_file}"

if [ -s "${latest_file}" ] && grep -Ev '^\s*(#|$)' "${latest_file}" >/dev/null; then
    awk -v out="${patch_file}" '
        /^[[:space:]]*(#|$)/ { next }
        /^\[[^]]+\][[:space:]]*$/ { next }
        { print >> out }' "${latest_file}"
    if grep -Ev '^\s*(#|$)' "${patch_file}" >/dev/null; then
        uv pip install --python "/opt/mamba/bin/python" \
            -r "${patch_file}" \
            --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt"
    else
        echo "No latest patch requirements to install"
    fi
else
    echo "No latest patch requirements to install"
fi

mkdir -p /opt/pip /opt/smoke-tests /usr/local/bin
/opt/mamba/bin/pip freeze > /opt/pip/pip.txt
echo "=== Layer 9: Latest patches applied ==="
