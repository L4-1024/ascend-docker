#!/usr/bin/env python3
"""Generate standardized GitCode/GitHub Release Notes from config/ and git history."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_global_tag(repo_root: Path) -> str:
    gcfg = _read_json(repo_root / "config/global-config.json")
    raw = gcfg["image_coordinates"]["global_tag"]["version"]
    m = re.search(r":-([^}]+)\}", raw)
    return m.group(1) if m else raw


def _git_commits(repo_root: Path, prev_tag: str | None) -> list[str]:
    rev_range = f"{prev_tag}..HEAD" if prev_tag else "-n 15"
    cmd = ["git", "-C", str(repo_root), "log", "--oneline"]
    if prev_tag:
        cmd.append(rev_range)
    else:
        cmd.extend(["-n", "15"])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def generate_markdown(repo_root: Path, version: str, prev_tag: str | None) -> str:
    manifest = _read_json(repo_root / "config/layers/9-ascend-release/manifest.json")
    cann_cfg = _read_json(repo_root / "config/layers/5-ascend-cann-torch/software.json")
    deps_cfg = _read_json(repo_root / "config/layers/6-infer-deps/software.json")
    infer_cfg = _read_json(repo_root / "config/layers/7-ascend-infer-engines/software.json")
    dev_cfg = _read_json(repo_root / "config/layers/8-ascend-device/software.json")

    def _ver(cfg: dict, key: str) -> str:
        val = cfg.get(key)
        if isinstance(val, dict):
            raw = str(val.get("version") or val.get("tag") or val.get("branch") or "—")
        else:
            raw = str(val) if val else "—"
        m = re.search(r":-([^}]+)\}", raw)
        return m.group(1) if m else raw

    lines: list[str] = [
        f"# 灵镜 (`ascend-docker`) {version} Release Notes",
        "",
        f"> **推荐拉取地址（Ascend A2 / A3 / A5，`linux/amd64` + `linux/arm64` 双架构统一 Index）**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{{a2,a3,a5}}-ubuntu:{version}`",
        "",
        "## 1. 核心软件栈矩阵（SSOT）",
        "",
        "| 类别 | 组件 | 版本 / 标识 |",
        "| :--- | :--- | :--- |",
        f"| 基础系统 | Ubuntu / Python | `24.04` / `3.13` (`/opt/mamba`) |",
        f"| 昇腾底层 | CANN | `{_ver(cann_cfg, 'cann_common')}` |",
        f"| 深度学习框架 | PyTorch / torch-npu / torchvision | `{_ver(cann_cfg, 'torch')}+cpu` / `{_ver(cann_cfg, 'torch_npu')}` / `{_ver(cann_cfg, 'torchvision')}+cpu` |",
        f"| 推理引擎 | vLLM / vLLM-Omni / vLLM-Ascend | `{_ver(deps_cfg, 'vllm')}` / `{_ver(deps_cfg, 'vllm_omni')}` / `{_ver(dev_cfg, 'vllm_ascend')}` |",
        f"| 推理引擎 | SGLang / SGLang-Omni / Triton-Ascend | `{_ver(infer_cfg, 'sglang')}` / `{_ver(infer_cfg, 'sglang_omni')}` / `{_ver(infer_cfg, 'triton_ascend')}` |",
        f"| 通信与扩展 | Mooncake / memfabric_zbal / Diffusers | `{_ver(infer_cfg, 'mooncake')}` / `{_ver(infer_cfg, 'memfabric_zbal')}` / `{_ver(deps_cfg, 'diffusers')}` |",
        "",
        "## 2. Layer 9 声明式增强与修复（`manifest.json`）",
        "",
    ]

    for pkg in manifest.get("remove_packages", []):
        lines.append(f"- 移除不兼容包：`{pkg['name']}`")
    for pkg in manifest.get("reinstall_clean", []):
        lines.append(f"- 清理残留并锁定重装：`{pkg['name']}=={pkg['version']}`")
    for w in manifest.get("local_wheels_nodeps", []) + manifest.get("local_wheels_with_deps", []):
        lines.append(f"- 固化依赖 wheel：`{w['package']}=={w['version']}` (`sha256:{w['sha256'][:12]}...`)")
    for op in manifest.get("custom_ops", []):
        lines.append(f"- 预装 CANN 自定义算子：`{op['vendor']}` (`{op['type']}`, `sha256:{op['sha256'][:12]}...`)")

    lines.extend([
        "",
        "## 3. 30 秒实机快速验证",
        "",
        "```bash",
        f"docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{version}",
        "docker run --rm --net=host --ipc=host \\",
        "  --device=/dev/davinci0 --device=/dev/davinci_manager \\",
        "  --device=/dev/devmm_svm --device=/dev/hisi_hdc \\",
        "  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver:ro \\",
        f"  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{version} \\",
        "  verify-ascend-image --mode runtime-npu",
        "```",
        "",
        "## 4. 提交变更摘要",
        "",
    ])

    commits = _git_commits(repo_root, prev_tag)
    if commits:
        for c in commits:
            lines.append(f"- `{c}`")
    else:
        lines.append("- （无匹配提交记录）")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Release Notes markdown from repository SSOT.")
    parser.add_argument("--version", default="", help="Override release version (default: config/global-config.json)")
    parser.add_argument("--prev-tag", default="", help="Previous git tag for changelog diff (e.g., v4.0)")
    parser.add_argument("--output", default="", help="Write markdown to file path instead of stdout")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or _resolve_global_tag(repo_root)
    md = generate_markdown(repo_root, version, args.prev_tag or None)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(f"Wrote release notes to {out}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
