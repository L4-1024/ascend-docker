#!/usr/bin/env bash
set -euo pipefail

# Materialize Python site-packages symlinks that point outside a cloned conda env.
#
# Conda clone may leave files in site-packages as symlinks to a package cache or
# to the source environment's package cache. Runtime stages copy only selected
# paths, so those external links can become dangling. Replace external links
# with real files/directories while the builder stage can still read them.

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

materialized=0
while IFS= read -r -d '' link_path; do
    target="$(readlink -f "$link_path" || true)"
    if [ -z "$target" ] || [ ! -e "$target" ]; then
        echo "site-packages symlink target is missing: link=${link_path} target=${target:-<unresolved>}" >&2
        exit 65
    fi

    case "$target" in
        "$env_path"/*)
            continue
            ;;
    esac

    tmp_path="${link_path}.tmp.$$"
    rm -rf "$tmp_path"
    cp -a "$target" "$tmp_path"
    rm -f "$link_path"
    mv "$tmp_path" "$link_path"
    materialized=$((materialized + 1))
done < <(
    find "$env_path"/lib/python*/site-packages \
        -type l -print0 2>/dev/null
)

echo "materialized ${materialized} external site-packages symlink(s) for ${env_path}"
