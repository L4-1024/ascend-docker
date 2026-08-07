#!/usr/bin/env bash
# Layer 3 smoke test: npm global packages
# 覆盖本层 Dockerfile 中安装的全部全局 npm 包（见 dockerfiles/3-node.dockerfile）。
set -euo pipefail

echo "=== Layer 3: Testing Node.js global packages ==="

# 本层安装的全部软件：npm 包名 → 对应可执行命令
# 字段: "npm包名|可执行命令名"
SOFTWARE=(
    "prebuild-install|prebuild-install"
    "wstunnel|wstunnel"
    "pm2|pm2"
    "@openai/codex|codex"
    "@anthropic-ai/claude-code|claude"
    "@musistudio/claude-code-router|ccr"
    "opencode-ai|opencode"
    "opencode-cron|opencode-cron"
)

# 全局 node_modules 根目录（包真正落盘的位置）
NPM_GLOBAL_ROOT="$(npm root -g 2>/dev/null || true)"
if [ -z "${NPM_GLOBAL_ROOT}" ] || [ ! -d "${NPM_GLOBAL_ROOT}" ]; then
    echo "❌ 无法确定 npm 全局目录 (npm root -g)" >&2
    exit 1
fi
echo "npm global root: ${NPM_GLOBAL_ROOT}"

fail=0

# 尽力获取版本号；任何失败都不得导致脚本退出（pipefail + set -e 下用 || true 兜底）
get_version() {
    local c="$1"
    # shellcheck disable=SC2086
    ${c} --version 2>/dev/null | head -1 || true
}

for entry in "${SOFTWARE[@]}"; do
    pkg="${entry%%|*}"
    cmd="${entry##*|}"

    # 1) 校验 npm 全局已安装该包（检查包目录，避免 npm ls 因 peer-dep 误报）
    if [ ! -d "${NPM_GLOBAL_ROOT}/${pkg}" ]; then
        echo "❌ ${pkg} 未安装到全局 node_modules" >&2
        fail=1
        continue
    fi

    # 2) 校验对应可执行命令在 PATH 中可用（Dockerfile 已软链到 /usr/local/bin）
    if ! command -v "${cmd}" >/dev/null 2>&1; then
        echo "❌ ${pkg}: 可执行命令 '${cmd}' 未找到" >&2
        fail=1
        continue
    fi

    # 3) 打印版本（尽力而为，失败不致命）
    ver="$(get_version "${cmd}")"
    ver="${ver//$'\r'/}"   # 去除可能的回车符
    if [ -n "${ver}" ]; then
        echo "✅ ${pkg} (${cmd}): ${ver}"
    else
        echo "✅ ${pkg} (${cmd}): 可用"
    fi
done

if [ "${fail}" -ne 0 ]; then
    echo "=== Layer 3: Node.js packages FAILED ===" >&2
    exit 1
fi

echo "=== Layer 3: Node.js packages OK ==="
