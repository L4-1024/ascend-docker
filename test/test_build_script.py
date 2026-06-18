#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试构建脚本
"""
import glob
import os
import json
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

_REQUIREMENTS_ROOT = os.path.join(_PROJECT_ROOT, "config", "requirements")

def requirement_file(filename):
    """Return the unique config/requirements path for a requirement file."""
    matches = glob.glob(os.path.join(_REQUIREMENTS_ROOT, "*", filename))
    if len(matches) != 1:
        raise AssertionError(f"expected one requirement file named {filename}, found {matches}")
    return matches[0]

def requirement_file_exists(filename):
    """Return whether any config/requirements layer owns a file name."""
    return bool(glob.glob(os.path.join(_REQUIREMENTS_ROOT, "*", filename)))


def read_requirement_closure(filename, seen=None):
    """Read a requirements file and recursively expand local -r includes."""
    seen = seen or set()
    path = requirement_file(filename)
    if filename in seen:
        return ""
    seen.add(filename)

    content = []
    with open(path, encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if line.startswith("-r "):
                content.append(read_requirement_closure(line.split(maxsplit=1)[1], seen))
            else:
                content.append(raw_line)
    return "".join(content)

from build_system.cli.build import prepare_build_targets
from build_system.cli.build import parse_args
from build_system.cli.build import main
from build_system.cli.build import dry_run_plan
from build_system.cli.build import prepare_artifacts
from build_system.cli.build import prepare_source_artifacts
from build_system.cli.build import DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE
from build_system.cli.build import source_artifact_base_image
from build_system.cli.build import source_artifact_environment
from build_system.cli.build import source_artifact_prepare_tasks
from build_system.execution.release import create_release_tag_plan
from build_system.execution.release import dry_run_release_plan
from build_system.execution.release import publish_release_tags
from build_system.execution.runner import prepare_environment
from build_system.execution.runner import should_skip_existing_image
from build_system.core.context import BuildContext
from build_system.planning.image import create_image_build_plan
from build_system.planning.image import registry_cache_ref
from build_system.execution.parallel import build_parallel_with_dependencies
import build_system.artifacts.manager as artifacts
from build_system.artifacts.manager import prepare_build_dependencies
from build_system.artifacts.manager import (
    CACHE_REUSE_MODES,
    DOWNLOAD_ARTIFACT_METHODS,
    DOWNLOAD_ARTIFACTS,
    SOURCE_WHEEL_ARTIFACTS,
    container_to_cpu_arch,
    container_arch_path,
    cpu_to_container_arch,
    existing_container_arch_path,
    is_direct_download_prepare_step,
    is_source_artifact_prepare_step,
    resolve_env_var,
    source_artifact_cache_reuse,
    supported_prepare_steps,
    supported_cpu_arches,
    list_prepare_artifacts,
)
from build_system.artifacts.manager import (
    _build_source_wheel_artifact,
    build_source_wheel_artifacts,
    _download_cpu_arch_file,
    _download_pip_wheel_artifact,
    _artifact_required_patterns,
    _run_direct_download_artifact,
)

class TestBuildScript(unittest.TestCase):
    """测试构建脚本"""
    
    def test_prepare_build_targets(self):
        """测试准备构建目标"""
        # 测试空目标
        class Args:
            targets = []
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, [])
        
        # 测试包含 npu 的目标
        class Args:
            targets = ["npu"]
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, BuildContext(_PROJECT_ROOT).npu_targets())
        
        # 测试包含具体数字的目标
        class Args:
            targets = ["1", "2", "3"]
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, ["1", "2", "3"])
        
        # 测试混合目标
        class Args:
            targets = ["npu", "3"]
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, BuildContext(_PROJECT_ROOT).npu_targets() + ["3"])

    def test_config_args_are_included_in_build_command(self):
        """测试层配置和 artifact 元数据声明的 arg 都会传入 docker buildx 命令"""
        context = BuildContext(_PROJECT_ROOT)

        with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            for config in context.config_data:
                index = config.get("index")

                expected_args = context.get_device_build_params(index, "a2").get("arg", {})
                plan = create_image_build_plan(context, index, arch="amd64", device="a2")
                build_arg_values = [
                    plan.docker_cmd[i + 1]
                    for i, item in enumerate(plan.docker_cmd[:-1])
                    if item == "--build-arg"
                ]

                for arg_name in expected_args:
                    self.assertTrue(
                        any(value.startswith(f"{arg_name}=") for value in build_arg_values),
                        f"index {index} 缺少 --build-arg {arg_name}",
                    )

    def test_layer_image_name_uses_layer_name_not_software_versions(self):
        """测试中间层镜像名使用层名，不拼接软件版本坐标"""
        context = BuildContext(_PROJECT_ROOT)

        python_plan = create_image_build_plan(context, "2", arch="amd64", device="a2")
        infer_plan = create_image_build_plan(context, "9", arch="amd64", device="a2")

        self.assertEqual(
            python_plan.dest_image,
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/python:v4.1",
        )
        torch_plan = create_image_build_plan(context, "4", arch="amd64", device="a2")
        self.assertEqual(
            torch_plan.dest_image,
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-torch:v4.1",
        )
        self.assertEqual(torch_plan.log_filename, "4.log")
        self.assertEqual(
            infer_plan.dest_image,
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-infer-a2:v4.1",
        )
        self.assertNotIn("python3.13", python_plan.dest_image)
        self.assertNotIn("torch2.10.0", infer_plan.dest_image)

    def test_a5_device_is_supported(self):
        """测试构建入口支持 a5 设备"""
        with patch.object(sys, "argv", ["build.py", "--device", "a5", "npu"]):
            args = parse_args()

        self.assertEqual(args.device, "a5")

    def test_release_target_is_supported(self):
        """测试 release 是独立 CLI 能力，不作为普通层构建"""
        with patch.object(sys, "argv", ["build.py", "release"]):
            args = parse_args()

        self.assertEqual(args.targets, ["release"])

    def test_default_workers_balances_dual_arch_builds(self):
        """测试默认并发数适配 amd64/arm64 双机器构建"""
        with patch.object(sys, "argv", ["build.py", "npu"]):
            args = parse_args()

        self.assertEqual(args.workers, 2)

    def test_parallel_build_failure_exits_nonzero(self):
        """测试并行构建失败时 CLI 返回非零退出码"""
        with patch.object(sys, "argv", ["build.py", "--device", "a2", "npu"]):
            with patch("build_system.cli.build.build_parallel_with_dependencies", return_value={"1": True, "2": False}):
                with self.assertRaises(SystemExit) as exc:
                    main()

        self.assertEqual(exc.exception.code, 1)

    def test_dry_run_outputs_build_plan_without_executing(self):
        """测试 dry-run 只输出计划，不进入构建执行路径"""
        with patch.object(sys, "argv", ["build.py", "--dry-run", "--device", "a2", "--arch", "amd64", "9"]):
            with patch("build_system.cli.build.build_single_image") as build_single_image:
                main()

        build_single_image.assert_not_called()

        plan = dry_run_plan(["9"], "amd64", ["a2"])
        self.assertEqual(plan["targets"], ["9"])
        self.assertEqual(plan["device_variant_targets"], ["9"])
        self.assertEqual(
            plan["plans"][0]["prepare"],
            [
                "sgl_kernel_npu",
                "sglang",
                "vllm",
                "vllm_ascend",
                "memfabric_zbal",
                "mindstudio_service_profiler",
                "mooncake",
                "vllm_omni",
            ],
        )
        self.assertEqual(plan["plans"][0]["log_filename"], "9-a2.log")

        torch_plan = dry_run_plan(["4"], "amd64", ["a2"])
        self.assertEqual(torch_plan["common_targets"], ["4"])
        self.assertEqual(torch_plan["device_variant_targets"], [])
        self.assertNotIn("cann_device_ops", torch_plan["plans"][0]["prepare"])
        self.assertEqual(torch_plan["plans"][0]["log_filename"], "4.log")

        device_plan = dry_run_plan(["8"], "amd64", ["a2"])
        self.assertEqual(device_plan["device_variant_targets"], ["8"])
        self.assertEqual(device_plan["plans"][0]["prepare"], ["cann_device_ops"])
        self.assertEqual(device_plan["plans"][0]["log_filename"], "8-a2.log")

    def test_release_dry_run_outputs_latest_manifest_plan(self):
        """测试 release dry-run 输出 latest 元数据发布计划"""
        context = BuildContext(_PROJECT_ROOT)
        plan = dry_run_release_plan(context, ["a2", "a3", "a5"], arch=None)

        self.assertEqual(plan["target"], "release")
        self.assertEqual(plan["source_tag"], context.global_tag)
        self.assertEqual(plan["dest_tag"], "latest")
        self.assertEqual(plan["devices"], ["a2", "a3", "a5"])
        self.assertEqual(
            plan["plans"][0]["source_image"],
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.1",
        )
        self.assertEqual(
            plan["plans"][0]["dest_image"],
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest",
        )
        self.assertEqual(plan["plans"][0]["platforms"], ["linux/amd64", "linux/arm64"])
        self.assertEqual(plan["plans"][0]["docker_cmd"][0:4], ["docker", "buildx", "imagetools", "create"])

    def test_release_main_does_not_enter_build_path(self):
        """测试 release 实际执行不会进入普通镜像构建调度"""
        with patch.object(sys, "argv", ["build.py", "release"]):
            with patch("build_system.cli.build.publish_release_tags", return_value=True) as publish:
                with patch("build_system.cli.build.build_multi_device_parallel") as build_multi:
                    main()

        publish.assert_called_once()
        build_multi.assert_not_called()

    def test_release_target_cannot_mix_with_build_targets(self):
        """测试 release 不能和普通构建目标混用"""
        with patch.object(sys, "argv", ["build.py", "release", "10"]):
            with self.assertRaises(SystemExit):
                main()

    def test_force_flag_is_passed_to_parallel_build(self):
        """测试 --force 会传入并行构建执行层"""
        with patch.object(sys, "argv", ["build.py", "--force", "--device", "a2", "1"]):
            with patch("build_system.cli.build.build_parallel_with_dependencies", return_value={"1": True}) as parallel_build:
                main()

        self.assertTrue(parallel_build.call_args.args[-1])

    def test_source_artifact_tasks_are_deduplicated_across_devices(self):
        """测试源码 wheel 预构建按架构和产物去重，不按 a2/a3/a5 重复"""
        context = BuildContext(_PROJECT_ROOT)
        tasks = source_artifact_prepare_tasks(context, ["4", "5", "9"], None, ["a2", "a3", "a5"])

        arch_bound_keys = [
            (task["cpu_arch"], task["steps"][0])
            for task in tasks
            if task["cache_reuse"] == "arch_bound"
        ]
        self.assertEqual(len(arch_bound_keys), len(set(arch_bound_keys)))
        self.assertIn(("x86_64", "torchvision_npu"), arch_bound_keys)
        self.assertIn(("aarch64", "torchvision_npu"), arch_bound_keys)
        self.assertIn(("x86_64", "sgl_kernel_npu"), arch_bound_keys)
        self.assertIn(("aarch64", "sgl_kernel_npu"), arch_bound_keys)
        project_bound_keys = [
            (task["cpu_arch"], task["steps"][0])
            for task in tasks
            if task["cache_reuse"] == "project_bound"
        ]
        self.assertIn(("x86_64", "audiotools"), project_bound_keys)
        self.assertIn(("x86_64", "mindspeed"), project_bound_keys)
        self.assertIn(("x86_64", "mindspeed_mm"), project_bound_keys)
        self.assertIn(("x86_64", "sglang"), project_bound_keys)
        self.assertIn(("x86_64", "vllm"), project_bound_keys)
        self.assertNotIn(("aarch64", "audiotools"), project_bound_keys)
        self.assertNotIn(("aarch64", "mindspeed"), project_bound_keys)
        self.assertNotIn(("aarch64", "mindspeed_mm"), project_bound_keys)
        self.assertNotIn(("aarch64", "sglang"), project_bound_keys)
        self.assertNotIn(("aarch64", "vllm"), project_bound_keys)
        self.assertIn(("x86_64", "mindstudio_service_profiler"), arch_bound_keys)
        self.assertTrue(all(task["device"] == "common" for task in tasks if task["cache_reuse"] == "arch_bound"))
        device_bound_keys = {
            (task["cpu_arch"], task["device"], task["steps"][0])
            for task in tasks
            if task["cache_reuse"] == "device_bound"
        }
        self.assertEqual(
            {
                ("x86_64", "a2", "vllm_ascend"),
                ("x86_64", "a3", "vllm_ascend"),
                ("x86_64", "a5", "vllm_ascend"),
                ("aarch64", "a2", "vllm_ascend"),
                ("aarch64", "a3", "vllm_ascend"),
                ("aarch64", "a5", "vllm_ascend"),
            },
            device_bound_keys,
        )

    def test_prepare_steps_have_explicit_artifact_strategy(self):
        """测试每个 prepare step 都明确归属直接下载或源码构建"""
        for step in supported_prepare_steps():
            strategies = [
                is_direct_download_prepare_step(step),
                is_source_artifact_prepare_step(step),
            ]
            self.assertEqual(strategies.count(True), 1, step)

    def test_artifact_metadata_uses_purpose_built_shapes(self):
        """测试下载产物和源码 wheel 产物使用各自准确的最小结构"""
        download_top_level = {
            "method",
            "wheel_variant",
            "version",
            "cache_reuse",
            "source",
            "build",
            "download_script",
            "required_globs",
        }
        source_wheel_top_level = {
            "version",
            "cache_reuse",
            "repo",
            "build_script",
            "host_context_artifacts",
            "required_globs",
        }
        legacy_top_level = {
            "strategy",
            "type",
            "download_url",
            "download_url_template",
            "download_base_url",
            "path_template",
            "cache_dir_template",
            "extract_dir_template",
            "wheel_template",
            "wheels",
            "packages",
            "package_template",
            "normalized_path_template",
            "image_coordinate",
            "python_coordinate",
        }
        for filename in self._artifact_metadata_files():
            with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", filename), encoding="utf-8") as f:
                data = json.load(f)
            self.assertNotIn("download_artifacts", data, filename)
            self.assertNotIn("source_wheel_artifacts", data, filename)
            if filename.endswith("download.json"):
                artifacts = data
                top_level = download_top_level
            else:
                artifacts = data
                top_level = source_wheel_top_level
            for name, artifact in artifacts.items():
                if filename.endswith("download.json"):
                    unexpected = set(artifact) - top_level
                    self.assertFalse(unexpected, f"{filename}:{name} has invalid download keys {unexpected}")
                    self.assertFalse(set(artifact) & legacy_top_level, f"{filename}:{name} keeps legacy top-level keys")
                    self.assertIn(artifact.get("method"), DOWNLOAD_ARTIFACT_METHODS, name)
                    self.assertIn(artifact.get("cache_reuse"), CACHE_REUSE_MODES, name)
                    self.assertNotIn("output", artifact, name)
                    source = artifact.get("source", {})
                    self.assertFalse(
                        set(source) - {"url", "url_template", "base_url"},
                        f"{filename}:{name} has script-specific source keys {set(source) - {'url', 'url_template', 'base_url'}}",
                    )
                    if artifact.get("method") == "url":
                        self.assertIn("download_script", artifact, name)
                        download_script = artifact["download_script"]
                        self.assertIn("/download/", download_script, name)
                        self.assertTrue(download_script.endswith(".sh"), name)
                        self.assertNotIn("..", download_script.split("/"), name)
                        self.assertTrue(
                            os.path.exists(os.path.join(_PROJECT_ROOT, "config", "artifacts", download_script)),
                            f"{filename}:{name} download_script file is missing: {download_script}",
                        )
                    self.assertNotIn("type", source, name)
                    continue
                unexpected = set(artifact) - source_wheel_top_level
                self.assertFalse(unexpected, f"{filename}:{name} has invalid source wheel keys {unexpected}")
                self.assertFalse(set(artifact) & legacy_top_level, f"{filename}:{name} keeps legacy top-level keys")
                self.assertIn(artifact.get("cache_reuse"), CACHE_REUSE_MODES, name)
                self.assertIn("url", artifact.get("repo", {}), name)
                self.assertIn("build_script", artifact, name)
                build_script = artifact["build_script"]
                self.assertIn("/build/", build_script, name)
                self.assertTrue(build_script.endswith(".sh"), name)
                self.assertNotIn("..", build_script.split("/"), name)
                self.assertTrue(
                    os.path.exists(
                        os.path.join(
                            _PROJECT_ROOT,
                            "config",
                            "artifacts",
                            build_script,
                        )
                    ),
                    f"{filename}:{name} build_script file is missing: {build_script}",
                )
                self.assertIn("required_globs", artifact, name)
                self.assertNotIn("wheel", artifact, name)
                self.assertNotIn("source", artifact, name)
                self.assertNotIn("output", artifact, name)
                self.assertNotIn("build", artifact, name)

    def test_artifact_layers_have_script_directories(self):
        """测试声明了 artifact 的 Dockerfile 层都有独立脚本目录。"""
        context = BuildContext(_PROJECT_ROOT)
        for layer in context.config_data:
            layer_dir = f"{layer['index']}-{layer['name']}"
            artifact_dir = os.path.join(_PROJECT_ROOT, "config", "artifacts", layer_dir)

            self.assertTrue(os.path.isdir(artifact_dir), layer_dir)
            self.assertTrue(
                os.path.isdir(os.path.join(artifact_dir, "download"))
                or os.path.isdir(os.path.join(artifact_dir, "build")),
                layer_dir,
            )
            self.assertTrue(os.path.exists(os.path.join(artifact_dir, "download.json")), layer_dir)
            self.assertTrue(os.path.exists(os.path.join(artifact_dir, "build.json")), layer_dir)
            self.assertFalse(os.path.exists(os.path.join(_PROJECT_ROOT, "config", "artifacts", f"{layer_dir}.json")), layer_dir)

    def test_artifacts_do_not_keep_empty_group_objects(self):
        """测试 artifact 元数据不保留无信息量的空对象"""
        for filename in self._artifact_metadata_files():
            with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", filename), encoding="utf-8") as f:
                data = json.load(f)
            for name, artifact in data.items():
                self.assertNotIn({}, artifact.values(), f"{filename}:{name} contains empty metadata object")

    @staticmethod
    def _artifact_metadata_files():
        artifact_root = os.path.join(_PROJECT_ROOT, "config", "artifacts")
        metadata_files = []
        for dirpath, _, filenames in os.walk(artifact_root):
            for filename in filenames:
                if filename not in {"download.json", "build.json"}:
                    continue
                metadata_files.append(os.path.relpath(os.path.join(dirpath, filename), artifact_root))
        return sorted(metadata_files)

    def test_artifact_enum_values_are_documented(self):
        """测试 artifact 枚举值都有文档说明，避免配置扩展时语义漂移"""
        with open(os.path.join(_PROJECT_ROOT, "docs", "ARTIFACT_SCHEMA.md"), encoding="utf-8") as f:
            content = f.read()

        for value in sorted(
            CACHE_REUSE_MODES
            | DOWNLOAD_ARTIFACT_METHODS
            | {"method", "repo", "build_script", "required_globs"}
        ):
            self.assertIn(f"`{value}`", content)

    def test_source_artifact_cache_reuse_supports_device_specific_future_artifacts(self):
        """测试源码构建缓存默认按架构共享，并保留设备级拆分能力"""
        context = BuildContext(_PROJECT_ROOT)
        self.assertEqual(source_artifact_cache_reuse("sgl_kernel_npu"), "arch_bound")

        with patch("build_system.cli.build.source_artifact_cache_reuse", return_value="device_bound"):
            with patch.object(context, "prepare_steps", return_value=["sgl_kernel_npu"]):
                tasks = source_artifact_prepare_tasks(context, ["9"], "amd64", ["a2", "a3", "a5"])

        keys = {(task["cpu_arch"], task["device"], task["steps"][0]) for task in tasks}
        self.assertEqual(
            keys,
            {
                ("x86_64", "a2", "sgl_kernel_npu"),
                ("x86_64", "a3", "sgl_kernel_npu"),
                ("x86_64", "a5", "sgl_kernel_npu"),
            },
        )

    def test_source_artifacts_are_prepared_before_parallel_build(self):
        """测试源码 wheel 在消费层构建前统一预构建"""
        call_order = []

        def fake_prepare(*args, **kwargs):
            del args, kwargs
            call_order.append("prepare_source")

        def fake_parallel(*args, **kwargs):
            del args, kwargs
            call_order.append("parallel_build")
            return {"4": True}

        with patch.object(sys, "argv", ["build.py", "--device", "a2", "4"]):
            with patch("build_system.cli.build.prepare_artifacts", side_effect=fake_prepare):
                with patch("build_system.cli.build.build_parallel_with_dependencies", side_effect=fake_parallel) as parallel_build:
                    main()
                    self.assertEqual(call_order, ["parallel_build"])
                    before_level = parallel_build.call_args.args[-1]
                    before_level(["4"], "amd64", ["a2"])

        self.assertEqual(call_order, ["parallel_build", "prepare_source"])

    def test_parallel_build_skips_inner_prepare_after_before_level(self):
        """测试调度器已统一预热后，单镜像构建不再重复整层 prepare"""
        prepare_calls = []
        build_calls = []

        def fake_before_level(targets, arch, devices):
            prepare_calls.append((tuple(targets), arch, tuple(devices)))

        def fake_build_single(target, arch, device, force, prepare=True):
            build_calls.append((target, arch, device, force, prepare))
            return True

        result = build_parallel_with_dependencies(
            ["1"],
            None,
            "a2",
            1,
            fake_build_single,
            BuildContext(_PROJECT_ROOT),
            False,
            fake_before_level,
        )

        self.assertEqual(result, {"1": True})
        self.assertEqual(prepare_calls, [(("1",), None, ("a2",))])
        self.assertEqual(build_calls, [("1", None, "a2", False, False)])

    def test_project_bound_artifacts_are_prepared_once(self):
        """测试 project_bound 缓存不按 amd64/arm64 重复准备"""
        from build_system.cli.build import artifact_prepare_tasks

        context = BuildContext(_PROJECT_ROOT)
        tasks = artifact_prepare_tasks(context, ["6"], None, ["a2", "a3", "a5"])

        self.assertEqual(
            tasks,
            [
                {
                    "target": "6",
                    "device": "common",
                    "cache_reuse": "project_bound",
                    "cpu_arch": "x86_64",
                    "steps": ["sii"],
                }
            ],
        )

    def test_artifact_prepare_tasks_collects_all_cache_artifacts(self):
        """测试两阶段构建的缓存阶段覆盖直接下载和源码构建产物"""
        from build_system.cli.build import artifact_prepare_tasks

        context = BuildContext(_PROJECT_ROOT)
        tasks = artifact_prepare_tasks(context, ["4", "5", "8", "9"], None, ["a2", "a3", "a5"])
        steps = {task["steps"][0] for task in tasks}

        self.assertIn("cann_common", steps)
        self.assertIn("torch_npu", steps)
        self.assertIn("mindie_sd", steps)
        self.assertIn("triton_ascend", steps)
        self.assertIn("vllm", steps)
        self.assertIn("cann_device_ops", steps)
        self.assertIn("vllm_ascend", steps)

        arch_bound_tasks = [task for task in tasks if task["cache_reuse"] == "arch_bound" and task["steps"][0] == "triton_ascend"]
        self.assertEqual(
            sorted((task["cpu_arch"], task["device"]) for task in arch_bound_tasks),
            [("aarch64", "common"), ("x86_64", "common")],
        )
        project_bound_tasks = [task for task in tasks if task["cache_reuse"] == "project_bound" and task["steps"][0] == "vllm"]
        self.assertEqual(
            sorted((task["cpu_arch"], task["device"]) for task in project_bound_tasks),
            [("x86_64", "common")],
        )

        device_bound_tasks = [task for task in tasks if task["cache_reuse"] == "device_bound" and task["steps"][0] == "vllm_ascend"]
        self.assertEqual(
            sorted((task["cpu_arch"], task["device"]) for task in device_bound_tasks),
            [
                ("aarch64", "a2"),
                ("aarch64", "a3"),
                ("aarch64", "a5"),
                ("x86_64", "a2"),
                ("x86_64", "a3"),
                ("x86_64", "a5"),
            ],
        )

    def test_multi_arch_artifact_prepare_tasks_are_ordered_by_artifact(self):
        """测试未指定架构时按软件顺序交错准备 amd64/arm64，而不是先完整 amd64 再 arm64"""
        from build_system.cli.build import artifact_prepare_tasks

        context = BuildContext(_PROJECT_ROOT)
        tasks = artifact_prepare_tasks(context, ["4", "8"], None, ["a2"])
        first_four = [
            (task["steps"][0], task["cpu_arch"], task["device"])
            for task in tasks[:4]
        ]
        task_order = [
            (task["steps"][0], task["cpu_arch"], task["device"])
            for task in tasks
        ]

        self.assertEqual(
            first_four,
            [
                ("cann_common", "x86_64", "common"),
                ("cann_common", "aarch64", "common"),
                ("mindstudio_jupyter", "x86_64", "common"),
                ("mindstudio_jupyter", "aarch64", "common"),
            ],
        )
        self.assertEqual(
            task_order[-2:],
            [
                ("cann_device_ops", "x86_64", "a2"),
                ("cann_device_ops", "aarch64", "a2"),
            ],
        )

    def test_prepare_artifacts_deduplicates_direct_downloads_across_devices(self):
        """测试普通下载类缓存也按作用域去重后预热"""
        context = BuildContext(_PROJECT_ROOT)
        tasks = [
            task for task in source_artifact_prepare_tasks(context, ["4"], None, ["a2", "a3", "a5"])
        ]
        self.assertNotIn("cann_common", [task["steps"][0] for task in tasks])

        from build_system.cli.build import artifact_prepare_tasks
        all_tasks = artifact_prepare_tasks(context, ["4", "8", "9"], "amd64", ["a2", "a3", "a5"])
        keys = {(task["cpu_arch"], task["device"], task["steps"][0]) for task in all_tasks}

        self.assertIn(("x86_64", "common", "cann_common"), keys)
        self.assertIn(("x86_64", "common", "triton_ascend"), keys)
        self.assertIn(("x86_64", "a2", "cann_device_ops"), keys)
        self.assertIn(("x86_64", "a3", "cann_device_ops"), keys)
        self.assertIn(("x86_64", "a5", "cann_device_ops"), keys)
        self.assertIn(("x86_64", "a2", "vllm_ascend"), keys)
        self.assertIn(("x86_64", "a3", "vllm_ascend"), keys)
        self.assertIn(("x86_64", "a5", "vllm_ascend"), keys)

    def test_prepare_source_artifacts_batches_layer_source_artifacts_per_arch(self):
        """测试未指定架构时，同层源码产物按架构批量进入一个构建容器"""
        calls = []

        def fake_build_source_wheels(steps, arch, device="a2"):
            calls.append((tuple(steps), arch, device))

        with patch("build_system.cli.build.build_source_wheel_artifacts", side_effect=fake_build_source_wheels):
            prepare_source_artifacts(BuildContext(_PROJECT_ROOT), ["4"], None, ["a2", "a3", "a5"])

        self.assertEqual(
            calls[:2],
            [
                (("onnxruntime_cann", "torchvision_npu", "yunchang", "audiotools"), "x86_64", "a2"),
                (("onnxruntime_cann", "torchvision_npu"), "aarch64", "a2"),
            ],
        )

    def test_prepare_source_artifacts_runs_multi_arch_builds_concurrently(self):
        """测试同层源码产物的多架构构建并发提交给 buildx"""
        started = {}

        def fake_build_source_wheels(steps, arch, device="a2"):
            del steps, device
            started[arch] = time.monotonic()
            time.sleep(0.05)

        with patch("build_system.cli.build.build_source_wheel_artifacts", side_effect=fake_build_source_wheels), \
                patch.dict(os.environ, {"SOURCE_ARTIFACT_ARCH_WORKERS": "2"}, clear=False):
            begin = time.monotonic()
            prepare_source_artifacts(BuildContext(_PROJECT_ROOT), ["4"], None, ["a2"])
            elapsed = time.monotonic() - begin

        self.assertIn("x86_64", started)
        self.assertIn("aarch64", started)
        self.assertLess(abs(started["x86_64"] - started["aarch64"]), 0.04)
        self.assertLess(elapsed, 0.09)

    def test_prepare_source_artifacts_uses_same_layer_prepare_entrypoint(self):
        """测试源码预构建不再传额外步骤或开关"""
        calls = []

        def fake_build_source_wheels(steps, arch, device="a2"):
            calls.append((tuple(steps), arch, device))

        context = BuildContext(_PROJECT_ROOT)
        with patch.object(context, "prepare_steps", return_value=["yunchang"]):
            with patch("build_system.cli.build.build_source_wheel_artifacts", side_effect=fake_build_source_wheels):
                prepare_source_artifacts(context, ["4"], "amd64", ["a2"])

        self.assertEqual(calls, [(("yunchang",), "x86_64", "a2")])

    def test_prepare_artifacts_runs_deduplicated_task_list(self):
        """测试统一缓存预热只执行传入的去重任务和对应 artifact step"""
        calls = []

        def fake_prepare(index, arch, device="a2", steps=None):
            calls.append((index, arch, device, tuple(steps or [])))

        tasks = [
            {"target": "4", "device": "common", "cache_reuse": "arch_bound", "cpu_arch": "x86_64", "steps": ["cann_common"]},
            {"target": "4", "device": "common", "cache_reuse": "arch_bound", "cpu_arch": "aarch64", "steps": ["torch_npu"]},
        ]
        with patch("build_system.cli.build.prepare_build_dependencies", side_effect=fake_prepare):
            prepare_artifacts(BuildContext(_PROJECT_ROOT), tasks, "amd64")

        self.assertEqual(
            calls,
            [
                (4, "x86_64", "a2", ("cann_common",)),
                (4, "aarch64", "a2", ("torch_npu",)),
            ],
        )

    def test_prepare_build_dependencies_can_run_selected_steps_only(self):
        """测试缓存预热可只执行已去重后的单个 artifact，避免同层其他重产物重复执行"""
        with patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step:
            prepare_build_dependencies("4", "amd64", "a2", steps=["torch_npu"])

        run_prepare_step.assert_called_once_with("torch_npu", "x86_64", "a2")

    def test_prepare_step_skips_script_when_required_cache_exists(self):
        """测试缓存完整时统一入口直接跳过，不再进入下载脚本内部判断"""
        cached_file = os.path.join(
            _PROJECT_ROOT,
            "tmp",
            "cann_common",
            "9.0.0",
            "amd64",
            "Ascend-cann-toolkit_9.0.0_linux-amd64.run",
        )

        def fake_glob(pattern):
            if pattern.endswith("Ascend-cann-toolkit_9.0.0_linux-amd64.run"):
                return [cached_file]
            if pattern.endswith("Ascend-cann-nnal_9.0.0_linux-amd64.run"):
                return [cached_file.replace("toolkit", "nnal")]
            return []

        with patch("build_system.artifacts.manager.glob.glob", side_effect=fake_glob), \
                patch("build_system.artifacts.prepare._valid_cached_file", return_value=True), \
                patch("build_system.artifacts.prepare._run_direct_download_artifact") as run_download:
            prepare_build_dependencies("4", "amd64", "a2", steps=["cann_common"])

        run_download.assert_not_called()

    def test_prepare_build_dependencies_orders_multi_arch_by_artifact(self):
        """测试直接缓存入口未指定架构时，同一软件先完成 amd64/arm64 再进入下一个软件"""
        with patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step:
            prepare_build_dependencies("4", None, "a2", steps=["cann_common", "torch_npu"])

        self.assertEqual(
            [call.args for call in run_prepare_step.call_args_list],
            [
                ("cann_common", "x86_64", "a2"),
                ("cann_common", "aarch64", "a2"),
                ("torch_npu", "x86_64", "a2"),
                ("torch_npu", "aarch64", "a2"),
            ],
        )

    def test_prepare_build_dependencies_batches_source_steps_per_layer(self):
        """测试直接缓存入口也按层批量源码构建，避免一个源码包拉起一个 buildx"""
        calls = []

        def fake_build_source_wheels(steps, arch, device="a2"):
            calls.append((tuple(steps), arch, device))

        with patch("build_system.artifacts.manager.build_source_wheel_artifacts", side_effect=fake_build_source_wheels), \
                patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step:
            prepare_build_dependencies(
                "4",
                "amd64",
                "a2",
                steps=["onnxruntime_cann", "torchvision_npu", "torchcodec", "yunchang"],
            )

        run_prepare_step.assert_called_once_with("torchcodec", "x86_64", "a2")
        self.assertEqual(
            calls,
            [(("onnxruntime_cann", "torchvision_npu", "yunchang"), "x86_64", "a2")],
        )

    def test_prepare_build_dependencies_runs_multi_arch_source_batches_concurrently(self):
        """测试直接缓存入口未指定架构时，源码批次按多架构并发提交"""
        started = {}

        def fake_build_source_wheels(steps, arch, device="a2"):
            self.assertEqual(tuple(steps), ("onnxruntime_cann",))
            self.assertEqual(device, "a2")
            started[arch] = time.monotonic()
            time.sleep(0.05)

        with patch("build_system.artifacts.manager.build_source_wheel_artifacts", side_effect=fake_build_source_wheels), \
                patch.dict(os.environ, {"SOURCE_ARTIFACT_ARCH_WORKERS": "2"}, clear=False):
            begin = time.monotonic()
            prepare_build_dependencies("4", None, "a2", steps=["onnxruntime_cann"])
            elapsed = time.monotonic() - begin

        self.assertIn("x86_64", started)
        self.assertIn("aarch64", started)
        self.assertLess(abs(started["x86_64"] - started["aarch64"]), 0.04)
        self.assertLess(elapsed, 0.09)

    def test_prepare_build_dependencies_logs_arch_for_multi_arch_cache_hits(self):
        """测试多架构缓存命中日志能区分 amd64/arm64"""
        with patch("build_system.artifacts.paths.artifact_cache_exists", return_value=True), \
                patch("build_system.artifacts.prepare._run_direct_download_artifact") as run_download, \
                self.assertLogs("build_system.artifacts.manager", level="INFO") as logs:
            prepare_build_dependencies("1", None, "a2", steps=["uv"])

        output = "\n".join(logs.output)
        self.assertIn("prepare step uv, current index is 1, cpu archs are x86_64,aarch64, device is a2", output)
        self.assertIn("uv cache exists, skip prepare step: arch=amd64 device=-", output)
        self.assertIn("uv cache exists, skip prepare step: arch=arm64 device=-", output)
        run_download.assert_not_called()

    def test_source_artifact_base_image_is_fixed_build_environment(self):
        """测试源码 wheel 构建统一使用固定基础环境，避免跟随当前构建链路波动"""
        context = BuildContext(_PROJECT_ROOT)
        expected_base_image = resolve_env_var(DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE)

        self.assertEqual(source_artifact_base_image(context, "4"), expected_base_image)
        self.assertEqual(source_artifact_base_image(context, "5"), expected_base_image)
        self.assertEqual(source_artifact_base_image(context, "8"), expected_base_image)
        self.assertEqual(
            expected_base_image,
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v3.7",
        )

    def test_source_artifact_base_image_can_be_overridden_by_config_env(self):
        """测试源码 wheel 构建基础环境可通过配置中的环境变量覆盖"""
        context = BuildContext(_PROJECT_ROOT)
        override = "swr.example.com/ascend/source-artifact-build-base:v9.9"

        with patch.dict(os.environ, {"SOURCE_ARTIFACT_BASE_IMAGE": override}):
            self.assertEqual(source_artifact_base_image(context, "4"), override)

    def test_source_artifact_environment_relies_on_base_cann(self):
        """测试源码构建环境假设基础镜像已包含 CANN，不暴露重复安装开关"""
        context = BuildContext(_PROJECT_ROOT)

        self.assertNotIn("INSTALL_CANN", source_artifact_environment(context, "4"))
        self.assertNotIn("INSTALL_CANN", source_artifact_environment(context, "5"))
        self.assertNotIn("INSTALL_CANN", source_artifact_environment(context, "8"))

    def test_build_command_uses_registry_cache_by_default(self):
        """测试默认 buildx 命令使用 registry cache"""
        context = BuildContext(_PROJECT_ROOT)
        with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            plan = create_image_build_plan(context, "4", arch=None, device="a2")

        command = " ".join(plan.docker_cmd)
        self.assertIn("--cache-from type=registry,ref=", command)
        self.assertIn("--cache-to type=registry,ref=", command)
        self.assertIn(f"build-cache:{context.global_tag}-index4-common-multi", command)

    def test_build_command_disables_registry_cache_with_env(self):
        """测试可通过环境变量关闭 registry cache"""
        context = BuildContext(_PROJECT_ROOT)
        with patch.dict(os.environ, {"ENABLE_REGISTRY_BUILD_CACHE": "0"}):
            with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
                plan = create_image_build_plan(context, "4", arch=None, device="a2")

        self.assertNotIn("--cache-from", plan.docker_cmd)
        self.assertNotIn("--cache-to", plan.docker_cmd)

    def test_disable_docker_cache_omits_registry_cache_and_adds_no_cache(self):
        """测试禁用 Docker cache 时不会写 registry cache"""
        context = BuildContext(_PROJECT_ROOT)
        with patch.dict(os.environ, {"DISABLE_DOCKER_BUILD_CACHE": "1"}):
            with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
                plan = create_image_build_plan(context, "4", arch=None, device="a2")

        self.assertIn("--no-cache", plan.docker_cmd)
        self.assertNotIn("--cache-from", plan.docker_cmd)
        self.assertNotIn("--cache-to", plan.docker_cmd)

    def test_registry_cache_ref_includes_device_for_device_layers(self):
        """测试设备层 cache ref 包含 device，避免互相污染"""
        context = BuildContext(_PROJECT_ROOT)

        self.assertTrue(
            registry_cache_ref(context, "8", "amd64", "a3").endswith(
                f":{context.global_tag}-index8-a3-amd64"
            )
        )
        self.assertTrue(
            registry_cache_ref(context, "2", "amd64", "a3").endswith(
                f":{context.global_tag}-index2-common-amd64"
            )
        )

    def test_existing_multi_arch_image_is_skipped(self):
        """测试目标镜像已包含双架构时跳过构建"""
        context = BuildContext(_PROJECT_ROOT)
        plan = create_image_build_plan(context, "9", arch=None, device="a2")
        output = "Name: image\nPlatform: linux/amd64\nPlatform: linux/arm64\n"

        with patch("build_system.execution.runner.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = output

            self.assertTrue(should_skip_existing_image(plan, arch=None, force=False))

    def test_missing_platform_image_is_not_skipped(self):
        """测试目标镜像缺平台时不跳过"""
        context = BuildContext(_PROJECT_ROOT)
        plan = create_image_build_plan(context, "9", arch=None, device="a2")

        with patch("build_system.execution.runner.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "Platform: linux/amd64\n"

            self.assertFalse(should_skip_existing_image(plan, arch=None, force=False))

    def test_force_disables_existing_image_skip(self):
        """测试 force 会绕过已存在镜像跳过逻辑"""
        context = BuildContext(_PROJECT_ROOT)
        plan = create_image_build_plan(context, "9", arch=None, device="a2")

        with patch("build_system.execution.runner.subprocess.run") as run:
            self.assertFalse(should_skip_existing_image(plan, arch=None, force=True))

        run.assert_not_called()

    def test_create_release_tag_plan_uses_current_version_source_and_latest_dest(self):
        """测试 latest 发布计划基于当前版本源镜像生成"""
        context = BuildContext(_PROJECT_ROOT)
        plan = create_release_tag_plan(context, "a3", arch="amd64")

        self.assertEqual(
            plan.source_image,
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:v4.1",
        )
        self.assertEqual(
            plan.dest_image,
            "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest",
        )
        self.assertEqual(plan.platforms, ["linux/amd64"])
        self.assertEqual(
            plan.docker_cmd,
            [
                "docker",
                "buildx",
                "imagetools",
                "create",
                "-t",
                plan.dest_image,
                plan.source_image,
            ],
        )

    def test_publish_release_tags_fails_when_source_image_is_missing(self):
        """测试源版本镜像缺失时不覆盖 latest"""
        context = BuildContext(_PROJECT_ROOT)

        with patch("build_system.execution.release.image_has_platforms", return_value=False):
            with patch("build_system.execution.release.subprocess.run") as run:
                self.assertFalse(publish_release_tags(context, ["a2"], arch=None))

        run.assert_not_called()

    def test_publish_release_tags_runs_imagetools_and_verifies_latest(self):
        """测试 release 使用 imagetools 发布并校验 latest"""
        context = BuildContext(_PROJECT_ROOT)

        with patch("build_system.execution.release.image_has_platforms", side_effect=[True, True]) as has_platforms:
            with patch("build_system.execution.release.subprocess.run") as run:
                run.return_value.returncode = 0
                self.assertTrue(publish_release_tags(context, ["a2"], arch=None))

        self.assertEqual(has_platforms.call_count, 2)
        run.assert_called_once()
        self.assertEqual(
            run.call_args.args[0],
            [
                "docker",
                "buildx",
                "imagetools",
                "create",
                "-t",
                "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest",
                "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.1",
            ],
        )

    def test_existing_container_arch_path_prefers_downloaded_name(self):
        """测试下载后的容器架构命名路径优先被使用"""
        cpu_path = os.path.join(_PROJECT_ROOT, "tmp", "uv", "uv-x86_64-unknown-linux-gnu.tar.gz")
        container_path = os.path.join(_PROJECT_ROOT, "tmp", "uv", "uv-amd64-unknown-linux-gnu.tar.gz")
        with patch("build_system.artifacts.manager.os.path.exists", side_effect=lambda path: path == container_path):
            self.assertEqual(existing_container_arch_path(cpu_path), container_path)

    def test_arch_mapping_is_centralized(self):
        """测试通用架构映射与软件专属架构映射分层维护"""
        self.assertEqual(supported_cpu_arches(), ["x86_64", "aarch64"])
        self.assertEqual(cpu_to_container_arch("x86_64"), "amd64")
        self.assertEqual(cpu_to_container_arch("aarch64"), "arm64")
        self.assertEqual(container_to_cpu_arch("amd64"), "x86_64")
        self.assertEqual(container_to_cpu_arch("arm64"), "aarch64")
        self.assertEqual(container_arch_path("uv-x86_64-aarch64.tar.gz"), "uv-amd64-arm64.tar.gz")

        with open(os.path.join(_PROJECT_ROOT, "build_system", "artifacts", "manager.py"), encoding="utf-8") as f:
            content = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "manifests", "architecture.json"), encoding="utf-8") as f:
            architecture = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "1-ubuntu", "download.json"), encoding="utf-8") as f:
            direct_download = json.load(f)

        self.assertNotIn('"node"', architecture)
        self.assertNotIn('"rust_target"', architecture)
        self.assertEqual(
            direct_download["nodejs"]["source"],
            {"url_template": "https://nodejs.org/dist/{version}/node-{version}-linux-{node_arch}.tar.xz"},
        )
        self.assertNotIn("targets", direct_download["rustup"].get("source", {}))
        self.assertNotIn("nodejs", content)
        self.assertNotIn("torch_npu", content)
        self.assertNotIn("triton_ascend", content)
        self.assertNotIn("onnxruntime_cann", content)
        self.assertNotIn('if cpu_arch == "x86_64"', content)
        self.assertNotIn('arch = ""', content)
        self.assertNotIn('.replace("x86_64", "amd64")', content)

    def test_public_targets_are_declared_by_build_graph(self):
        """测试公共目标由构建场景层配置推导，再由 base.index 展开依赖链"""
        context = BuildContext(_PROJECT_ROOT)

        self.assertEqual(context.public_targets(), ["gpu", "npu"])
        self.assertEqual(context.target_final_layers("gpu"), ["3"])
        self.assertEqual(context.target_final_layers("npu"), ["10"])
        self.assertEqual(context.public_target_indices("gpu"), ["1", "2", "3"])
        self.assertEqual(context.public_target_indices("npu"), ["1", "2", "4", "5", "6", "7", "8", "9", "10"])

    def test_default_cann_version_is_resolved_from_artifacts(self):
        """测试默认 CANN 版本来自 artifact 元数据"""
        context = BuildContext(_PROJECT_ROOT)
        cann_version = resolve_env_var(context.get_device_build_params("4", "a2")["arg"]["CANN_VERSION"])

        self.assertEqual(cann_version, "9.0.0")

    def test_device_layer_cann_version_is_injected_from_artifacts(self):
        """测试设备层 CANN 版本由 artifact 元数据注入，而不是 npu.json 重复定义"""
        context = BuildContext(_PROJECT_ROOT)
        raw_layer_args = context.get_config("4").get("arg", {})
        build_params = context.get_device_build_params("4", "a2")
        plan = create_image_build_plan(context, "4", arch="amd64", device="a2")
        build_arg_values = [
            plan.docker_cmd[i + 1]
            for i, item in enumerate(plan.docker_cmd[:-1])
            if item == "--build-arg"
        ]

        self.assertNotIn("CANN_VERSION", raw_layer_args)
        self.assertEqual(resolve_env_var(build_params["arg"]["CANN_VERSION"]), "9.0.0")
        self.assertIn("CANN_VERSION=9.0.0", build_arg_values)

    def test_device_tokens_are_described_by_devices_manifest(self):
        """测试设备 token 的说明来自 devices manifest，不放在 artifact 软件坐标中"""
        context = BuildContext(_PROJECT_ROOT)

        self.assertEqual(context.software_version("a2"), "")
        self.assertEqual(context.software_description("a2"), "Ascend A2 / 910B")
        self.assertEqual(context.software_description("a3"), "Ascend A3")
        self.assertEqual(context.software_description("a5"), "Ascend A5 / 950")

    def test_prepare_steps_are_declared_in_artifact_metadata(self):
        """测试本地依赖准备项由每层 artifact 元数据声明"""
        context = BuildContext(_PROJECT_ROOT)

        self.assertEqual(context.prepare_steps("1"), ["uv", "rustup", "nodejs"])
        self.assertEqual(context.prepare_steps("2"), ["miniforge"])
        self.assertEqual(context.prepare_steps("3"), ["audiotools"])
        self.assertEqual(
            context.prepare_steps("4"),
            [
                "cann_common",
                "mindstudio_jupyter",
                "torch_npu",
                "torch",
                "torchvision",
                "torchaudio",
                "torchcodec",
                "diffusers",
                "triton_ascend",
                "onnxruntime_cann",
                "torchvision_npu",
                "yunchang",
                "audiotools",
            ],
        )
        self.assertEqual(context.prepare_steps("5"), ["mindie_sd", "mindspeed", "mindspeed_mm"])
        self.assertEqual(context.prepare_steps("6"), ["sii"])
        self.assertEqual(context.prepare_steps("8"), ["cann_device_ops"])
        self.assertEqual(
            context.prepare_steps("9"),
            [
                "sgl_kernel_npu",
                "sglang",
                "vllm",
                "vllm_ascend",
                "memfabric_zbal",
                "mindstudio_service_profiler",
                "mooncake",
                "vllm_omni",
            ],
        )
        self.assertEqual(context.prepare_steps("10"), [])

    def test_prepare_steps_are_derived_from_artifact_metadata(self):
        """测试 prepare step 支持范围由 artifact 元数据推导，而不是手写分发表"""
        self.assertEqual(
            supported_prepare_steps(),
            set(DOWNLOAD_ARTIFACTS) | set(SOURCE_WHEEL_ARTIFACTS),
        )
        with open(os.path.join(_PROJECT_ROOT, "build_system", "artifacts", "manager.py"), encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn("PREPARE_STEPS = {", content)
        self.assertNotIn("SOURCE_ARTIFACT_PREPARE_STEPS = {", content)

    def test_prepare_build_dependencies_loads_steps_from_layer_metadata(self):
        """测试本地依赖准备依据 index 从每层 artifact 元数据读取步骤"""
        with patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step:
            prepare_build_dependencies("6", "amd64", "a3")

        run_prepare_step.assert_called_once_with("sii", "x86_64", "a3")

        with patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step:
            prepare_build_dependencies("7", "amd64", "a3")

        run_prepare_step.assert_not_called()

    def test_layer_prepare_checks_all_configured_artifacts(self):
        """测试构建前准备会检查每层 artifact 元数据中的全部 artifact"""
        with patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step, \
                patch("build_system.artifacts.prepare.build_source_wheel_artifacts"):
            prepare_build_dependencies(
                "4",
                "amd64",
                "a2",
            )

        self.assertEqual(
            [call.args[0] for call in run_prepare_step.call_args_list],
            [
                "cann_common",
                "mindstudio_jupyter",
                "torch_npu",
                "torch",
                "torchvision",
                "torchaudio",
                "torchcodec",
                "diffusers",
            ],
        )

        with patch("build_system.artifacts.prepare._run_prepare_step") as run_prepare_step:
            prepare_build_dependencies(
                "8",
                "amd64",
                "a2",
            )

        run_prepare_step.assert_called_once_with("cann_device_ops", "x86_64", "a2")

    def test_prepare_environment_exports_layer_context(self):
        """测试普通层 prepare 阶段只暴露当前镜像层上下文"""
        context = BuildContext(_PROJECT_ROOT)

        with prepare_environment(context, "4", "a2"):
            self.assertEqual(os.environ["SOURCE_ARTIFACT_BASE_IMAGE"], create_image_build_plan(context, "2", arch=None, device="a2").dest_image)
            self.assertEqual(os.environ["CANN_VERSION"], "9.0.0")
            self.assertEqual(os.environ["PYTHON_VERSION"], "3.13")
            self.assertEqual(os.environ["MAMBA_ENV"], "ascend-torch")

    def test_cann_artifacts_use_url_method(self):
        """测试 CANN 离线包使用通用 url artifact 下载方式"""
        context = BuildContext(_PROJECT_ROOT)
        artifacts = context.prepare_steps(4)
        self.assertIn("cann_common", artifacts)

        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "4-ascend-torch", "download.json"), encoding="utf-8") as f:
            data = json.load(f)

        self.assertEqual(data["cann_common"]["method"], "url")
        self.assertEqual(data["cann_common"]["cache_reuse"], "arch_bound")
        self.assertEqual(data["cann_common"]["download_script"], "4-ascend-torch/download/cann.sh")

    def test_cann_url_artifacts_download_into_cann_cache(self):
        """测试 CANN url artifact 下载到统一的设备缓存目录"""
        calls = []

        def fake_streaming_command(cmd, check=True, env=None):
            del check
            calls.append((cmd, env))

        with patch("build_system.artifacts.manager._run_streaming_command", side_effect=fake_streaming_command), \
             patch.dict(os.environ, {"CANN_VERSION": "8.5.1"}):
            _run_direct_download_artifact("cann_common", "x86_64", "a3")

        self.assertEqual(len(calls), 1)
        command, env = calls[0]
        self.assertIn("4-ascend-torch/download/cann.sh", command)
        self.assertEqual(env["ARTIFACT_VERSION"], "8.5.1")
        self.assertEqual(env["CPU_ARCH"], "x86_64")
        self.assertEqual(env["CONTAINER_ARCH"], "amd64")
        self.assertEqual(env["DEVICE"], "a3")
        self.assertEqual(env["ARTIFACT_CACHE_VERSION"], "8.5.1")
        self.assertTrue(env["ARTIFACT_CACHE_DIR"].endswith(os.path.join("tmp", "cann_common", "8.5.1", "amd64")))

    def test_list_prepare_artifacts_reports_download_cache_status_from_required_globs(self):
        """测试脚本下载产物列表通过 required_globs 判断缓存状态，不再显示脚本占位状态"""
        rows = list_prepare_artifacts(8, "amd64", "a2")
        cann_ops = next(row for row in rows if row["artifact"] == "cann_device_ops")

        self.assertIsInstance(cann_ops["cached"], bool)
        self.assertIn("cache_content", cann_ops)
        if cann_ops["cached"]:
            self.assertTrue(cann_ops["cache_content"].startswith(cann_ops["cache_dir"]))
        else:
            self.assertEqual(cann_ops["cache_content"], cann_ops["cache_dir"])
        self.assertIn(
            "Ascend-cann-910b-ops_9.0.0_linux-x86_64.run",
            "".join(_artifact_required_patterns("cann_device_ops", DOWNLOAD_ARTIFACTS["cann_device_ops"], "x86_64", "a2")),
        )

    def test_list_prepare_artifacts_reports_first_cached_content_path(self):
        """测试缓存命中时列表展示第一个 required_globs 匹配产物完整路径。"""
        cached_file = os.path.join(
            _PROJECT_ROOT,
            "tmp",
            "uv",
            "0.9.13",
            "amd64",
            "uv",
        )

        with patch("build_system.artifacts.manager.glob.glob", return_value=[cached_file]), \
                patch("build_system.artifacts.prepare._valid_cached_file", return_value=True):
            rows = list_prepare_artifacts(1, "amd64", "a2")

        uv = next(row for row in rows if row["artifact"] == "uv")
        self.assertTrue(uv["cached"])
        self.assertEqual(uv["cache_content"], cached_file)

    def test_cann_device_ops_url_uses_resolved_version_base_path(self):
        """测试 CANN ops 下载 URL 的 base path 正确替换版本号"""
        calls = []

        def fake_streaming_command(cmd, check=True, env=None):
            del check
            calls.append((cmd, env))

        with patch("build_system.artifacts.manager._run_streaming_command", side_effect=fake_streaming_command), \
             patch.dict(os.environ, {"CANN_VERSION": "9.0.0"}, clear=False):
            _run_direct_download_artifact("cann_device_ops", "x86_64", "a2")

        self.assertEqual(len(calls), 1)
        command, env = calls[0]
        self.assertIn("8-ascend-device/download/cann_device_ops.sh", command)
        self.assertEqual(
            env["DOWNLOAD_BASE_URL"],
            "https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/CANN/CANN%209.0.0",
        )
        self.assertEqual(env["DOWNLOAD_URL_TEMPLATE"], "{download_base_url}/{package}")
        self.assertEqual(env["ARTIFACT_CONTEXT_DEVICE_CANN_OPS_PACKAGE"], "Ascend-cann-910b-ops")
        self.assertTrue(
            env["ARTIFACT_CACHE_DIR"].endswith(os.path.join("tmp", "cann_device_ops", "9.0.0", "amd64", "a2"))
        )
        self.assertNotIn("{version", env["DOWNLOAD_BASE_URL"])

        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "8-ascend-device", "download", "cann_device_ops.sh"), encoding="utf-8") as f:
            script = f.read()
        self.assertIn('target="${cache_dir}/${package}"', script)
        self.assertNotIn('target="${cache_dir}/ops.run"', script)

    def test_ascend_torch_installs_cann_from_local_runfiles(self):
        """测试 CANN 安装不再通过 apt 下载或安装"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/cann_common/${CANN_VERSION}/${TARGETARCH}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/cann/", content)
        self.assertNotIn("COPY tmp/cann_device_ops/", content)
        self.assertIn('install_run "Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"', content)
        self.assertNotIn('--chip="${CANN_CHIP}"', content)
        self.assertNotIn("CANN_OPS_PACKAGE", content)
        self.assertNotIn("ops_run=", content)
        self.assertIn('install_run "Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"', content)
        self.assertNotIn("ops_pkg=", content)
        self.assertNotIn("ops.run", content)
        self.assertNotIn('if [ "${DEVICE}"', content)
        self.assertNotIn("apt-get download", content)
        self.assertNotIn("apt-get install -y --no-install-recommends ascend-cann", content)

    def test_ascend_device_layer_owns_cann_ops(self):
        """测试 CANN ops 从第 4 层抽离到独立第 8 层"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_layer = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "8-ascend-device.dockerfile"), encoding="utf-8") as f:
            device_layer = f.read()

        self.assertTrue(os.path.exists(os.path.join(_PROJECT_ROOT, "config", "artifacts", "8-ascend-device")))
        self.assertNotIn("tmp/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run", torch_layer)
        self.assertIn("tmp/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run", device_layer)
        self.assertIn('bash "${ops_run}" --install --force --nox11 --quiet --install-for-all', device_layer)
        self.assertNotIn("Ascend-cann-*-ops_", torch_layer)

    def test_device_layer_reconstructs_full_cann_tree_in_split_layers(self):
        """测试设备 ops 层完整承接安装树，并拆分大目录控制 COPY 层大小"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "8-ascend-device.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn('move_contents "${cann_root}/opp" "${split_root}/opp-rest"', content)
        self.assertIn('move_contents "${cann_root}/tools" "${split_root}/tools"', content)
        self.assertIn('rmdir "${src_dir}"', content)
        self.assertIn("COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/", content)
        self.assertIn('move_legacy_partition "${src_dir}/ops_legacy" "${device_kernel}"', content)
        self.assertIn('move_device_kernel_contents "${device_kernel_dir}"', content)
        self.assertIn("COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-device-rest/", content)
        self.assertIn("COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-legacy-a-m/", content)
        self.assertIn("COPY --from=builder /tmp/cann-layer-split/opp-tbe-kernel-legacy-n-z/", content)
        self.assertNotIn("opp-tbe-kernel-common", content)
        self.assertNotIn("opp-tbe-impl", content)
        for device_specific_token in (
            "ascend910b",
            "910b",
            "910B",
            "Ascend910",
            "Ascend-cann-910b-ops",
            "Ascend-cann-A3-ops",
            "Ascend-cann-950-ops",
            "a2)",
            "a3)",
            "a5)",
        ):
            self.assertNotIn(device_specific_token, content)
        self.assertNotIn("opp-tbe-kernel-0-7", content)
        self.assertNotIn("opp-tbe-impl-0-7", content)
        self.assertNotIn("COPY --from=builder /tmp/opp /usr/local/Ascend/cann-${CANN_VERSION}/opp", content)

    def test_device_layer_receives_cann_ops_package_from_device_manifest(self):
        """测试 CANN ops 包名前缀从 devices manifest 注入 Docker build args"""
        context = BuildContext(_PROJECT_ROOT)

        expected = {
            "a2": "Ascend-cann-910b-ops",
            "a3": "Ascend-cann-A3-ops",
            "a5": "Ascend-cann-950-ops",
        }
        with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            for device, package in expected.items():
                plan = create_image_build_plan(context, "8", arch="amd64", device=device)
                build_arg_values = [
                    plan.docker_cmd[i + 1]
                    for i, item in enumerate(plan.docker_cmd[:-1])
                    if item == "--build-arg"
                ]
                self.assertIn(f"CANN_OPS_PACKAGE={package}", build_arg_values)

    def test_device_layer_receives_cann_chip_from_device_manifest(self):
        """测试 CANN chip 参数从 devices manifest 注入 Docker build args"""
        context = BuildContext(_PROJECT_ROOT)

        expected = {
            "a2": "Ascend910B",
            "a3": "Ascend910_9391",
            "a5": "Ascend950",
        }
        with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            for device, chip in expected.items():
                plan = create_image_build_plan(context, "8", arch="amd64", device=device)
                build_arg_values = [
                    plan.docker_cmd[i + 1]
                    for i, item in enumerate(plan.docker_cmd[:-1])
                    if item == "--build-arg"
                ]
                self.assertIn(f"CANN_CHIP={chip}", build_arg_values)

    def test_ascend_torch_receives_torch_version_arg(self):
        """测试 index 4 的 Docker 构建接收 TORCH_VERSION"""
        context = BuildContext(_PROJECT_ROOT)

        with patch("build_system.planning.image.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            plan = create_image_build_plan(context, "4", arch="amd64", device="a2")

        build_arg_values = [
            plan.docker_cmd[i + 1]
            for i, item in enumerate(plan.docker_cmd[:-1])
            if item == "--build-arg"
        ]
        self.assertIn("TORCH_VERSION=2.11.0", build_arg_values)
        self.assertIn("TORCH_NPU_VERSION=2.11.0rc3", build_arg_values)

    def test_ascend_torch_uses_prepared_arch_wheels_without_shell_branch(self):
        """测试架构 wheel 选择前移到下载准备阶段"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/torch_npu-*.whl /tmp/", content)
        self.assertIn(
            "COPY tmp/mindstudio_jupyter/${MINDSTUDIO_JUPYTER_VERSION}/${TARGETARCH}/mindstudio_insight_jupyterlab-*.whl /tmp/",
            content,
        )
        self.assertIn(
            "COPY tmp/onnxruntime_cann/${ONNXRUNTIME_CANN_VERSION}/${TARGETARCH}/onnxruntime_cann-*.whl /tmp/",
            content,
        )
        self.assertIn(
            "COPY tmp/torchvision_npu/${TORCHVISION_VERSION}/${TARGETARCH}/torchvision_npu*.whl /tmp/",
            content,
        )
        self.assertIn("COPY tmp/torchcodec/${TORCHCODEC_VERSION}/${TARGETARCH}/torchcodec-*.whl /tmp/", content)
        self.assertIn("COPY tmp/yunchang/${YUNCHANG_VERSION}/yunchang-*.whl /tmp/", content)
        self.assertIn("uv pip install /tmp/onnxruntime_cann-*.whl /tmp/torch_npu-*.whl", content)
        self.assertNotIn("COPY config/requirements/${TARGETARCH}.txt ${REQUIREMENTS_DIR}/arch.txt", content)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/arch.txt", content)
        self.assertNotIn('if [ "$TARGETARCH" = "amd64" ]', content)
        self.assertNotIn('if [ "$TARGETARCH" = "arm64" ]', content)
        self.assertNotIn("ls /tmp/torch_npu-", content)

    def test_runtime_base_network_clones_are_documented_for_cache_migration(self):
        """测试仍留在 Dockerfile 的重网络操作有显式缓存迁移说明"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "7-ascend-runtime-base.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("TODO(cache-phase)", content)
        self.assertIn("config/artifacts/7-ascend-runtime-base", content)

    def test_torchvision_npu_is_installed_in_ascend_torch_layer(self):
        """测试 torchvision-npu 前移到 ascend-torch 层"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            ascend_torch_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent_base_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "7-ascend-runtime-base.dockerfile"), encoding="utf-8") as f:
            agent_incremental_dockerfile = f.read()

        self.assertIn("COPY tmp/torchvision_npu/${TORCHVISION_VERSION}/${TARGETARCH}/torchvision_npu*.whl /tmp/", ascend_torch_dockerfile)
        self.assertIn("/tmp/torchvision_npu-*.whl", ascend_torch_dockerfile)
        self.assertNotIn("git clone https://gitcode.com/Ascend/vision.git", ascend_torch_dockerfile)
        self.assertNotIn("uv pip install dist/torchvision_npu*.whl", ascend_torch_dockerfile)
        self.assertNotIn("torchvision_npu", agent_base_dockerfile)
        self.assertNotIn("Ascend/vision", agent_base_dockerfile)
        self.assertNotIn("torchvision_npu", agent_incremental_dockerfile)

    def test_arch_requirements_stay_aligned_with_documented_exceptions(self):
        """测试架构 requirements 只保留明确的 wheel 可用性差异"""
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            dockerfile = f.read()

        self.assertFalse(requirement_file_exists("amd64.txt"))
        self.assertFalse(requirement_file_exists("arm64.txt"))
        self.assertIn("COPY tmp/torchcodec/${TORCHCODEC_VERSION}/${TARGETARCH}/torchcodec-*.whl /tmp/", dockerfile)
        self.assertIn("decord2==3.3.0", common_requirements)
        self.assertNotIn("decord==0.6.0", common_requirements)
        self.assertNotIn("intel_extension_for_pytorch", common_requirements)
        self.assertNotIn("COPY config/requirements/${TARGETARCH}.txt ${REQUIREMENTS_DIR}/arch.txt", dockerfile)

    def test_download_prepares_targetarch_wheel_names(self):
        """测试下载准备阶段生成 Dockerfile 固定读取的架构 wheel 名称"""
        calls = []

        def fake_streaming_command(cmd, check=True, env=None):
            del check
            calls.append((cmd, env))

        with patch("build_system.artifacts.manager._run_streaming_command", side_effect=fake_streaming_command):
            _run_direct_download_artifact("torch_npu", "x86_64")
            _run_direct_download_artifact("mindstudio_jupyter", "aarch64")

        self.assertTrue(any("4-ascend-torch/download/torch_npu.sh" in cmd for cmd, _ in calls))
        self.assertTrue(any("4-ascend-torch/download/mindstudio_jupyter.sh" in cmd for cmd, _ in calls))
        self.assertTrue(any(env["CONTAINER_ARCH"] == "amd64" for _, env in calls))
        self.assertTrue(any(env["CONTAINER_ARCH"] == "arm64" for _, env in calls))

    def test_torch_npu_uses_ascend_release_url(self):
        """测试 torch_npu 通过 Ascend release URL 准备本地 wheel。"""
        artifact = DOWNLOAD_ARTIFACTS["torch_npu"]

        self.assertEqual(artifact["type"], "url")
        self.assertEqual(artifact["download_script"], "4-ascend-torch/download/torch_npu.sh")
        self.assertEqual(
            artifact["download_url_template"],
            "https://gitcode.com/Ascend/pytorch/releases/download/{release_tag}/{wheel}",
        )
        self.assertNotIn("package", artifact)
        self.assertNotIn("python_version", artifact)

        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "4-ascend-torch", "download", "torch_npu.sh"), encoding="utf-8") as f:
            script = f.read()
        self.assertIn("v26.1.0-beta.1-pytorch2.11.0", script)
        self.assertIn("torch_npu-2.11.0rc3-cp313-cp313-manylinux_2_28_x86_64.whl", script)
        self.assertIn("torch_npu-2.11.0rc3-cp313-cp313-manylinux_2_28_aarch64.whl", script)

    def test_pip_wheel_artifact_uses_artifact_key_as_package_name(self):
        """测试 pip_wheel artifact 使用 artifact key 作为包名并下载到架构缓存目录。"""
        calls = []

        def fake_command(cmd, check=True, stream=False, prefix=None):
            del check
            self.assertTrue(stream)
            self.assertEqual(prefix, "download:amd64:a2:torch")
            calls.append(cmd)
            cache_dir = cmd.split(" -d ", 1)[1].split(" ", 1)[0].strip("'")
            os.makedirs(cache_dir, exist_ok=True)
            with open(os.path.join(cache_dir, "torch-2.11.0-cp313-none-any.whl"), "w", encoding="utf-8") as f:
                f.write("wheel")

        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = {
                "wheel_variant": "cpu",
                "version": "2.11.0",
                "required_globs": ["torch-*.whl"],
                "python_version": "3.13",
                "implementation": "CPython",
                "abi": "cp313",
                "platform_template": "manylinux_2_28_{cpu_arch}",
                "index_url": "https://download.pytorch.org/whl/cpu/",
                "extra_index_urls": ["https://pypi.tuna.tsinghua.edu.cn/simple"],
            }
            with patch("build_system.artifacts.metadata.SOFTWARE_PATH", os.path.join(tmpdir, "tmp")), \
                 patch("build_system.artifacts.prepare._valid_wheel", side_effect=lambda path: os.path.exists(path)), \
                 patch("build_system.artifacts.prepare._run_command", side_effect=fake_command):
                _download_pip_wheel_artifact("torch", artifact, "x86_64")

            self.assertTrue(os.path.isdir(os.path.join(tmpdir, "tmp", "torch", "2.11.0", "amd64")))
            self.assertTrue(os.path.exists(os.path.join(tmpdir, "tmp", "torch", "2.11.0", "amd64", "torch-2.11.0-cp313-none-any.whl")))
            self.assertTrue(any("--platform manylinux_2_28_x86_64" in call for call in calls))
            self.assertTrue(any("--progress-bar raw" in call for call in calls))
            self.assertTrue(any("torch==2.11.0" in call for call in calls))

    def test_torchcodec_uses_pip_wheel_artifact_aligned_with_torch_stack(self):
        """测试 torchcodec 不再源码构建，而是按 PyPI wheel 下载架构 wheel"""
        artifact = DOWNLOAD_ARTIFACTS["torchcodec"]

        self.assertNotIn("torchcodec", SOURCE_WHEEL_ARTIFACTS)
        self.assertEqual(artifact["type"], "pip_wheel")
        self.assertNotIn("wheel_variant", artifact)
        self.assertEqual(artifact["version"], "${TORCHCODEC_VERSION:-0.11.1}")
        self.assertEqual(artifact["required_globs"], ["torchcodec-*.whl"])
        self.assertNotIn("package", artifact)
        self.assertNotIn("wheel_glob", artifact)
        self.assertEqual(artifact["index_url"], "${NPU_CORE_PIP_EXTRA_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}")
        self.assertIn("${NPU_CORE_PIP_INDEX_URL:-https://download.pytorch.org/whl/cpu/}", artifact["extra_index_urls"])

    def test_torchvision_declares_cpu_wheel_variant(self):
        """测试 torchvision 直接使用软件名作为缓存名，并由 wheel_variant 标识 CPU wheel。"""
        artifact = DOWNLOAD_ARTIFACTS["torchvision"]

        self.assertEqual(artifact["type"], "pip_wheel")
        self.assertEqual(artifact["wheel_variant"], "cpu")
        self.assertEqual(artifact["version"], "${TORCHVISION_VERSION:-0.26.0}")
        self.assertEqual(artifact["required_globs"], ["torchvision-*.whl"])

    def test_triton_ascend_uses_local_cp313_wheel(self):
        """测试 triton-ascend 通过华为云镜像下载 cp313 wheel，而不是源码构建或 PyPI 旧版本"""
        artifact = DOWNLOAD_ARTIFACTS["triton_ascend"]

        with open(requirement_file("ascend-infer.txt"), encoding="utf-8") as f:
            infer_requirements = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "requirements", "common", "exclude.txt"), encoding="utf-8") as f:
            common_excludes = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertNotIn("triton_ascend", SOURCE_WHEEL_ARTIFACTS)
        self.assertEqual(artifact["type"], "url")
        self.assertEqual(artifact["version"], "${TRITON_ASCEND_VERSION:-3.2.1}")
        self.assertEqual(artifact["cache_reuse"], "arch_bound")
        self.assertEqual(artifact["download_script"], "4-ascend-torch/download/triton_ascend.sh")
        self.assertIn("mirrors.huaweicloud.com/ascend/repos/pypi/triton-ascend", artifact["download_url_template"])
        self.assertIn("manylinux_2_27_{cpu_arch}.manylinux_2_28_{cpu_arch}.whl", artifact["download_url_template"])
        self.assertEqual(
            artifact["required_globs"],
            ["triton_ascend-{version}-cp313-cp313-manylinux_2_27_{cpu_arch}.manylinux_2_28_{cpu_arch}.whl"],
        )
        self.assertNotIn("triton-ascend==3.2.0", infer_requirements)
        self.assertIn("COPY tmp/triton_ascend/${TRITON_ASCEND_VERSION}/${TARGETARCH}/triton_ascend-*.whl", torch_dockerfile)
        self.assertIn("/tmp/triton_ascend-*.whl", torch_dockerfile)
        self.assertIn("--exclude ${REQUIREMENTS_DIR}/exclude.txt --no-cache-dir", torch_dockerfile)
        self.assertNotIn("COPY tmp/triton_ascend", infer_dockerfile)
        self.assertNotIn("uv pip install /tmp/triton_ascend-*.whl", infer_dockerfile)

    def test_onnxruntime_cann_prepare_reuses_cached_wheel(self):
        """测试 onnxruntime-cann 源码构建产物缓存到宿主机 tmp 后复用"""
        cached_wheel = os.path.join(_PROJECT_ROOT, "tmp", "onnxruntime_cann", "1.24.4", "amd64", "onnxruntime_cann-1.24.4-cp313.whl")

        with patch("build_system.artifacts.prepare._valid_wheel", return_value=True), \
                patch("build_system.artifacts.manager.glob.glob", return_value=[cached_wheel]), \
                patch("build_system.artifacts.prepare._run_command") as run_command, \
                patch("build_system.artifacts.manager.os.makedirs"):
            _build_source_wheel_artifact("onnxruntime_cann", "x86_64")

        run_command.assert_not_called()

    def test_onnxruntime_cann_prepare_exports_docker_build_artifact(self):
        """测试 onnxruntime-cann 通过 Docker 构建并导出本地缓存产物"""
        commands = []

        def fake_run_command(command, check=True, stream=False, prefix=None, env=None):
            del check
            del env
            self.assertTrue(stream)
            self.assertIn("source:amd64:a2:onnxruntime_cann", prefix)
            commands.append(command)

        built_wheel = os.path.join(_PROJECT_ROOT, "tmp", "onnxruntime_cann", "1.24.4", "amd64", "onnxruntime_cann-1.24.4-cp313.whl")

        def fake_glob(pattern):
            if pattern.endswith("onnxruntime_cann-*.whl") and commands:
                return [built_wheel]
            return []

        with patch("build_system.artifacts.prepare._valid_wheel", side_effect=lambda path: path == built_wheel), \
                patch("build_system.artifacts.manager.glob.glob", side_effect=fake_glob), \
                patch("build_system.artifacts.manager.os.makedirs"), \
                patch("build_system.artifacts.prepare._run_command", side_effect=fake_run_command):
            _build_source_wheel_artifact("onnxruntime_cann", "x86_64")

        command = commands[0]
        self.assertIn("docker buildx build", command)
        self.assertIn("--platform linux/amd64", command)
        self.assertIn("--output type=local,dest=", command)
        self.assertIn("--build-context host_tmp=", command)
        self.assertIn(".source-context/amd64", command)
        self.assertIn("tmp/onnxruntime_cann/1.24.4/amd64", command)
        self.assertIn("--build-arg SOURCE_ARTIFACT=onnxruntime_cann", command)
        self.assertIn("--build-arg SOURCE_ARTIFACT_SCRIPT=4-ascend-torch/build/onnxruntime_cann.sh", command)
        self.assertIn("--build-arg PYTHON_VERSION=3.13", command)
        self.assertIn("--build-arg MAMBA_ENV=ascend-torch", command)
        self.assertIn("--build-arg TORCH_NPU_VERSION=2.11.0rc3", command)
        self.assertIn("--build-arg DEVICE=a2", command)
        self.assertIn("--build-arg SOURCE_REPO=https://gitcode.com/gh_mirrors/on/onnxruntime.git", command)
        self.assertIn("--build-arg SOURCE_REF=v1.24.4", command)
        self.assertNotIn("PYTHON_VERSION=place_holder", command)
        self.assertNotIn("INSTALL_CANN", command)
        self.assertIn("build-source-artifact.dockerfile", command)

    def test_source_artifact_host_context_only_links_required_inputs(self):
        """测试源码构建 host context 只暴露脚本需要的缓存输入"""
        host_artifact = SOURCE_WHEEL_ARTIFACTS["torchvision_npu"]["host_context_artifacts"][0]
        with tempfile.TemporaryDirectory() as tmpdir:
            software_path = os.path.join(tmpdir, "tmp")
            host_artifact_version = resolve_env_var(DOWNLOAD_ARTIFACTS[host_artifact]["version"])
            host_artifact_dir = os.path.join(software_path, host_artifact, host_artifact_version, "amd64")
            os.makedirs(host_artifact_dir)
            wheel = os.path.join(host_artifact_dir, f"{host_artifact}-{host_artifact_version}-cp313-cp313-linux_x86_64.whl")
            with open(wheel, "wb") as f:
                f.write(b"wheel")
            os.makedirs(os.path.join(software_path, "cann_common", "9.0.0", "amd64"))

            with patch("build_system.artifacts.metadata.SOFTWARE_PATH", software_path):
                context_dir = artifacts._source_artifact_host_context_dir(["torchvision_npu"], "x86_64")

            self.assertTrue(os.path.isfile(os.path.join(
                context_dir,
                host_artifact,
                host_artifact_version,
                "amd64",
                f"{host_artifact}-{host_artifact_version}-cp313-cp313-linux_x86_64.whl",
            )))
            self.assertFalse(os.path.exists(os.path.join(context_dir, "cann_common")))

    def test_source_artifact_build_uses_writable_docker_config_when_default_is_read_only(self):
        """测试源码构建遇到只读 Docker config 时切到缓存目录下的可写副本"""
        with tempfile.TemporaryDirectory() as tmpdir:
            readonly_config = os.path.join(tmpdir, "readonly-docker")
            software_path = os.path.join(tmpdir, "tmp")
            os.makedirs(os.path.join(readonly_config, "buildx", "instances"))
            os.makedirs(software_path)
            with open(os.path.join(readonly_config, "config.json"), "w", encoding="utf-8") as f:
                f.write("{}")

            with patch("build_system.artifacts.metadata.SOFTWARE_PATH", software_path), \
                    patch("build_system.artifacts.prepare._docker_config_can_record_activity", side_effect=[False, True]), \
                    patch.dict(os.environ, {"DOCKER_CONFIG": readonly_config}, clear=False):
                env = artifacts._source_artifact_docker_env()

            self.assertTrue(env["DOCKER_CONFIG"].startswith(os.path.join(software_path, ".docker-config")))
            self.assertTrue(os.path.exists(os.path.join(env["DOCKER_CONFIG"], "config.json")))
            self.assertTrue(os.path.isdir(os.path.join(env["DOCKER_CONFIG"], "buildx", "activity")))

    def test_source_artifact_batch_skips_cached_members(self):
        """测试批量源码构建只把未缓存的 artifact 放入 buildx manifest"""
        commands = []
        cached_wheel = os.path.join(
            _PROJECT_ROOT,
            "tmp",
            "onnxruntime_cann",
            "1.24.4",
            "amd64",
            "onnxruntime_cann-1.24.4-cp313.whl",
        )
        built_wheel = os.path.join(
            _PROJECT_ROOT,
            "tmp",
            "yunchang",
            "latest",
            "amd64",
            "yunchang-0.1.0-cp313.whl",
        )

        def fake_glob(pattern):
            if pattern.endswith("onnxruntime_cann-*.whl"):
                return [cached_wheel]
            if pattern.endswith("yunchang-*.whl") and commands:
                return [built_wheel]
            return []

        def fake_run_command(command, check=True, stream=False, prefix=None, env=None):
            del check
            del env
            self.assertTrue(stream)
            self.assertIn("source:amd64:a2:yunchang", prefix)
            self.assertNotIn("onnxruntime_cann", prefix)
            commands.append(command)

        with patch("build_system.artifacts.prepare._valid_wheel", side_effect=lambda path: path in {cached_wheel, built_wheel}), \
                patch("build_system.artifacts.manager.glob.glob", side_effect=fake_glob), \
                patch("build_system.artifacts.manager.os.makedirs"), \
                patch("build_system.artifacts.prepare._run_command", side_effect=fake_run_command):
            build_source_wheel_artifacts(["onnxruntime_cann", "yunchang"], "x86_64", "a2")

        self.assertEqual(len(commands), 1)
        command = commands[0]
        self.assertIn("--build-arg SOURCE_ARTIFACT=yunchang", command)
        self.assertIn('"name":"yunchang"', command)
        self.assertNotIn('"name":"onnxruntime_cann"', command)

    def test_source_artifact_batch_caches_successful_outputs_before_failing(self):
        """测试批量源码构建部分失败时，成功产物仍复制进标准缓存目录"""
        with tempfile.TemporaryDirectory() as tmpdir:
            software_path = os.path.join(tmpdir, "tmp")
            output_root = os.path.join(software_path, ".source-build", "amd64", "a2", "batch")
            built_dir = os.path.join(output_root, "onnxruntime_cann")
            status_dir = os.path.join(output_root, ".source-status")
            os.makedirs(built_dir)
            os.makedirs(status_dir)
            built_wheel = os.path.join(built_dir, "onnxruntime_cann-1.24.4-cp313.whl")

            def fake_batch_output_dir(artifact_names, cpu_arch, device):
                del artifact_names, cpu_arch, device
                return output_root

            def fake_host_context_dir(artifact_names, cpu_arch, device):
                del artifact_names, cpu_arch, device
                return os.path.join(software_path, ".source-context", "amd64")

            def fake_run_command(command, check=True, stream=False, prefix=None, env=None):
                del command, check, stream, prefix, env
                os.makedirs(built_dir, exist_ok=True)
                os.makedirs(status_dir, exist_ok=True)
                with open(built_wheel, "wb") as f:
                    f.write(b"wheel")
                with open(os.path.join(status_dir, "onnxruntime_cann.json"), "w", encoding="utf-8") as f:
                    json.dump({"name": "onnxruntime_cann", "status": "ok", "phase": "build"}, f)
                with open(os.path.join(status_dir, "yunchang.json"), "w", encoding="utf-8") as f:
                    json.dump({
                        "name": "yunchang",
                        "status": "failed",
                        "phase": "build",
                        "message": "exit 1",
                    }, f)

            with patch("build_system.artifacts.metadata.SOFTWARE_PATH", software_path), \
                    patch("build_system.artifacts.prepare._source_artifact_batch_output_dir", side_effect=fake_batch_output_dir), \
                    patch("build_system.artifacts.prepare._source_artifact_host_context_dir", side_effect=fake_host_context_dir), \
                    patch("build_system.artifacts.prepare._run_command", side_effect=fake_run_command), \
                    patch("build_system.artifacts.prepare._valid_wheel", side_effect=lambda path: os.path.exists(path)), \
                    patch("build_system.artifacts.prepare._source_artifact_docker_env", return_value=os.environ.copy()):
                with self.assertRaisesRegex(RuntimeError, "已缓存成功产物"):
                    build_source_wheel_artifacts(["onnxruntime_cann", "yunchang"], "x86_64", "a2")

            cached_wheel = os.path.join(
                software_path,
                "onnxruntime_cann",
                resolve_env_var(SOURCE_WHEEL_ARTIFACTS["onnxruntime_cann"]["version"]),
                "amd64",
                "onnxruntime_cann-1.24.4-cp313.whl",
            )
            self.assertTrue(os.path.exists(cached_wheel))
        self.assertFalse(glob.glob(os.path.join(software_path, "yunchang", "latest", "*.whl")))

    def test_multi_wheel_source_artifact_requires_each_wheel_family(self):
        """测试多 wheel 源码产物需要每类原始 wheel 都存在"""
        commands = []

        def fake_run_command(command, check=True, stream=False, prefix=None, env=None):
            del check
            del env
            self.assertTrue(stream)
            self.assertIn("source:amd64:a2:sgl_kernel_npu", prefix)
            commands.append(command)

        deep_ep_wheel = os.path.join(_PROJECT_ROOT, "tmp", "sgl_kernel_npu", "latest", "amd64", "deep_ep-0.1.0.whl")
        sgl_kernel_wheel = os.path.join(_PROJECT_ROOT, "tmp", "sgl_kernel_npu", "latest", "amd64", "sgl_kernel_npu-0.1.0.whl")

        def fake_glob(pattern):
            if not commands:
                return []
            if pattern.endswith("deep_ep*.whl"):
                return [deep_ep_wheel]
            if pattern.endswith("sgl_kernel_npu*.whl"):
                return [sgl_kernel_wheel]
            return []

        with patch("build_system.artifacts.prepare._valid_wheel", side_effect=lambda path: path in {deep_ep_wheel, sgl_kernel_wheel}), \
                patch("build_system.artifacts.manager.glob.glob", side_effect=fake_glob), \
                patch("build_system.artifacts.manager.os.makedirs"), \
                patch("build_system.artifacts.prepare._run_command", side_effect=fake_run_command):
            _build_source_wheel_artifact("sgl_kernel_npu", "x86_64")

        command = commands[0]
        self.assertIn("tmp/sgl_kernel_npu/latest/amd64", command)
        self.assertIn("--build-arg SOURCE_ARTIFACT=sgl_kernel_npu", command)
        self.assertIn("--build-arg SOURCE_ARTIFACT_SCRIPT=9-ascend-infer/build/sgl_kernel_npu.sh", command)

    def test_artifacts_public_api_exposes_prepare_and_metadata(self):
        """测试 artifacts 对外暴露准备入口和只读元数据查询"""
        import build_system.artifacts.manager as artifacts

        public_artifact_defs = [
            name for name in dir(artifacts)
            if not name.startswith("_") and callable(getattr(artifacts, name))
        ]
        self.assertIn("prepare_build_dependencies", artifacts.__all__)
        self.assertIn("supported_prepare_steps", artifacts.__all__)
        self.assertIn("resolve_env_var", artifacts.__all__)

    def test_rust_toolchain_download_is_script_owned(self):
        """测试 Rust 工具链特殊下载逻辑归属 download 脚本"""
        calls = []

        def fake_streaming_command(cmd, check=True, env=None):
            del check
            calls.append((cmd, env))

        with patch("build_system.artifacts.manager._run_streaming_command", side_effect=fake_streaming_command):
            _run_direct_download_artifact("rustup", "x86_64")

        command, env = calls[0]
        self.assertIn("1-ubuntu/download/rustup.sh", command)
        self.assertEqual(env["ARTIFACT_CACHE_VERSION"], "stable")
        self.assertTrue(env["ARTIFACT_CACHE_DIR"].endswith(os.path.join("tmp", "rustup", "stable", "amd64")))
        self.assertNotIn("ARTIFACT_CONTEXT_TARGET", env)
        self.assertNotIn("docker buildx build", command)

    def test_downloads_stream_progress_to_terminal(self):
        """测试大文件下载不捕获输出，wget 进度可直接显示在终端"""
        with patch("build_system.artifacts.manager.os.path.exists", return_value=False), \
                patch("build_system.artifacts.manager.os.makedirs"), \
                patch("build_system.artifacts.prepare._run_command") as run_command, \
                patch("build_system.artifacts.prepare._run_streaming_command") as run_streaming_command:
            _download_cpu_arch_file("https://example.com/pkg.whl", "/tmp/pkg.whl")

        run_streaming_command.assert_called_once()
        run_command.assert_not_called()
        self.assertIn("--progress=dot:giga", run_streaming_command.call_args.args[0])

    def test_memfabric_zbal_is_source_built_for_cp313_layer(self):
        """测试 cp313 推理层从源码缓存安装 memfabric-zbal。"""
        with open(requirement_file("ascend-infer.txt"), encoding="utf-8") as f:
            infer_requirements = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "requirements", "common", "exclude.txt"), encoding="utf-8") as f:
            common_excludes = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "9-ascend-infer", "build.json"), encoding="utf-8") as f:
            infer_artifacts = json.load(f)

        self.assertNotIn("# memfabric-zbal==1.1.0", infer_requirements)
        self.assertNotIn("memfabric-hybrid", infer_requirements)
        self.assertIn("ml-dtypes", infer_requirements)
        self.assertIn("outlines-core==0.2.11", infer_requirements)
        self.assertIn("outlines-core", common_excludes)
        self.assertNotIn("memfabric-zbal", common_excludes)
        self.assertIn("memfabric_zbal", infer_artifacts)
        self.assertEqual(infer_artifacts["memfabric_zbal"]["cache_reuse"], "arch_bound")
        self.assertEqual(infer_artifacts["memfabric_zbal"]["repo"]["url"], "https://gitcode.com/Ascend/memfabric_hybrid.git")
        self.assertEqual(infer_artifacts["memfabric_zbal"]["repo"]["ref"], "release/1.1")
        self.assertIn("COPY tmp/memfabric_zbal/${MEMFABRIC_ZBAL_VERSION}/${TARGETARCH}/memfabric_zbal-*.whl /tmp/", infer_dockerfile)
        self.assertIn('uv pip install /tmp/memfabric_zbal-*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn("/tmp/memfabric_zbal-*.whl", infer_dockerfile)
        self.assertNotIn("vllm-ascend .* requires memfabric-zbal", infer_dockerfile)
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "9-ascend-infer", "build", "vllm_ascend.sh"), encoding="utf-8") as f:
            vllm_ascend_script = f.read()
        self.assertIn("s/^memfabric_hybrid$/memfabric-zbal==1.1.0/", vllm_ascend_script)
        self.assertIn("s/^memcache_hybrid$/# skipped for cp313 base image: memcache_hybrid/", vllm_ascend_script)
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "9-ascend-infer", "build", "memfabric_zbal.sh"), encoding="utf-8") as f:
            memfabric_zbal_script = f.read()
        self.assertIn('cd "${SOURCE_DIR}/app/zbal/src/python"', memfabric_zbal_script)
        self.assertIn("bfa3dadb40ad2e30d8805c448a70a03c63e813d0", memfabric_zbal_script)
        self.assertIn("memfabric_zbal source ref drifted", memfabric_zbal_script)
        self.assertIn("python setup.py bdist_wheel", memfabric_zbal_script)
        self.assertIn("memfabric_zbal wheel does not match current Python ABI", memfabric_zbal_script)

    def test_vllm_ascend_does_not_patch_triton_libdevice_pow_during_source_build(self):
        """测试 vllm-ascend 源码构建阶段不修改源码 pow 路径。"""
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "9-ascend-infer", "build", "vllm_ascend.sh"), encoding="utf-8") as f:
            vllm_ascend_script = f.read()

        self.assertNotIn("triton\\.language\\.extra\\.ascend\\.libdevice\\.pow", vllm_ascend_script)
        self.assertNotIn("triton.language.extra.ascend.libdevice.pow", vllm_ascend_script)

    def test_vllm_ascend_patches_triton_libdevice_pow_path_in_site_packages(self):
        """测试 vllm-ascend 安装到 site-packages 后再修正 triton libdevice pow 路径。"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("TODO(remove-after-upstream-fix)", infer_dockerfile)
        self.assertIn("vLLM Ascend", infer_dockerfile)
        self.assertIn("python -c 'import sysconfig; print(sysconfig.get_path(\"purelib\"))'", infer_dockerfile)
        self.assertIn('"${site_packages}/vllm_ascend"', infer_dockerfile)
        self.assertIn("vllm-ascend pow patch", infer_dockerfile)
        self.assertIn(
            "s/triton\\.language\\.extra\\.ascend\\.libdevice\\.pow/triton.language.extra.libdevice.pow/g",
            infer_dockerfile,
        )
        install_block = infer_dockerfile.split("# Source-built inference wheels are prepared", 1)[1]
        install_block = install_block.split("# TODO(remove-after-upstream-fix)", 1)[0]
        self.assertNotIn("triton\\.language\\.extra\\.ascend\\.libdevice\\.pow", install_block)

    def test_ubuntu_uses_prepared_targetarch_uv_without_shell_branch(self):
        """测试 uv 架构选择前移到下载准备阶段"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/uv/${UV_VERSION}/${TARGETARCH}/ /usr/local/bin/", content)
        self.assertNotIn("UV_ARCH=", content)
        self.assertNotIn("uv-${UV_ARCH}", content)


    def test_rust_toolchain_prefers_huaweicloud_before_rsproxy(self):
        """Rust 离线下载默认优先华为云镜像，rsproxy 仅作为后置 fallback。"""
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "1-ubuntu", "download", "rustup.sh"), encoding="utf-8") as f:
            content = f.read()

        huaweicloud_index = content.index("https://repo.huaweicloud.com/rustup/dist")
        rsproxy_index = content.index("https://rsproxy.cn/dist")
        self.assertLess(huaweicloud_index, rsproxy_index)

    def test_rustup_runtime_is_prepared_in_ubuntu_layer(self):
        """测试 Rust 工具链前移到准备阶段，避免 Docker build 再执行 rustup 联网安装"""
        context = BuildContext(_PROJECT_ROOT)
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "1-ubuntu", "download.json"), encoding="utf-8") as f:
            ubuntu_artifacts = json.load(f)
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("rustup", ubuntu_artifacts)
        self.assertIn("rustup", context.prepare_steps("1"))
        self.assertIn("COPY tmp/rustup/${RUSTUP_VERSION}/${TARGETARCH}/rust/ /usr/share/rust/", content)
        self.assertIn("CARGO_HOME=/usr/share/rust/cargo", content)
        self.assertIn("CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse", content)
        self.assertIn('[source.crates-io]', content)
        self.assertIn("replace-with = 'mirror'", content)
        self.assertIn('[source.mirror]', content)
        self.assertIn('registry = "sparse+https://mirrors.tuna.tsinghua.edu.cn/crates.io-index/"', content)
        self.assertIn('[registries.mirror]', content)
        self.assertIn('index = "sparse+https://mirrors.tuna.tsinghua.edu.cn/crates.io-index/"', content)
        self.assertIn('> "${CARGO_HOME}/config.toml"', content)
        self.assertIn("PATH=$PATH:/usr/share/node-linux-${TARGETARCH}/bin:/usr/share/rust/bin", content)
        self.assertNotIn("rustup-init.sh", content)

    def test_dockerignore_excludes_prepared_rust_docs(self):
        """测试构建上下文不携带预制 Rust 文档目录"""
        with open(os.path.join(_PROJECT_ROOT, ".dockerignore"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("!tmp/**/rust/", content)
        self.assertIn("tmp/**/rust/share/doc/**", content)

    def test_node_runtime_is_prepared_in_ubuntu_layer(self):
        """测试 Node.js 运行时前移到 ubuntu 基础层"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            ubuntu = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent = f.read()

        self.assertIn("COPY tmp/nodejs/${NODEJS_VERSION}/${TARGETARCH}/ /usr/share/node-linux-${TARGETARCH}", ubuntu)
        self.assertIn("PATH=$PATH:/usr/share/node-linux-${TARGETARCH}/bin:/usr/share/rust/bin", ubuntu)
        self.assertNotIn("COPY tmp/nodejs/${NODEJS_VERSION}/${TARGETARCH}", agent)
        self.assertIn("export PATH=\\$PATH:/usr/share/node-linux-\\${TARGETARCH}/bin:/usr/share/rust/bin", ubuntu)
        self.assertIn('ln -sf "${tool}" "/usr/local/bin/$(basename "${tool}")"', agent)

    def test_python_layer_does_not_write_unused_cpu_arch_marker(self):
        """测试 python 层不再写未使用的架构标记文件"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("cpu_arch_", content)
        self.assertNotIn('if [ ${TARGETARCH} = "amd64" ]', content)

    def test_start_script_has_interpreter_and_default_command(self):
        """测试 start.sh 不是空 executable，避免 exec format error"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("echo '#!/usr/bin/env bash'", content)
        self.assertIn('echo \'exec "$@"\'', content)
        self.assertIn('ENTRYPOINT ["/usr/local/bin/start.sh"]', content)
        self.assertIn('CMD ["/bin/bash"]', content)
        self.assertNotIn("touch /usr/local/bin/start.sh", content)

    def test_ascend_images_use_shared_dependency_excludes(self):
        """测试昇腾 NPU 共享依赖只在 ascend-torch 层安装一次"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_layer = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_layer = f.read()

        normalized = " ".join(torch_layer.split())
        self.assertIn("COPY tmp/torch/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/pip/", torch_layer)
        self.assertIn("COPY tmp/torchvision/${TORCHVISION_VERSION}/${TARGETARCH}/*.whl /tmp/pip/", torch_layer)
        self.assertIn("COPY tmp/torchaudio/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/pip/", torch_layer)
        self.assertIn("COPY tmp/diffusers/${DIFFUSERS_VERSION}/*.whl /tmp/pip/", torch_layer)
        self.assertIn('[python-deps] installing npu-core.txt', torch_layer)
        self.assertIn('[python-deps] installing npu-media.txt', torch_layer)
        self.assertIn('[python-deps] installing npu-modeling.txt', torch_layer)
        self.assertIn('[python-deps] installing npu-data-tools.txt', torch_layer)
        self.assertIn('[python-deps] installing npu-dev-tools.txt', torch_layer)
        self.assertIn('[python-deps] cleaning uv cache after base NPU dependencies', torch_layer)
        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/npu-core.txt", torch_layer)
        self.assertIn("--find-links /tmp/pip", torch_layer)
        core_install = torch_layer.split("RUN echo \"[python-deps] installing npu-media.txt\"", 1)[0]
        self.assertNotIn("--no-index", core_install)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/npu.txt", torch_layer)
        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/npu-media.txt", torch_layer)
        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/npu-modeling.txt", torch_layer)
        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/npu-data-tools.txt", torch_layer)
        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/npu-dev-tools.txt", torch_layer)
        self.assertNotIn("-r ${REQUIREMENTS_DIR}/npu-media.txt \\\n      -r ${REQUIREMENTS_DIR}/npu-modeling.txt", torch_layer)
        self.assertIn("--exclude ${REQUIREMENTS_DIR}/exclude.txt", normalized)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/npu.txt", mind_layer)
        for content in (torch_layer, mind_layer):
            self.assertNotIn("--no-config", content)
            self.assertNotIn("--default-index", content)
            self.assertNotIn("--index-strategy", content)
            self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/npu.txt --exclude /tmp/exclude.txt", content)
        self.assertNotIn("pip freeze", torch_layer)

    def test_uv_global_config_includes_cpu_torch_index(self):
        """测试全局 uv 配置包含 PyTorch CPU 源"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("UV_HTTP_TIMEOUT=120", content)
        self.assertIn("index-strategy = \"unsafe-best-match\"", content)
        self.assertIn("https://pypi.tuna.tsinghua.edu.cn/simple", content)
        self.assertNotIn("https://pypi.org/simple", content)
        self.assertIn("download.pytorch.org/whl/cpu", content)

        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_content = f.read()
        self.assertNotIn("UV_HTTP_TIMEOUT=120", infer_content)

    def test_image_info_is_only_copied_into_release_layer(self):
        """测试镜像身份文件只写入最终 release 层"""
        dockerfile_paths = sorted(glob.glob(os.path.join(_PROJECT_ROOT, "dockerfiles", "*.dockerfile")))
        release_path = os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-latest.dockerfile")

        with open(release_path, encoding="utf-8") as f:
            release_content = f.read()
        self.assertIn("COPY tmp/image.info /etc/Ascend/image.info", release_content)

        for path in dockerfile_paths:
            if path == release_path:
                continue
            with open(path, encoding="utf-8") as f:
                content = f.read()
            self.assertNotIn("COPY tmp/image.info /etc/Ascend/image.info", content, path)

    def test_release_layer_exports_all_environment_freezes_after_activation(self):
        """测试最终 release 层激活环境后统一导出依赖快照"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-latest.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("ascend-infer-latest.txt", content)
        self.assertNotIn("${MAMBA_INFER}-latest.txt", content)
        self.assertIn("source /opt/mamba/bin/activate ${MAMBA_ENV}", content)
        self.assertIn("source /opt/mamba/bin/activate ${MAMBA_MIND}", content)
        self.assertIn("source /opt/mamba/bin/activate ${MAMBA_INFER}", content)
        self.assertIn("uv pip list --format=freeze > /opt/requirements/${MAMBA_ENV}.txt", content)
        self.assertIn("uv pip list --format=freeze > /opt/requirements/${MAMBA_MIND}.txt", content)
        self.assertIn("uv pip list --format=freeze > /opt/requirements/${MAMBA_INFER}.txt", content)

    def test_intermediate_npu_layers_do_not_export_environment_freezes(self):
        """测试 NPU 中间层不写 /opt/requirements 依赖快照"""
        for filename in (
            "4-ascend-torch.dockerfile",
            "5-ascend-mind.dockerfile",
            "7-ascend-runtime-base.dockerfile",
            "8-ascend-infer.dockerfile",
        ):
            with open(os.path.join(_PROJECT_ROOT, "dockerfiles", filename), encoding="utf-8") as f:
                content = f.read()
            self.assertNotIn("pip freeze", content, filename)
            self.assertNotIn("/opt/requirements", content, filename)

    def test_uv_install_run_blocks_clean_uv_cache(self):
        """测试每个 uv pip install RUN 块都清理 uv 缓存"""
        for path in sorted(glob.glob(os.path.join(_PROJECT_ROOT, "dockerfiles", "*.dockerfile"))):
            with open(path, encoding="utf-8") as f:
                content = f.read()

            for block in re.findall(r"(?ms)^RUN .*?(?=^RUN |^COPY |^ARG |^ENV |^FROM |^LABEL |^SHELL |\\Z)", content):
                if "uv pip install" not in block:
                    continue
                self.assertIn("uv cache clean", block, path)

    def test_npm_install_run_blocks_clean_root_npm_cache(self):
        """测试每个 npm install RUN 块都清理 /root/.npm 缓存"""
        for path in sorted(glob.glob(os.path.join(_PROJECT_ROOT, "dockerfiles", "*.dockerfile"))):
            with open(path, encoding="utf-8") as f:
                content = f.read()

            for block in re.findall(r"(?ms)^RUN .*?(?=^RUN |^COPY |^ARG |^ENV |^FROM |^LABEL |^SHELL |\\Z)", content):
                if not re.search(r"\bnpm\s+(?:i|install)\b", block):
                    continue
                self.assertIn("npm cache clean --force", block, path)
                self.assertIn("rm -rf /root/.npm", block, path)

    def test_pip_config_has_official_pypi_fallback(self):
        """测试 pip 配置保留官方 PyPI 兜底源"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("pip3 config set global.extra-index-url https://pypi.org/simple", content)

    def test_hermes_install_reuses_existing_python_and_core_deps(self):
        """测试 Hermes 安装复用已有 Python 且避免拉取全量可选依赖"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn('sed -i \'s/^PYTHON_VERSION="3.11"/PYTHON_VERSION="3.13"/\'', content)
        self.assertIn("export UV_HTTP_TIMEOUT=600", content)
        self.assertIn(r"sed -i 's/\$UV_CMD sync --extra all --locked/$UV_CMD sync --locked/'", content)
        self.assertIn("$UV_CMD sync --locked", content)
        self.assertIn('install_tier "core only (no extras)" "."', content)
        self.assertNotIn("bash /tmp/hermes_install.sh --no-venv", content.split("sed -i", 1)[0])

    def test_package_installs_use_uv_pip(self):
        """测试执行路径不再使用裸 pip install 安装包"""
        search_roots = ("dockerfiles", "build_system")
        bare_pip_install = re.compile(
            r"(?:\bpip3?\s+install\b|\bpython[0-9.]*\s+-m\s+pip\s+install\b)"
        )

        for root in search_roots:
            root_path = os.path.join(_PROJECT_ROOT, root)
            for dirpath, _, filenames in os.walk(root_path):
                for filename in filenames:
                    if filename.endswith((".pyc", ".pyo")):
                        continue
                    path = os.path.join(dirpath, filename)
                    if "__pycache__" in path.split(os.sep):
                        continue
                    with open(path, encoding="utf-8") as f:
                        content = f.read()
                    normalized = content.replace("uv pip install", "")
                    self.assertIsNone(bare_pip_install.search(normalized), path)

    def test_dynamic_image_metadata_is_only_refreshed_in_latest_layer(self):
        """测试动态镜像元信息只在最终发布层刷新，避免破坏重层缓存"""
        metadata_tail = (
            'COPY tmp/image.info /etc/Ascend/image.info\n'
            'COPY tmp/ascend_install.md /opt/ascend_install.md\n'
            'LABEL name="${DEST_IMAGE}" \\\n'
            '      authors="${AUTHOR}"'
        )
        release_metadata_tail = (
            'COPY tmp/ascend_install.md /opt/ascend_install.md\n'
            'COPY tmp/image.info /etc/Ascend/image.info\n\n'
            'RUN mkdir -p /opt/requirements && \\\n'
            '    source /opt/mamba/bin/activate ${MAMBA_ENV} && \\\n'
            '    uv pip list --format=freeze > /opt/requirements/${MAMBA_ENV}.txt && \\\n'
            '    source /opt/mamba/bin/activate ${MAMBA_MIND} && \\\n'
            '    uv pip list --format=freeze > /opt/requirements/${MAMBA_MIND}.txt && \\\n'
            '    source /opt/mamba/bin/activate ${MAMBA_INFER} && \\\n'
            '    uv pip list --format=freeze > /opt/requirements/${MAMBA_INFER}.txt\n\n'
            'LABEL name="${DEST_IMAGE}" \\\n'
            '      authors="${AUTHOR}"'
        )

        lower_layers = (
            "1-ubuntu.dockerfile",
            "2-python.dockerfile",
            "3-cuda-torch.dockerfile",
            "4-ascend-torch.dockerfile",
            "5-ascend-mind.dockerfile",
            "6-ascend-agent.dockerfile",
            "7-ascend-runtime-base.dockerfile",
            "9-ascend-infer.dockerfile",
        )
        for filename in lower_layers:
            with open(os.path.join(_PROJECT_ROOT, "dockerfiles", filename), encoding="utf-8") as f:
                content = f.read().rstrip()

            self.assertNotIn("COPY tmp/ascend_install.md /opt/ascend_install.md", content, filename)
            self.assertNotIn("COPY tmp/image.info /etc/Ascend/image.info", content, filename)

        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "10-ascend-latest.dockerfile"), encoding="utf-8") as f:
            latest = f.read().rstrip()

        self.assertTrue(latest.endswith(metadata_tail), "10-ascend-latest.dockerfile")

    def test_python_requirement_snapshots_are_exported_only_in_latest_layer(self):
        """测试三个 Python 环境的 requirements 快照只在第 10 层集中导出"""
        for filename in (
            "4-ascend-torch.dockerfile",
            "5-ascend-mind.dockerfile",
            "7-ascend-runtime-base.dockerfile",
            "9-ascend-infer.dockerfile",
        ):
            with open(os.path.join(_PROJECT_ROOT, "dockerfiles", filename), encoding="utf-8") as f:
                content = f.read()
            self.assertNotIn("pip freeze", content, filename)

        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "10-ascend-latest.dockerfile"), encoding="utf-8") as f:
            latest = f.read()

        self.assertIn("for env in ascend-torch ascend-mind ${MAMBA_INFER}; do", latest)
        self.assertIn("/opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}-base.txt", latest)
        self.assertIn("/opt/mamba/envs/${env}/bin/pip freeze > /opt/requirements/${env}.txt", latest)
        self.assertLess(
            latest.index("pip freeze > /opt/requirements/${env}-base.txt"),
            latest.index('uv pip install --python "/opt/mamba/envs/${env}/bin/python"'),
        )
        self.assertLess(
            latest.index('uv pip install --python "/opt/mamba/envs/${env}/bin/python"'),
            latest.rindex("pip freeze > /opt/requirements/${env}.txt"),
        )
        self.assertNotIn("${MAMBA_INFER}-latest.txt", latest)

    def test_latest_requirements_can_target_each_python_environment(self):
        """测试 latest.txt 支持按 Python 环境分段安装"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "10-ascend-latest.dockerfile"), encoding="utf-8") as f:
            latest = f.read()
        with open(requirement_file("latest.txt"), encoding="utf-8") as f:
            latest_requirements = f.read()

        self.assertIn("envs=\"ascend-torch ascend-mind ${MAMBA_INFER}\"", latest)
        self.assertIn("current = \"all\"", latest)
        self.assertIn('if (current == "all") valid = 1', latest)
        self.assertIn('unknown latest.txt environment section', latest)
        self.assertIn('uv pip install --python "/opt/mamba/envs/${env}/bin/python"', latest)
        self.assertIn("[ascend-torch]", latest_requirements)
        self.assertIn("[ascend-mind]", latest_requirements)
        self.assertIn("[ascend-infer]", latest_requirements)
        self.assertIn("[all]", latest_requirements)

    def test_ascend_install_metadata_contains_image_and_artifacts(self):
        """测试镜像内安装说明包含镜像坐标和分层 artifact 软件信息"""
        from build_system.execution.runner import write_ascend_install_md

        write_ascend_install_md(BuildContext(_PROJECT_ROOT), targets=["4"], device="a2")
        metadata_path = os.path.join(_PROJECT_ROOT, "tmp", "ascend_install.md")
        with open(metadata_path, encoding="utf-8") as f:
            content = f.read()

        self.assertIn("## 镜像坐标", content)
        self.assertIn("swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-torch:v4.1", content)
        self.assertIn("## 分层软件缓存信息", content)
        self.assertIn("### 4-ascend-torch", content)
        self.assertIn("| torch | download | pip_wheel | arch_bound | 2.11.0 | torch==2.11.0 |", content)
        self.assertIn("| torch_npu | download | url | arch_bound | 2.11.0rc3 |", content)
        self.assertIn("| onnxruntime_cann | source_wheel | source_wheel | arch_bound | 1.24.4 |", content)
        self.assertIn("| audiotools | source_wheel | source_wheel | project_bound | latest | https://github.com/descriptinc/audiotools.git |", content)

    def test_latest_metadata_covers_full_npu_layer_chain(self):
        """测试第 10 层安装说明覆盖当前 NPU 镜像链的全部层"""
        from build_system.execution.runner import write_ascend_install_md

        context = BuildContext(_PROJECT_ROOT)
        write_ascend_install_md(
            context,
            dest_image="swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.1",
            build_params=context.get_device_build_params("10", "a2"),
            targets=context.expand_target_final_layers(["10"]),
            device="a2",
        )
        metadata_path = os.path.join(_PROJECT_ROOT, "tmp", "ascend_install.md")
        with open(metadata_path, encoding="utf-8") as f:
            content = f.read()

        for layer in (
            "1-ubuntu",
            "2-python",
            "4-ascend-torch",
            "5-ascend-mind",
            "6-ascend-agent",
            "7-ascend-runtime-base",
            "8-ascend-device",
            "9-ascend-infer",
            "10-ascend-latest",
        ):
            self.assertIn(layer, content)

    def test_late_npu_layers_do_not_install_apt_packages(self):
        """测试后续 NPU 层不再安装通用 apt 包"""
        for dockerfile in ("4-ascend-torch.dockerfile", "5-ascend-mind.dockerfile", "9-ascend-infer.dockerfile"):
            with open(os.path.join(_PROJECT_ROOT, "dockerfiles", dockerfile), encoding="utf-8") as f:
                content = f.read()

            self.assertNotIn("apt-get", content, dockerfile)

    def test_runtime_base_materializes_downloads_into_workspace_layer(self):
        """测试第 7 层先暂存下载内容，再显式固化到 WORKSPACE。"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "7-ascend-runtime-base.dockerfile"), encoding="utf-8") as f:
            runtime_dockerfile = f.read()

        self.assertIn("ARG WORKSPACE_STAGE=/opt/ascend-workspace-stage", runtime_dockerfile)
        self.assertIn('mkdir -p "${WORKSPACE_STAGE}/ascend-sact"', runtime_dockerfile)
        self.assertIn('mkdir -p "${WORKSPACE_STAGE}/thirdparty"', runtime_dockerfile)
        self.assertIn('--target="${WORKSPACE_STAGE}/pypi-multi-version/${package}-${version}"', runtime_dockerfile)
        self.assertIn('cp -a "${WORKSPACE_STAGE}/." "${WORKSPACE}/"', runtime_dockerfile)
        self.assertIn('rm -rf "${WORKSPACE_STAGE}"', runtime_dockerfile)
        self.assertIn('uv pip install -e "${WORKSPACE}/ascend-sact/ascend-test"', runtime_dockerfile)
        self.assertIn('uv pip install -e "${WORKSPACE}/ascend-sact/efficient-ai-infrastructure"', runtime_dockerfile)
        self.assertIn('uv pip install -e "${WORKSPACE}/ascend-sact/npu-adapter" --no-deps', runtime_dockerfile)
        self.assertNotIn("uv pip install -e .", runtime_dockerfile)

    def test_python_build_helpers_are_in_npu_requirements(self):
        """测试 Python 构建辅助包统一放在 NPU requirements"""
        with open(requirement_file("npu.txt"), encoding="utf-8") as f:
            common_manifest = f.read()
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("-r npu-dev-tools.txt", common_manifest)
        self.assertIn("setuptools-scm", common_requirements)
        self.assertIn("nanobind", common_requirements)
        self.assertNotIn("uv pip install setuptools-scm nanobind", infer_dockerfile)

    def test_cloned_conda_env_layers_materialize_activation_hook_symlinks(self):
        """测试克隆出的 NPU conda 环境都会复用公共 hook 固化脚本。"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            python_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "scripts", "materialize_conda_env_hooks.sh"), encoding="utf-8") as f:
            hook_script = f.read()

        self.assertIn("COPY config/scripts/materialize_conda_env_hooks.sh /usr/local/bin/materialize_conda_env_hooks.sh", python_dockerfile)
        self.assertIn("chmod +x /usr/local/bin/materialize_conda_env_hooks.sh", python_dockerfile)

        torch_create_block = torch_dockerfile.split("mamba create -n $MAMBA_ENV python=${PYTHON_VERSION} -y", 1)[1].split('SHELL ["mamba"', 1)[0]
        mind_clone_block = mind_dockerfile.split("conda create -n $MAMBA_MIND --clone $MAMBA_ENV", 1)[1].split('SHELL ["mamba"', 1)[0]
        infer_clone_block = infer_dockerfile.split("conda create -p /opt/mamba/envs/${MAMBA_INFER} --clone /opt/mamba/envs/${MAMBA_ENV}", 1)[1].split('SHELL ["mamba"', 1)[0]

        self.assertNotIn("--clone base", torch_dockerfile)
        self.assertIn("python=${PYTHON_VERSION}", torch_dockerfile)
        self.assertIn('materialize_conda_env_hooks.sh "$MAMBA_ENV"', torch_create_block)
        self.assertIn('materialize_conda_env_hooks.sh "$MAMBA_MIND"', mind_clone_block)
        self.assertIn('materialize_conda_env_hooks.sh "/opt/mamba/envs/${MAMBA_INFER}"', infer_clone_block)
        self.assertNotIn("readlink -f", torch_dockerfile + mind_dockerfile + infer_dockerfile)

        self.assertIn('conda_hook_root="${env_path}/etc/conda"', hook_script)
        self.assertIn("-path '*/activate.d/*'", hook_script)
        self.assertIn("-path '*/deactivate.d/*'", hook_script)
        self.assertIn("-type l -print0", hook_script)
        self.assertIn('target="$(readlink -f "$hook" || true)"', hook_script)
        self.assertIn("conda hook symlink target is missing", hook_script)
        self.assertIn('cp "$target" "$tmp_hook"', hook_script)
        self.assertIn('mv "$tmp_hook" "$hook"', hook_script)

    def test_ascend_infer_materializes_external_site_package_symlinks(self):
        """测试 ascend-infer 会固化 site-packages 中指向 env 外部的软链接。"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            python_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()
        script = os.path.join(_PROJECT_ROOT, "config", "scripts", "materialize_conda_site_package_symlinks.sh")
        with open(script, encoding="utf-8") as f:
            materialize_script = f.read()

        self.assertIn(
            "COPY config/scripts/materialize_conda_site_package_symlinks.sh /usr/local/bin/materialize_conda_site_package_symlinks.sh",
            python_dockerfile,
        )
        self.assertIn("/usr/local/bin/materialize_conda_site_package_symlinks.sh", python_dockerfile)
        infer_clone_block = infer_dockerfile.split("conda create -p /opt/mamba/envs/${MAMBA_INFER} --clone /opt/mamba/envs/${MAMBA_ENV}", 1)[1].split('SHELL ["mamba"', 1)[0]
        self.assertIn('materialize_conda_site_package_symlinks.sh "/opt/mamba/envs/${MAMBA_INFER}"', infer_clone_block)

        self.assertIn('find "$env_path"/lib/python*/site-packages', materialize_script)
        self.assertIn('case "$target" in', materialize_script)
        self.assertIn('"$env_path"/*)', materialize_script)
        self.assertIn('cp -a "$target" "$tmp_path"', materialize_script)
        self.assertIn("site-packages symlink target is missing", materialize_script)

    def test_cloned_conda_envs_do_not_run_redundant_python_version_assertions(self):
        """测试 clone 环境后不再额外启动 Python 做版本断言。"""
        for filename in ("4-ascend-torch.dockerfile", "build-source-artifact.dockerfile"):
            with open(os.path.join(_PROJECT_ROOT, "dockerfiles", filename), encoding="utf-8") as f:
                content = f.read()

            self.assertNotIn("sys.version_info", content, filename)
            self.assertNotIn("PYTHON_VERSION}'.split", content, filename)

    def test_materialize_conda_env_hooks_script_replaces_symlink_hooks(self):
        """测试公共脚本会把 hook symlink 替换为 env 内普通文件。"""
        script = os.path.join(_PROJECT_ROOT, "config", "scripts", "materialize_conda_env_hooks.sh")
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = os.path.join(tmpdir, "envs", "ascend-torch")
            hook_dir = os.path.join(env_path, "etc", "conda", "activate.d")
            package_hook = os.path.join(tmpdir, "pkgs", "libxml2-split_activate.sh")
            hook_path = os.path.join(hook_dir, "libxml2-split_activate.sh")

            os.makedirs(hook_dir)
            os.makedirs(os.path.dirname(package_hook))
            with open(package_hook, "w", encoding="utf-8") as f:
                f.write("export XML_CATALOG_FILES=/tmp/catalog\n")
            os.chmod(package_hook, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
            os.symlink(package_hook, hook_path)

            subprocess.run([script, env_path], check=True, text=True, capture_output=True)

            self.assertFalse(os.path.islink(hook_path))
            with open(hook_path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "export XML_CATALOG_FILES=/tmp/catalog\n")

    def test_materialize_site_package_symlinks_script_replaces_external_links(self):
        """测试公共脚本会把 site-packages 外部链接替换为普通文件。"""
        script = os.path.join(_PROJECT_ROOT, "config", "scripts", "materialize_conda_site_package_symlinks.sh")
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = os.path.join(tmpdir, "envs", "ascend-infer")
            site_packages = os.path.join(env_path, "lib", "python3.13", "site-packages")
            package_file = os.path.join(tmpdir, "envs", "ascend-torch", "pkgs", "pycosat", "lib", "python3.13", "site-packages", "test_pycosat.py")
            link_path = os.path.join(site_packages, "test_pycosat.py")

            os.makedirs(site_packages)
            os.makedirs(os.path.dirname(package_file))
            with open(package_file, "w", encoding="utf-8") as f:
                f.write("assert True\n")
            os.symlink(package_file, link_path)

            subprocess.run([script, env_path], check=True, text=True, capture_output=True)

            self.assertFalse(os.path.islink(link_path))
            with open(link_path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "assert True\n")

    def test_onnxruntime_cann_is_cached_for_ascend_torch_layer(self):
        """测试 onnxruntime-cann 源码构建产物归属在 ascend-torch 缓存 wheel"""
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "build-source-artifact.dockerfile"), encoding="utf-8") as f:
            source_build_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "4-ascend-torch", "build", "onnxruntime_cann.sh"), encoding="utf-8") as f:
            onnxruntime_script = f.read()

        self.assertIn("onnxruntime==1.24.4", common_requirements)
        self.assertNotIn("onnxruntime-cann", common_requirements)
        self.assertIn("COPY tmp/onnxruntime_cann/${ONNXRUNTIME_CANN_VERSION}/${TARGETARCH}/onnxruntime_cann-*.whl /tmp/", torch_dockerfile)
        self.assertIn("uv pip install /tmp/onnxruntime_cann-*.whl", torch_dockerfile)
        self.assertNotIn("git clone --depth 1 -b v1.24.4 https://github.com/microsoft/onnxruntime.git", torch_dockerfile)
        self.assertNotIn("git clone --depth 1 https://gitcode.com/leland17/yunchang.git", torch_dockerfile)
        self.assertIn("ARG SOURCE_ARTIFACT", source_build_dockerfile)
        self.assertIn("ARG TORCH_NPU_VERSION=place_holder", source_build_dockerfile)
        self.assertIn('export TORCH_NPU_VERSION="${TORCH_NPU_VERSION:-}"', source_build_dockerfile)
        self.assertIn("ARG SOURCE_ARTIFACT_SCRIPT", source_build_dockerfile)
        self.assertIn("ARG SOURCE_REPO", source_build_dockerfile)
        self.assertNotIn("docker/dockerfile:", source_build_dockerfile)
        self.assertIn("--mount=from=host_tmp,target=/host_tmp,readonly", source_build_dockerfile)
        self.assertIn("SOURCE_ARTIFACT_MANIFEST", source_build_dockerfile)
        self.assertIn('"git", "clone"', source_build_dockerfile)
        self.assertIn("/usr/local/share/source-artifacts", source_build_dockerfile)
        self.assertIn("[source-artifact:{artifact}] failed during", source_build_dockerfile)
        self.assertIn('"GIT_LFS_SKIP_SMUDGE", "1"', source_build_dockerfile)
        self.assertNotIn("INSTALL_CANN", source_build_dockerfile)
        self.assertNotIn("Ascend-cann-toolkit_", source_build_dockerfile)
        self.assertNotIn("Ascend-cann-nnal_", source_build_dockerfile)
        self.assertNotIn('"${SOURCE_ARTIFACT}" = "onnxruntime_cann"', source_build_dockerfile)
        self.assertNotIn('"${SOURCE_ARTIFACT}" = "torchvision_npu"', source_build_dockerfile)
        self.assertNotIn('"${SOURCE_ARTIFACT}" = "torchcodec"', source_build_dockerfile)
        self.assertNotIn('"${SOURCE_ARTIFACT}" = "yunchang"', source_build_dockerfile)
        self.assertNotIn('"${SOURCE_ARTIFACT}" = "mindie_sd"', source_build_dockerfile)
        self.assertNotIn('"${SOURCE_ARTIFACT}" = "sgl_kernel_npu"', source_build_dockerfile)
        self.assertNotIn("onnxruntime clone retry", source_build_dockerfile)
        self.assertIn("--use_cann", onnxruntime_script)
        self.assertIn("--build_wheel", onnxruntime_script)

    def test_source_built_wheels_are_consumed_from_tmp_cache(self):
        """测试源码编译 wheel 统一从 tmp 缓存消费"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("COPY tmp/mindie_sd/${MINDIE_VERSION}/${TARGETARCH}/mindiesd-*.whl", mind_dockerfile)
        self.assertIn("COPY tmp/mindspeed/${MINDSPEED_CORE_VERSION}/mindspeed-*.whl", mind_dockerfile)
        self.assertIn("COPY tmp/mindspeed_mm/${MINDSPEED_VERSION}/mindspeed_mm-*.whl", mind_dockerfile)
        self.assertIn('uv pip install /tmp/mindspeed-*.whl "${mindspeed_mm_wheel}" /tmp/mindiesd-*.whl', mind_dockerfile)
        self.assertIn("--no-deps", mind_dockerfile)
        self.assertIn("uv pip install portalocker==2.8.2 rich==13.7.1 xlsxwriter==3.2.0 openpyxl==3.1.5", mind_dockerfile)
        self.assertNotIn("git clone -b ${MINDIE_VERSION} https://gitcode.com/Ascend/MindIE-SD.git", mind_dockerfile)
        self.assertNotIn("git clone -b ${MINDSPEED_VERSION} https://gitcode.com/Ascend/MindSpeed-MM.git", mind_dockerfile)
        self.assertNotIn("git clone -b 26.0.0_core_r0.12.1 https://gitcode.com/Ascend/MindSpeed.git", mind_dockerfile)
        self.assertIn("COPY tmp/sgl_kernel_npu/${SGL_KERNEL_NPU_VERSION}/${TARGETARCH}/deep_ep*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/sgl_kernel_npu/${SGL_KERNEL_NPU_VERSION}/${TARGETARCH}/sgl_kernel_npu*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/sglang/${SGLANG_VERSION}/sglang-*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/vllm/${VLLM_VERSION}/vllm-*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/vllm_ascend/${VLLM_ASCEND_VERSION}/${TARGETARCH}/${DEVICE}/vllm_ascend-*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/memfabric_zbal/${MEMFABRIC_ZBAL_VERSION}/${TARGETARCH}/memfabric_zbal-*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/mindstudio_service_profiler/${MINDSTUDIO_SERVICE_PROFILER_VERSION}/${TARGETARCH}/*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/mooncake/${MOONCAKE_VERSION}/${TARGETARCH}/mooncake-native-*.tar.gz", infer_dockerfile)
        self.assertIn("COPY tmp/mooncake/${MOONCAKE_VERSION}/${TARGETARCH}/mooncake_transfer_engine-*.whl", infer_dockerfile)
        self.assertIn("COPY tmp/vllm_omni/${VLLM_OMNI_VERSION}/vllm_omni-*.whl", infer_dockerfile)
        self.assertNotIn("git clone https://gitcode.com/leland17/sgl-kernel-npu.git", infer_dockerfile)
        self.assertNotIn("git clone -b ${SGLANG_VERSION} https://gitcode.com/GitHub_Trending/sg/sglang.git", infer_dockerfile)
        self.assertNotIn("git clone -b ${VLLM_VERSION} https://gitcode.com/GitHub_Trending/vl/vllm.git", infer_dockerfile)
        self.assertNotIn("git clone -b ${VLLM_ASCEND_VERSION} https://gitcode.com/gh_mirrors/vl/vllm-ascend.git", infer_dockerfile)
        self.assertNotIn("git clone https://gitcode.com/tt0cool/MindStudio-Service-Profiler_xql.git", infer_dockerfile)

    def test_infer_cached_wheels_install_dependencies_in_conda_env(self):
        """测试推理 wheel 只安装到 conda env，workspace 下保留软链接入口。"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "layers", "npu.json"), encoding="utf-8") as f:
            npu_layers = json.load(f)

        self.assertNotIn("--target=\"${WORKSPACE}", infer_dockerfile)
        self.assertNotIn("COPY --from=builder $WORKSPACE", infer_dockerfile)
        self.assertIn('uv pip install "${vllm_wheel}[audio]" --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn('uv pip install /tmp/memfabric_zbal-*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn('uv pip install /tmp/vllm_ascend-*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn('uv pip install /tmp/mooncake_transfer_engine-*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn('uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn('uv pip install /tmp/vllm_omni-*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn(
            'python -c \'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None\'',
            infer_dockerfile,
        )
        self.assertIn('uv pip install /tmp/mindstudio_service_profiler/*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn('uv pip install /tmp/deep_ep*.whl /tmp/sgl_kernel_npu*.whl --exclude "${exclude_file}" --no-cache-dir', infer_dockerfile)
        self.assertIn("MAMBA_INSTALL_PATH=/opt/mamba", infer_dockerfile)
        self.assertIn("MAMBA_INFER=ascend-infer", infer_dockerfile)
        self.assertIn(
            'site_packages="${MAMBA_INSTALL_PATH}/envs/${MAMBA_INFER}/lib/python${PYTHON_VERSION}/site-packages"',
            infer_dockerfile,
        )
        latest_layer = next(layer for layer in npu_layers if layer["name"] == "ascend-latest")
        self.assertEqual("${MAMBA_INFER:-ascend-infer}", latest_layer["arg"]["MAMBA_INFER"])
        self.assertEqual("${PYTHON_VERSION:-3.13}", latest_layer["arg"]["PYTHON_VERSION"])
        self.assertIn('test "$(readlink "${workspace_path}")" = "${package_path}"', infer_dockerfile)
        self.assertIn("link_site_package vllm \"${WORKSPACE}/vllm\"", infer_dockerfile)
        self.assertIn("link_site_package vllm_ascend \"${WORKSPACE}/vllm-ascend\"", infer_dockerfile)
        self.assertIn("link_site_package sglang \"${WORKSPACE}/sglang\"", infer_dockerfile)
        self.assertIn("link_site_package ms_service_profiler \"${WORKSPACE}/mindstudio_service_profiler\"", infer_dockerfile)
        self.assertIn('mkdir -p "${WORKSPACE}" "${WORKSPACE}/sgl-kernel-npu"', infer_dockerfile)
        self.assertIn("link_site_package deep_ep \"${WORKSPACE}/sgl-kernel-npu/deep_ep\"", infer_dockerfile)
        self.assertIn("link_site_package sgl_kernel_npu \"${WORKSPACE}/sgl-kernel-npu/sgl_kernel_npu\"", infer_dockerfile)
        self.assertNotIn("link_site_package sgl-kernel-npu \"${WORKSPACE}/sgl-kernel-npu\"", infer_dockerfile)
        self.assertIn('exclude_file="${REQUIREMENTS_DIR}/exclude.txt"', infer_dockerfile)
        self.assertIn("export CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse", infer_dockerfile)
        self.assertIn("export CARGO_HTTP_TIMEOUT=120", infer_dockerfile)
        self.assertNotIn('cargo_home_dir="$(mktemp -d /tmp/cargo-home.XXXXXX)"', infer_dockerfile)
        self.assertNotIn('> "$cargo_home_dir/config.toml"', infer_dockerfile)
        self.assertNotIn('export CARGO_HOME="$cargo_home_dir"', infer_dockerfile)
        self.assertNotIn('rm -rf "$cargo_home_dir"', infer_dockerfile)
        self.assertNotIn('rm -rf "${CARGO_HOME}"', infer_dockerfile)
        self.assertNotIn("mapfile -t exclude_packages", infer_dockerfile)
        self.assertNotIn("exclude_args", infer_dockerfile)
        self.assertEqual(1, infer_dockerfile.count("Source-built inference wheels are prepared"))
        self.assertIn("python -m pip check", infer_dockerfile)
        self.assertIn("which is not installed", infer_dockerfile)

    def test_infer_dockerfile_has_no_trailing_whitespace(self):
        """测试推理层 Dockerfile 不含会破坏续行的行尾空白。"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            lines = f.read().splitlines()

        trailing = [index for index, line in enumerate(lines, 1) if line.rstrip() != line]
        self.assertEqual([], trailing)

    def test_npu_requirements_are_grouped_by_build_use(self):
        """测试 npu 只作为 NPU 共享依赖入口，实际包按用途拆分"""
        with open(requirement_file("npu.txt"), encoding="utf-8") as f:
            common_manifest = [
                line.strip()
                for line in f
                if line.strip() and not line.strip().startswith("#")
            ]

        self.assertEqual(
            [
                "-r npu-core.txt",
                "-r npu-media.txt",
                "-r npu-modeling.txt",
                "-r npu-data-tools.txt",
                "-r npu-dev-tools.txt",
            ],
            common_manifest,
        )
        for grouped_file in (
            "npu-core.txt",
            "npu-media.txt",
            "npu-modeling.txt",
            "npu-data-tools.txt",
            "npu-dev-tools.txt",
        ):
            self.assertTrue(os.path.exists(requirement_file(grouped_file)))

    def test_requirements_are_grouped_under_config_by_layer(self):
        """测试 Python requirements 配置按镜像层归档在 config 下。"""
        self.assertFalse(os.path.exists(os.path.join(_PROJECT_ROOT, "requirements")))
        expected_files = {
            "common": {"exclude.txt"},
            "3-cuda-torch": {"cuda.txt"},
            "4-ascend-torch": {
                "npu.txt",
                "npu-core.txt",
                "npu-media.txt",
                "npu-modeling.txt",
                "npu-data-tools.txt",
                "npu-dev-tools.txt",
            },
            "7-ascend-runtime-base": {"multi-version.txt"},
            "9-ascend-infer": {"ascend-infer.txt"},
            "10-ascend-latest": {"latest.txt"},
        }
        for layer, filenames in expected_files.items():
            layer_dir = os.path.join(_REQUIREMENTS_ROOT, layer)
            self.assertEqual(filenames, set(os.listdir(layer_dir)), layer)

    def test_npu_runtime_requirements_are_removed(self):
        """测试上层 clone 环境不再安装 npu-runtime 覆盖依赖"""
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertFalse(requirement_file_exists("npu-runtime.txt"))
        self.assertFalse(requirement_file_exists("ascend-mind.txt"))
        self.assertNotIn("npu-runtime.txt", mind_dockerfile)
        self.assertNotIn("npu-runtime.txt", infer_dockerfile)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_MIND}.txt", mind_dockerfile)
        self.assertIn("easydict==1.13", common_requirements)
        self.assertIn("librosa==0.11.0", common_requirements)
        self.assertIn("remote_pdb==2.1.0", common_requirements)

    def test_cuda_layer_uses_requirements_for_plain_python_packages(self):
        """测试 CUDA 层普通 Python 依赖不再散落在 Dockerfile 中"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "3-cuda-torch.dockerfile"), encoding="utf-8") as f:
            cuda_dockerfile = f.read()
        with open(requirement_file("cuda.txt"), encoding="utf-8") as f:
            cuda_requirements = f.read()
        npu_requirements = read_requirement_closure("npu.txt")

        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/cuda.txt", cuda_dockerfile)
        self.assertIn("COPY tmp/audiotools/${AUDIOTOOLS_VERSION}/descript_audiotools-*.whl /tmp/", cuda_dockerfile)
        self.assertIn("uv pip install /tmp/descript_audiotools-*.whl --no-cache-dir", cuda_dockerfile)
        self.assertNotIn("git+https://github.com/descriptinc/audiotools", cuda_requirements)
        self.assertNotIn("git+https://github.com/descriptinc/audiotools", npu_requirements)
        self.assertNotIn("audiotool\n", cuda_requirements)
        self.assertNotIn("descript-audiotools==0.7.2", cuda_requirements)
        self.assertNotIn("descript-audiotools==0.7.2", npu_requirements)
        self.assertNotIn("uv pip install diffusers peft librosa audiotool yunchang", cuda_dockerfile)

    def test_audiotools_is_built_from_source_artifact_cache(self):
        """测试 audiotools 通过源码 wheel 缓存构建，镜像阶段只安装本地 wheel"""
        artifact = SOURCE_WHEEL_ARTIFACTS["audiotools"]
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "config", "artifacts", "4-ascend-torch", "build", "audiotools.sh"), encoding="utf-8") as f:
            build_script = f.read()

        self.assertEqual(artifact["cache_reuse"], "project_bound")
        self.assertEqual(artifact["repo"]["url"], "https://github.com/descriptinc/audiotools.git")
        self.assertEqual(artifact["required_globs"], ["descript_audiotools-*.whl"])
        self.assertIn("python -m pip wheel --no-deps -w \"${OUT_DIR}\" .", build_script)
        self.assertIn("COPY tmp/audiotools/${AUDIOTOOLS_VERSION}/descript_audiotools-*.whl /tmp/", torch_dockerfile)
        self.assertIn("/tmp/descript_audiotools-*.whl", torch_dockerfile)

    def test_agent_temp_exports_are_in_incremental_layer(self):
        """测试 agent 临时导出内容独立到增量层"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent_base_dockerfile = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "7-ascend-runtime-base.dockerfile"), encoding="utf-8") as f:
            agent_incremental_dockerfile = f.read()
        with open(requirement_file("multi-version.txt"), encoding="utf-8") as f:
            multi_version_requirements = f.read()

        self.assertNotIn("transformers==4.57.6", agent_base_dockerfile)
        self.assertNotIn("numpy==1.26.4", agent_base_dockerfile)
        self.assertNotIn("uv pip install transformers==4.57.6", agent_incremental_dockerfile)
        self.assertNotIn("uv pip install numpy==1.26.4", agent_incremental_dockerfile)
        self.assertIn("transformers==4.57.6", multi_version_requirements)
        self.assertIn("numpy==1.26.4", multi_version_requirements)
        self.assertIn('done < "${REQUIREMENTS_DIR}/multi-version.txt"', agent_incremental_dockerfile)
        self.assertIn('uv pip install "$requirement"', agent_incremental_dockerfile)
        self.assertIn('--target="${WORKSPACE_STAGE}/pypi-multi-version/${package}-${version}"', agent_incremental_dockerfile)
        self.assertIn("multi-version requirement must be pinned with ==", agent_incremental_dockerfile)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/multi-version.txt", agent_incremental_dockerfile)

    def test_openclaw_dependency_is_removed(self):
        """测试工程不再包含 openclaw 依赖内容"""
        search_roots = ["config", "dockerfiles"]
        for root in search_roots:
            path = os.path.join(_PROJECT_ROOT, root)
            if os.path.isdir(path):
                for dirpath, _, filenames in os.walk(path):
                    for filename in filenames:
                        with open(os.path.join(dirpath, filename), encoding="utf-8") as f:
                            self.assertNotIn("openclaw", f.read().lower(), os.path.join(dirpath, filename))
            else:
                with open(path, encoding="utf-8") as f:
                    self.assertNotIn("openclaw", f.read().lower(), path)

    def test_final_release_image_name_stays_unchanged(self):
        """测试最终发布层保持 release 镜像命名"""
        context = BuildContext(_PROJECT_ROOT)
        infer_plan = create_image_build_plan(context, "9", arch="amd64", device="a2")
        release_plan = create_image_build_plan(context, "10", arch="amd64", device="a2")

        self.assertNotIn("/ascend-a2-ubuntu:", infer_plan.dest_image)
        self.assertIn("/ascend-a2-ubuntu:", release_plan.dest_image)
        self.assertNotIn("latest-patch", release_plan.dest_image)
        self.assertTrue(release_plan.dockerfile.endswith("dockerfiles/10-ascend-latest.dockerfile"))
        self.assertNotIn("swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest", release_plan.docker_cmd)

    def test_latest_layer_is_thin_patch_layer(self):
        """测试第 10 层只做轻量 latest 增量修补"""
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "10-ascend-latest.dockerfile"), encoding="utf-8") as f:
            latest_dockerfile = f.read()

        self.assertIn("COPY config/requirements/10-ascend-latest/latest.txt ${REQUIREMENTS_DIR}/latest.txt", latest_dockerfile)
        self.assertIn("uv pip install --python", latest_dockerfile)
        self.assertNotIn("git clone", latest_dockerfile)
        self.assertNotIn("COPY tmp/cann", latest_dockerfile)
        self.assertNotIn("COPY tmp/triton_ascend", latest_dockerfile)
        self.assertNotIn("conda create", latest_dockerfile)

if __name__ == "__main__":
    unittest.main()
