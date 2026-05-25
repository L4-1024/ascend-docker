ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder \
    MAMBA_INFER=ascend-infer

# Refresh only the small patch manifest from the current build context.
# Layer 10 is intentionally a thin release patch layer over the existing Python environments.
COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/10-ascend-latest/latest.txt ${REQUIREMENTS_DIR}/latest.txt

SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

RUN mkdir -p /opt/requirements && \
    for env in ascend-torch ascend-mind ${MAMBA_INFER}; do \
        /opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}-base.txt; \
    done

RUN set -eux; \
    latest_file="${REQUIREMENTS_DIR}/latest.txt"; \
    patch_dir="/tmp/latest-requirements"; \
    envs="ascend-torch ascend-mind ${MAMBA_INFER}"; \
    rm -rf "${patch_dir}" && mkdir -p "${patch_dir}"; \
    for env in ${envs}; do : > "${patch_dir}/${env}.txt"; done; \
    : > "${patch_dir}/all.txt"; \
    if [ -s "${latest_file}" ] && grep -Ev '^\s*(#|$)' "${latest_file}" >/dev/null; then \
        awk -v out="${patch_dir}" -v env_list="${envs}" '\
            BEGIN { split(env_list, envs, " "); current = "all" } \
            /^[[:space:]]*(#|$)/ { next } \
            /^\[[^]]+\][[:space:]]*$/ { \
                section = $0; \
                gsub(/^[[:space:]]*\[/, "", section); \
                gsub(/\][[:space:]]*$/, "", section); \
                current = section; \
                next; \
            } \
            { \
                if (current == "all") { \
                    print $0 >> out "/all.txt"; \
                } else { \
                    valid = 0; \
                    if (current == "all") valid = 1; \
                    for (i in envs) { if (current == envs[i]) valid = 1 } \
                    if (!valid) { \
                        printf("unknown latest.txt environment section: [%s]\n", current) > "/dev/stderr"; \
                        exit 1; \
                    } \
                    print $0 >> out "/" current ".txt"; \
                } \
            }' "${latest_file}"; \
        for env in ${envs}; do \
            cat "${patch_dir}/all.txt" >> "${patch_dir}/${env}.txt"; \
            if grep -Ev '^\s*(#|$)' "${patch_dir}/${env}.txt" >/dev/null; then \
                uv pip install --python "/opt/mamba/envs/${env}/bin/python" \
                    -r "${patch_dir}/${env}.txt" \
                    --exclude "${REQUIREMENTS_DIR}/exclude.txt"; \
            else \
                echo "No latest patch requirements to install for ${env}"; \
            fi; \
        done; \
    else \
        echo "No latest patch requirements to install"; \
    fi && \
    for env in ${envs}; do \
        /opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}.txt; \
    done

COPY smoke_tests/ascend_container_smoke.py /opt/ascend-smoke/ascend_container_smoke.py
COPY smoke_tests/ascend-container-smoke /usr/local/bin/ascend-container-smoke

RUN chmod 755 /usr/local/bin/ascend-container-smoke /opt/ascend-smoke/ascend_container_smoke.py

RUN mkdir -p /etc/Ascend
COPY tmp/image.info /etc/Ascend/image.info
COPY tmp/ascend_install.md /opt/ascend_install.md
LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
