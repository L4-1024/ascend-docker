ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG SOURCE_ARTIFACT=place_holder
ARG CANN_VERSION=place_holder
ARG PYTHON_VERSION=place_holder
ARG MAMBA_ENV=ascend-torch
ARG TORCH_VERSION=place_holder
ARG TORCH_NPU_VERSION=place_holder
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
    mamba clean -a -y

COPY config/artifacts/ /usr/local/share/source-artifacts/
COPY config/requirements/common/* /tmp/requirements/
COPY config/requirements/4-ascend-torch/* /tmp/requirements/
COPY config/requirements/9-ascend-infer/* /tmp/requirements/

RUN --mount=from=host_tmp,target=/host_tmp,readonly <<'BASH'
set -euo pipefail
mamba run -n "${MAMBA_ENV}" /bin/bash -o pipefail <<'INNER'
set -euo pipefail
export CMAKE_PREFIX_PATH="${CMAKE_PREFIX_PATH:-}"
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"
export PYTHONPATH="${PYTHONPATH:-}"
export ZSH_VERSION="${ZSH_VERSION:-}"
export TORCH_NPU_VERSION="${TORCH_NPU_VERSION:-}"
source_ascend_env() {
  local env_file="$1"
  if [ -f "${env_file}" ]; then
    set +u
    source "${env_file}"
    set -u
  fi
}
source_ascend_env /usr/local/Ascend/ascend-toolkit/set_env.sh
source_ascend_env /usr/local/Ascend/nnal/atb/set_env.sh
source_ascend_env /usr/local/Ascend/nnal/asdsip/set_env.sh
if [ "${TARGETARCH}" = "amd64" ]; then export CANN_ARCH_DIR=x86_64-linux; else export CANN_ARCH_DIR=aarch64-linux; fi
export LD_LIBRARY_PATH=/opt/mamba/envs/${MAMBA_ENV}/lib:/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64:${LD_LIBRARY_PATH:-}
mkdir -p "${OUT_DIR}" "${WORKSPACE}"
python - <<'PY'
import json
import os
import shlex
import subprocess
import sys
import traceback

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
status_root = os.path.join(out_root, ".source-status")
os.makedirs(status_root, exist_ok=True)


def run_checked(args, artifact, phase, env=None):
    printable = " ".join(shlex.quote(str(arg)) for arg in args)
    print(f"[source-artifact:{artifact}] {phase}: {printable}", flush=True)
    result = subprocess.run(args, env=env)
    if result.returncode != 0:
        print(
            f"[source-artifact:{artifact}] failed during {phase}: exit={result.returncode}",
            file=sys.stderr,
            flush=True,
        )
        raise subprocess.CalledProcessError(result.returncode, args)


def source_checkout_env():
    env = os.environ.copy()
    env.setdefault("GIT_LFS_SKIP_SMUDGE", "1")
    return env


def write_status(name, status, phase, message=""):
    status_path = os.path.join(status_root, f"{name}.json")
    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "name": name,
                "status": status,
                "phase": phase,
                "message": message,
            },
            f,
            ensure_ascii=False,
        )


for item in manifest:
    name = item["name"]
    phase = "prepare"
    try:
        source_dir = os.path.join(workspace, "source", name)
        out_dir = os.path.join(out_root, name)
        phase = "clean"
        run_checked(["rm", "-rf", source_dir, out_dir], name, phase)
        os.makedirs(out_dir, exist_ok=True)

        clone_args = ["git", "clone"]
        if item.get("depth"):
            clone_args.extend(["--depth", str(item["depth"])])
        if item.get("ref"):
            clone_args.extend(["-b", item["ref"]])
        clone_args.extend([item["repo"], source_dir])
        phase = "clone"
        run_checked(clone_args, name, phase, env=source_checkout_env())

        script = os.path.join(share_root, item["script"])
        phase = "chmod"
        run_checked(["chmod", "+x", script], name, phase)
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
        phase = "build"
        run_checked([script], name, phase, env=env)
        write_status(name, "ok", phase)
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        print(f"[source-artifact:{name}] failed; preserving other artifact outputs: {message}", file=sys.stderr, flush=True)
        traceback.print_exc()
        write_status(name, "failed", phase, message)
PY
INNER
BASH

FROM scratch AS output
COPY --from=builder /out/ /
