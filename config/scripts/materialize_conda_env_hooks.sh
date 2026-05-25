#!/usr/bin/env bash
set -euo pipefail

# Materialize conda activation hook symlinks inside an environment.
#
# Why this exists:
#   Some conda packages install activation/deactivation hooks as symlinks into
#   /opt/mamba/pkgs. Docker builder stages in this repository clone conda
#   environments and later copy only the environment directory plus selected
#   package-cache deltas into the runtime stage. If a hook remains a symlink to
#   a package-cache file that is not present in the final image, `conda activate`
#   fails while trying to source that missing target.
#
# What this script does:
#   For each symlink under etc/conda/activate.d and etc/conda/deactivate.d, copy
#   the resolved target file to a temporary file next to the hook and atomically
#   replace the symlink. The hook then travels with the environment directory
#   across Docker stages.
#
# Usage:
#   materialize_conda_env_hooks.sh /opt/mamba/envs/ascend-torch
#   materialize_conda_env_hooks.sh ascend-torch

usage() {
    echo "usage: $(basename "$0") <conda-env-path-or-name>" >&2
}

if [ "$#" -ne 1 ]; then
    usage
    exit 64
fi

env_ref="$1"
if [[ "$env_ref" == /* ]]; then
    env_path="$env_ref"
else
    mamba_root="${MAMBA_INSTALL_PATH:-/opt/mamba}"
    env_path="${mamba_root}/envs/${env_ref}"
fi

if [ ! -d "$env_path" ]; then
    echo "conda env does not exist: ${env_path}" >&2
    exit 66
fi

conda_hook_root="${env_path}/etc/conda"
if [ ! -d "$conda_hook_root" ]; then
    echo "conda env has no hook directory, nothing to materialize: ${env_path}"
    exit 0
fi

materialized=0
while IFS= read -r -d '' hook; do
    target="$(readlink -f "$hook" || true)"
    if [ -z "$target" ] || [ ! -f "$target" ]; then
        echo "conda hook symlink target is missing: hook=${hook} target=${target:-<unresolved>}" >&2
        exit 65
    fi

    tmp_hook="${hook}.tmp.$$"
    cp "$target" "$tmp_hook"
    chmod --reference="$target" "$tmp_hook" || true
    chown --reference="$hook" "$tmp_hook" || true
    mv "$tmp_hook" "$hook"
    materialized=$((materialized + 1))
done < <(
    find "$conda_hook_root" \
        \( -path '*/activate.d/*' -o -path '*/deactivate.d/*' \) \
        -type l -print0
)

echo "materialized ${materialized} conda hook symlink(s) for ${env_path}"
