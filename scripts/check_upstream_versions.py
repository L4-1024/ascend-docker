#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检查 config/artifacts/*/software.json 中各项目相对上游的最新版本。

读取每个项目的 version_source 探针规格，拉取上游最新版本，与 software.json
里 version 字段 `${VAR:-default}` 的 default（当前 pin 值）比对，产出：
  - reports/versions.md   人工查看的版本漂移表
  - reports/versions.json 机器消费的结构化结果

支持的 version_source.type:
  github_releases  优先 /releases/latest（不含预发布）；include_prerelease=true 时取 /releases 首条
  github_tags      取 /tags 中最高 semver
  gitee_tags       取 gitee tags 中最高 semver
  pypi             取 pypi.org 的 info.version
  gitcode_tags     取 gitcode tags（需环境变量 GITCODE_TOKEN）
  manual           不自动拉取，列入 manual 段

环境变量:
  GITHUB_TOKEN     可选，提高 GitHub API 限流额度
  GITCODE_TOKEN    gitcode_tags 必需
  HTTP_TIMEOUT     请求超时秒数，默认 15
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
import urllib.error
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = REPO_ROOT / "config" / "artifacts"
REPORTS_DIR = REPO_ROOT / "reports"
TIMEOUT = int(os.environ.get("HTTP_TIMEOUT", "15"))

# version 字段里的 `${VAR:-default}` → 取 default
PIN_RE = re.compile(r"\$\{[^}]*?:-(.+?)\}")


# --------------------------------------------------------------------------- #
# 版本解析与比较
# --------------------------------------------------------------------------- #
def parse_ver(v: str):
    """返回可比较的元组；非 semver 也能降级比较。release > prerelease。"""
    v = (v or "").strip().lstrip("vV")
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(.*)$", v)
    if not m:
        return (-1, 0, 0, (0, v))
    maj, minr, pat, rest = m.groups()
    rest = rest or ""
    if rest:
        rest_clean = re.sub(r"^[-_.+]+", "", rest)
        pre = (0, rest_clean)
    else:
        pre = (1, "")
    return (int(maj), int(minr or 0), int(pat or 0), pre)


def has_prerelease(v: str) -> bool:
    v = (v or "").strip().lstrip("vV")
    m = re.match(r"^\d+(?:\.\d+)?(?:\.\d+)?(.*)$", v)
    return bool(m and m.group(1))


def looks_like_version(v: str) -> bool:
    v = (v or "").strip().lstrip("vV")
    return bool(re.match(r"^\d+\.\d+", v))


def strip_prefix(v: str, spec: dict) -> str:
    v = (v or "").strip()
    if spec.get("strip_prefix"):
        if v.startswith(spec["strip_prefix"]):
            v = v[len(spec["strip_prefix"]):]
    return v.lstrip("vV")


def pick_latest(tags, spec: dict):
    """从 tag 名列表里挑最高版本；include_prerelease=False 时过滤预发布。"""
    include_pre = bool(spec.get("include_prerelease"))
    cands = []
    for t in tags:
        name = strip_prefix(t, spec)
        if not looks_like_version(name):
            continue
        if not include_pre and has_prerelease(name):
            continue
        cands.append(name)
    if not cands:
        return None
    return max(cands, key=parse_ver)


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def http_get_json(url: str, headers: dict | None = None, timeout: int = TIMEOUT):
    req = urllib.request.Request(url, headers={
        "User-Agent": "ascend-docker-version-checker",
        "Accept": "application/json",
        **(headers or {}),
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def github_headers() -> dict:
    h = {}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


# --------------------------------------------------------------------------- #
# 各 source 类型拉取
# --------------------------------------------------------------------------- #
def fetch_github_releases(spec: dict):
    repo = spec["repo"]
    if spec.get("include_prerelease"):
        data = http_get_json(
            f"https://api.github.com/repos/{repo}/releases?per_page=1",
            github_headers(),
        )
        if isinstance(data, list) and data:
            return strip_prefix(data[0].get("tag_name", ""), spec)
        return None
    try:
        data = http_get_json(
            f"https://api.github.com/repos/{repo}/releases/latest",
            github_headers(),
        )
        return strip_prefix(data.get("tag_name", ""), spec)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # 无 release，退回 tags
            return fetch_github_tags(spec)
        raise


def fetch_github_tags(spec: dict):
    repo = spec["repo"]
    data = http_get_json(
        f"https://api.github.com/repos/{repo}/tags?per_page=100",
        github_headers(),
    )
    if not isinstance(data, list):
        return None
    return pick_latest([t.get("name", "") for t in data], spec)


def fetch_gitee_tags(spec: dict):
    repo = spec["repo"]
    data = http_get_json(
        f"https://gitee.com/api/v5/repos/{repo}/tags?per_page=100"
    )
    if not isinstance(data, list):
        return None
    return pick_latest([t.get("name", "") for t in data], spec)


def fetch_pypi(spec: dict):
    name = spec["name"]
    # pypi.org 的完整 JSON 较大（torch 等可达数十 MB），超时则回退到清华镜像。
    last_err = None
    for base, timeout in (("https://pypi.org/pypi", 30),
                          ("https://pypi.tuna.tsinghua.edu.cn/pypi", 20)):
        try:
            data = http_get_json(f"{base}/{name}/json", timeout=timeout)
            v = data.get("info", {}).get("version", "")
            if v:
                return strip_prefix(v, spec)
        except Exception as e:  # noqa: BLE001
            last_err = e
            continue
    if last_err:
        raise last_err
    return None


def fetch_gitcode_tags(spec: dict):
    # gitcode 的 /tags 端点可匿名访问；如配置了 GITCODE_TOKEN 则带上以提高限流。
    repo = spec["repo"]
    headers = {}
    tok = os.environ.get("GITCODE_TOKEN")
    if tok:
        headers["private-token"] = tok
    data = http_get_json(
        f"https://gitcode.com/api/v5/repos/{repo}/tags?per_page=100",
        headers,
    )
    if not isinstance(data, list):
        return None
    return pick_latest([t.get("name", "") for t in data], spec)


FETCHERS = {
    "github_releases": fetch_github_releases,
    "github_tags": fetch_github_tags,
    "gitee_tags": fetch_gitee_tags,
    "pypi": fetch_pypi,
    "gitcode_tags": fetch_gitcode_tags,
}


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def parse_pin(version_field: str) -> str | None:
    """${VAR:-default} → default；无变量则原样返回。"""
    if not version_field:
        return None
    m = PIN_RE.search(version_field)
    if m:
        return m.group(1)
    if "${" in version_field:  # 变量无默认值
        return None
    return version_field


def classify(pin: str | None, latest: str | None) -> str:
    if latest is None:
        return "error"
    if not pin or pin == "latest" or pin == "stable":
        return "no_pin"
    pn = pin.lstrip("vV")
    ln = latest.lstrip("vV")
    if pn == ln:
        return "up_to_date"
    try:
        if parse_ver(pin) < parse_ver(latest):
            return "behind"
        return "ahead"
    except Exception:
        return "unknown"


def collect():
    rows = []
    for sw_path in sorted(ARTIFACTS_DIR.glob("*/software.json")):
        layer = sw_path.parent.name
        with open(sw_path, encoding="utf-8") as f:
            data = json.load(f)
        for name, spec in data.items():
            if name.startswith("_"):
                continue
            vs = spec.get("version_source") or {}
            row = {
                "layer": layer,
                "project": name,
                "method": spec.get("method"),
                "homepage": spec.get("homepage"),
                "pin": parse_pin(spec.get("version", "")),
                "latest": None,
                "source_type": vs.get("type"),
                "status": None,
                "note": vs.get("note"),
                "error": None,
            }
            if vs.get("type") == "manual" or not vs:
                row["status"] = "manual"
                rows.append(row)
                continue
            fetcher = FETCHERS.get(vs["type"])
            if not fetcher:
                row["status"] = "error"
                row["error"] = f"unknown source type: {vs.get('type')}"
                rows.append(row)
                continue
            try:
                latest = fetcher(vs)
                row["latest"] = latest
                row["status"] = classify(row["pin"], latest)
                if latest is None:
                    row["error"] = "no parseable version found upstream"
            except Exception as e:  # noqa: BLE001
                row["status"] = "blocked" if "GITCODE_TOKEN" in str(e) else "error"
                row["error"] = str(e)
            rows.append(row)
    return rows


STATUS_ORDER = {
    "behind": 0, "ahead": 1, "error": 2, "blocked": 3,
    "unknown": 4, "no_pin": 5, "up_to_date": 6, "manual": 7,
}
STATUS_ICON = {
    "behind": "⬇️", "ahead": "⬆️", "up_to_date": "✅", "no_pin": "➖",
    "manual": "✋", "blocked": "🔒", "error": "❌", "unknown": "❓",
}


def write_markdown(rows, path: Path):
    rows = sorted(rows, key=lambda r: (STATUS_ORDER.get(r["status"], 9), r["layer"], r["project"]))
    lines = ["# 上游版本漂移报告", "",
             f"共 {len(rows)} 个项目。", ""]
    sections = {
        "behind": "## ⬇️ 落后上游（建议升级）",
        "ahead": "## ⬆️ 领先上游（pin 比上游还新？需确认）",
        "no_pin": "## ➖ 未固定版本（pin=latest/stable）",
        "up_to_date": "## ✅ 已是最新",
        "blocked": "## 🔒 暂不可自动检查",
        "error": "## ❌ 检查出错",
        "manual": "## ✋ 需人工跟踪",
        "unknown": "## ❓ 无法比较",
    }
    order = ["behind", "ahead", "no_pin", "blocked", "error", "unknown", "up_to_date", "manual"]
    for st in order:
        subset = [r for r in rows if r["status"] == st]
        if not subset:
            continue
        lines.append(sections[st])
        lines.append("")
        lines.append("| 项目 | 层 | 当前 pin | 上游最新 | 主页 | 说明 |")
        lines.append("|---|---|---|---|---|---|")
        for r in subset:
            pin = r["pin"] or "—"
            latest = r["latest"] or "—"
            note = r["error"] or r["note"] or ""
            lines.append(
                f"| `{r['project']}` | {r['layer']} | `{pin}` | `{latest}` | "
                f"[homepage]({r['homepage'] or ''}) | {note} |"
            )
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    rows = collect()
    REPORTS_DIR.mkdir(exist_ok=True)
    write_markdown(rows, REPORTS_DIR / "versions.md")
    (REPORTS_DIR / "versions.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # 控制台摘要
    from collections import Counter
    counts = Counter(r["status"] for r in rows)
    print(f"已检查 {len(rows)} 个项目，写入 {REPORTS_DIR/'versions.md'}")
    for st in ["behind", "ahead", "up_to_date", "no_pin", "manual", "blocked", "error", "unknown"]:
        if counts.get(st):
            print(f"  {STATUS_ICON.get(st,'')} {st}: {counts[st]}")
    # 打印落后项
    behind = [r for r in rows if r["status"] == "behind"]
    if behind:
        print("\n落后上游：")
        for r in sorted(behind, key=lambda x: (x["layer"], x["project"])):
            print(f"  {r['layer']}/{r['project']}: {r['pin']} -> {r['latest']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
