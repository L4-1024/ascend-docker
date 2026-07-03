#!/usr/bin/env bash
# Layer 3 smoke test: npm global packages
set -euo pipefail

echo "=== Layer 3: Testing Node.js global packages ==="

# pm2
if command -v pm2 &>/dev/null; then
    echo "✅ pm2: $(pm2 --version)"
else
    echo "❌ pm2 not found" >&2
    exit 1
fi

# wstunnel
if command -v wstunnel &>/dev/null; then
    echo "✅ wstunnel available"
else
    echo "❌ wstunnel not found" >&2
    exit 1
fi

# codex
if command -v codex &>/dev/null; then
    echo "✅ codex available"
else
    echo "⚠️  codex not found (optional)"
fi

# claude
if command -v claude &>/dev/null; then
    echo "✅ claude available"
else
    echo "⚠️  claude not found (optional)"
fi

echo "=== Layer 3: Node.js packages OK ==="
