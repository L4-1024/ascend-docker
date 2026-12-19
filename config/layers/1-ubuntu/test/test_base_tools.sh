#!/usr/bin/env bash
# Layer 1 smoke test: uv, rust toolchain (rustc/cargo), nodejs
set -euo pipefail

echo "=== Layer 1: Testing base tools ==="

# uv
if command -v uv &>/dev/null; then
    echo "✅ uv: $(uv --version)"
else
    echo "❌ uv not found" >&2
    exit 1
fi

# rust toolchain (rustc/cargo; rustup 管理器未装入镜像，仅预装 stable 工具链)
if command -v rustc &>/dev/null && command -v cargo &>/dev/null; then
    echo "✅ rustc: $(rustc --version)"
    echo "✅ cargo: $(cargo --version)"
else
    echo "❌ rustc/cargo not found" >&2
    exit 1
fi

# node / npm
if command -v node &>/dev/null; then
    echo "✅ node: $(node --version)"
    echo "✅ npm: $(npm --version)"
else
    echo "❌ node not found" >&2
    exit 1
fi

# jq / yq
if command -v jq &>/dev/null; then
    echo "✅ jq: $(jq --version)"
else
    echo "❌ jq not found" >&2
    exit 1
fi

if command -v yq &>/dev/null; then
    echo "✅ yq: $(yq --version)"
else
    echo "❌ yq not found" >&2
    exit 1
fi

echo "=== Layer 1: All base tools OK ==="
