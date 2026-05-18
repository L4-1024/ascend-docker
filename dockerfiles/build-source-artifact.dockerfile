
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG SOURCE_ARTIFACT=place_holder
ARG CANN_VERSION=place_holder
ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=ascend-torch
ARG TORCH_VERSION=place_holder
ARG MINDIE_VERSION=place_holder
ARG DEVICE=place_holder
ARG SOURCE_ARTIFACT_VERSION=place_holder
ARG SOURCE_ARTIFACT_SCRIPT=place_holder
ARG SOURCE_REPO=place_holder
ARG SOURCE_REF=
ARG SOURCE_DEPTH=
ARG SOURCE_ARTIFACT_MANIFEST=

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ENV WORKSPACE=/workspace
ENV SOURCE_DIR=/workspace/source
ENV OUT_DIR=/out
ENV MAMBA_INSTALL_PATH=/opt/mamba
ENV PATH=${MAMBA_INSTALL_PATH}/bin:${PATH}

RUN command -v uv >/dev/null && \
    command -v mamba >/dev/null && \
    if ! mamba env list | awk '{print $1}' | grep -qx "${MAMBA_ENV}"; then \
      mamba create -n ${MAMBA_ENV} --clone base -y; \
    fi && \
    mamba run -n ${MAMBA_ENV} python -c "import sys; assert sys.version_info[:2] == tuple(map(int, '${PYTHON_VERSION}'.split('.')[:2]))" && \
    mamba clean -a -y

COPY config/artifacts/ /usr/local/share/source-artifacts/
COPY requirements/* /tmp/requirements/

RUN <<'BASH'
set -euo pipefail
mamba run -n "${MAMBA_ENV}" /bin/bash -o pipefail <<'INNER'
set -euo pipefail
if [ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ]; then source /usr/local/Ascend/ascend-toolkit/set_env.sh; fi
if [ -f /usr/local/Ascend/nnal/atb/set_env.sh ]; then source /usr/local/Ascend/nnal/atb/set_env.sh; fi
if [ -f /usr/local/Ascend/nnal/asdsip/set_env.sh ]; then source /usr/local/Ascend/nnal/asdsip/set_env.sh; fi
if [ "${TARGETARCH}" = "amd64" ]; then export CANN_ARCH_DIR=x86_64-linux; else export CANN_ARCH_DIR=aarch64-linux; fi
export LD_LIBRARY_PATH=/opt/mamba/envs/${MAMBA_ENV}/lib:/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64:${LD_LIBRARY_PATH:-}
mkdir -p "${OUT_DIR}" "${WORKSPACE}"
python - <<'PY'
import json
import os
import shlex
import subprocess

manifest_text = os.environ.get("SOURCE_ARTIFACT_MANIFEST", "")
if manifest_text:
    manifest = json.loads(manifest_text)
else:
    manifest = [{
        "name": os.environ["SOURCE_ARTIFACT"],
        "version": os.environ["SOURCE_ARTIFACT_VERSION"],
        "script": os.environ["SOURCE_ARTIFACT_SCRIPT"],
        "repo": os.environ["SOURCE_REPO"],
        "ref": os.environ.get("SOURCE_REF", ""),
        "depth": os.environ.get("SOURCE_DEPTH", ""),
    }]

workspace = os.environ["WORKSPACE"]
out_root = os.environ["OUT_DIR"]
share_root = "/usr/local/share/source-artifacts"

for item in manifest:
    name = item["name"]
    source_dir = os.path.join(workspace, "source", name)
    out_dir = os.path.join(out_root, name)
    subprocess.run(["rm", "-rf", source_dir, out_dir], check=True)
    os.makedirs(out_dir, exist_ok=True)

    clone_args = ["git", "clone"]
    if item.get("depth"):
        clone_args.extend(["--depth", str(item["depth"])])
    if item.get("ref"):
        clone_args.extend(["-b", item["ref"]])
    clone_args.extend([item["repo"], source_dir])
    subprocess.run(clone_args, check=True)

    script = os.path.join(share_root, item["script"])
    subprocess.run(["chmod", "+x", script], check=True)
    env = os.environ.copy()
    env.update({
        "SOURCE_ARTIFACT": name,
        "SOURCE_ARTIFACT_VERSION": item["version"],
        "SOURCE_ARTIFACT_SCRIPT": item["script"],
        "SOURCE_REPO": item["repo"],
        "SOURCE_REF": item.get("ref", ""),
        "SOURCE_DEPTH": str(item.get("depth", "")),
        "SOURCE_DIR": source_dir,
        "OUT_DIR": out_dir,
    })
    print(f"building source artifact {name}: {shlex.quote(item['repo'])}", flush=True)
    subprocess.run([script], check=True, env=env)
PY
INNER
BASH

FROM scratch AS output
COPY --from=builder /out/ /
