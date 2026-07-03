#!/usr/bin/env bash
# Layer 1 smoke test: uv, rustup, nodejs
set -euo pipefail

echo "=== Layer 1: Testing base tools ==="

# uv
if command -v uv &>/dev/null; then
    echo "✅ uv: $(uv --version)"
else
    echo "❌ uv not found" >&2
    exit 1
fi

# rustup / cargo
if command -v rustup &>/dev/null; then
    echo "✅ rustup: $(rustup --version | head -1)"
else
    echo "❌ rustup not found" >&2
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

echo "=== Layer 1: All base tools OK ==="
