ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    DEST_DESCRIPTION=place_holder \
    AUTHOR=place_holder \
    MAMBA_INFER=ascend-infer

LABEL name="${DEST_IMAGE}" \
      description="${DEST_DESCRIPTION}" \
      authors="${AUTHOR}"

COPY tmp/ascend_install.md /opt/ascend_install.md

# Refresh only the small patch manifest from the current build context.
# Layer 10 is intentionally a thin release patch layer over ascend-infer.
COPY requirements/latest.txt ${REQUIREMENTS_DIR}/latest.txt

SHELL ["mamba","run","-n","ascend-infer","/bin/bash", "-c"]

RUN if [ -s "${REQUIREMENTS_DIR}/latest.txt" ] && grep -Ev '^\s*(#|$)' "${REQUIREMENTS_DIR}/latest.txt" >/dev/null; then \
        uv pip install -r "${REQUIREMENTS_DIR}/latest.txt" --exclude "${REQUIREMENTS_DIR}/exclude.txt"; \
    else \
        echo "No latest patch requirements to install"; \
    fi && \
    mkdir -p /opt/requirements && \
    pip freeze > /opt/requirements/${MAMBA_INFER}-latest.txt
