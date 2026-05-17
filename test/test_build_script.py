#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试构建脚本
"""
import os
import re
import sys
import unittest
from unittest.mock import patch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

def read_requirement_closure(filename, seen=None):
    """Read a requirements file and recursively expand local -r includes."""
    seen = seen or set()
    path = os.path.join(PROJECT_ROOT, "requirements", filename)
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

from build import prepare_build_targets
from build import parse_args
from build import main
from build import dry_run_plan
from build import prepare_source_artifacts
from build import source_artifact_base_image
from build import source_artifact_environment
from build import source_artifact_prepare_tasks
from build_runner import prepare_environment
from build_runner import should_skip_existing_image
from build_context import BuildContext
from image_planner import create_image_build_plan
from image_planner import registry_cache_ref
from tools import (
    cann_common_package_names,
    cann_device_package_names,
    container_to_cpu_arch,
    container_arch_path,
    cpu_to_container_arch,
    download_cann_common,
    download_cann_device_ops,
    download_mindstudio_jupyterlab,
    download_cpu_arch_file,
    download_rustup,
    rust_toolchain_url_from_manifest,
    build_onnxruntime_cann,
    build_source_wheel_artifact,
    download_torch_npu,
    download_triton_ascend,
    existing_container_arch_path,
    node_arch_for_cpu,
    prepare_build_dependencies,
    resolve_env_var,
    supported_cpu_arches,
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
        self.assertEqual(build_targets, BuildContext(PROJECT_ROOT).npu_targets())
        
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
        self.assertEqual(build_targets, BuildContext(PROJECT_ROOT).npu_targets() + ["3"])

    def test_config_args_are_included_in_build_command(self):
        """测试 config.json 中声明的 arg 都会传入 docker buildx 命令"""
        context = BuildContext(PROJECT_ROOT)

        with patch("image_planner.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            for config in context.config_data:
                index = config.get("index")

                expected_args = config.get("arg", {})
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

    def test_a5_device_is_supported(self):
        """测试构建入口支持 a5 设备"""
        with patch.object(sys, "argv", ["build.py", "--device", "a5", "npu"]):
            args = parse_args()

        self.assertEqual(args.device, "a5")

    def test_default_workers_is_conservative(self):
        """测试默认并发数适配 8C/16G 构建宿主"""
        with patch.object(sys, "argv", ["build.py", "npu"]):
            args = parse_args()

        self.assertEqual(args.workers, 1)

    def test_parallel_build_failure_exits_nonzero(self):
        """测试并行构建失败时 CLI 返回非零退出码"""
        with patch.object(sys, "argv", ["build.py", "--device", "a2", "npu"]):
            with patch("build.build_parallel_with_dependencies", return_value={"1": True, "2": False}):
                with self.assertRaises(SystemExit) as exc:
                    main()

        self.assertEqual(exc.exception.code, 1)

    def test_dry_run_outputs_build_plan_without_executing(self):
        """测试 dry-run 只输出计划，不进入构建执行路径"""
        with patch.object(sys, "argv", ["build.py", "--dry-run", "--device", "a2", "--arch", "amd64", "8"]):
            with patch("build.build_single_image") as build_single_image:
                main()

        build_single_image.assert_not_called()

        plan = dry_run_plan(["8"], "amd64", ["a2"])
        self.assertEqual(plan["targets"], ["8"])
        self.assertEqual(plan["device_variant_targets"], ["8"])
        self.assertEqual(plan["plans"][0]["prepare"], ["cann_device_ops"])
        self.assertEqual(plan["plans"][0]["log_filename"], "8-a2.log")

    def test_force_flag_is_passed_to_parallel_build(self):
        """测试 --force 会传入并行构建执行层"""
        with patch.object(sys, "argv", ["build.py", "--force", "--device", "a2", "1"]):
            with patch("build.build_parallel_with_dependencies", return_value={"1": True}) as parallel_build:
                main()

        self.assertTrue(parallel_build.call_args.args[-1])

    def test_source_artifact_tasks_are_deduplicated_across_devices(self):
        """测试源码 wheel 预构建按架构和产物去重，不按 a2/a3/a5 重复"""
        context = BuildContext(PROJECT_ROOT)
        tasks = source_artifact_prepare_tasks(context, ["4", "5", "9"], None, ["a2", "a3", "a5"])

        keys = [(task["cpu_arch"], task["steps"][0]) for task in tasks]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn(("x86_64", "torchvision_npu"), keys)
        self.assertIn(("aarch64", "torchvision_npu"), keys)
        self.assertIn(("x86_64", "sgl_kernel_npu"), keys)
        self.assertIn(("aarch64", "sgl_kernel_npu"), keys)
        self.assertTrue(all(task["device"] == "common" for task in tasks))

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
            with patch("build.prepare_source_artifacts", side_effect=fake_prepare):
                with patch("build.build_parallel_with_dependencies", side_effect=fake_parallel) as parallel_build:
                    main()
                    self.assertEqual(call_order, ["parallel_build"])
                    before_level = parallel_build.call_args.args[-1]
                    before_level(["4"], "amd64", ["a2"])

        self.assertEqual(call_order, ["parallel_build", "prepare_source"])

    def test_prepare_source_artifacts_runs_each_source_step_once_per_arch(self):
        """测试统一预构建实际执行去重后的源码产物步骤"""
        calls = []

        def fake_prepare(index, arch, steps, cann_version=None, device="a2", include_source_artifacts=False):
            calls.append((index, arch, tuple(steps), cann_version, device, include_source_artifacts))

        with patch("build.prepare_build_dependencies", side_effect=fake_prepare):
            prepare_source_artifacts(BuildContext(PROJECT_ROOT), ["4"], None, ["a2", "a3", "a5"])

        step_calls = {(arch, steps[0]) for _, arch, steps, _, _, _ in calls}
        source_calls = [call for call in calls if call[-1]]
        self.assertEqual(len(source_calls), 8)
        self.assertIn(("x86_64", "onnxruntime_cann"), step_calls)
        self.assertIn(("aarch64", "onnxruntime_cann"), step_calls)
        self.assertIn(("x86_64", "torchcodec"), step_calls)
        self.assertIn(("aarch64", "torchcodec"), step_calls)
        self.assertIn(("x86_64", "yunchang"), step_calls)
        self.assertIn(("aarch64", "yunchang"), step_calls)
        self.assertTrue(all(call[-1] for call in source_calls))
        self.assertEqual(calls[0][2], ("cann_common", "torch_npu"))

    def test_torchcodec_source_artifact_does_not_prepare_cann_or_torch_npu(self):
        """测试不依赖 CANN 的源码 wheel 不触发额外离线依赖准备"""
        calls = []

        def fake_prepare(index, arch, steps, cann_version=None, device="a2", include_source_artifacts=False):
            calls.append((index, arch, tuple(steps), cann_version, device, include_source_artifacts))

        context = BuildContext(PROJECT_ROOT)
        with patch.object(context, "prepare_steps", return_value=["torchcodec"]):
            with patch("build.prepare_build_dependencies", side_effect=fake_prepare):
                prepare_source_artifacts(context, ["4"], "amd64", ["a2"])

        self.assertEqual(calls, [(4, "x86_64", ("torchcodec",), "9.0.0", "a2", True)])

    def test_source_artifact_base_images_use_reusable_common_layers(self):
        """测试源码 wheel 构建复用已构建的公共基础层，避免按设备重复"""
        context = BuildContext(PROJECT_ROOT)

        self.assertEqual(
            source_artifact_base_image(context, "4"),
            create_image_build_plan(context, "2", arch=None, device="a2").dest_image,
        )
        self.assertEqual(
            source_artifact_base_image(context, "5"),
            create_image_build_plan(context, "4", arch=None, device="a2").dest_image,
        )
        self.assertEqual(
            source_artifact_base_image(context, "9"),
            create_image_build_plan(context, "7", arch=None, device="a2").dest_image,
        )

    def test_source_artifact_skips_cann_install_when_base_already_has_cann(self):
        """测试基于已含 CANN 的公共层构建源码 wheel 时不重复安装 CANN"""
        context = BuildContext(PROJECT_ROOT)

        self.assertEqual(source_artifact_environment(context, "4")["INSTALL_CANN"], "1")
        self.assertEqual(source_artifact_environment(context, "5")["INSTALL_CANN"], "0")
        self.assertEqual(source_artifact_environment(context, "9")["INSTALL_CANN"], "0")

    def test_build_command_uses_registry_cache_by_default(self):
        """测试默认 buildx 命令使用 registry cache"""
        context = BuildContext(PROJECT_ROOT)
        with patch("image_planner.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            plan = create_image_build_plan(context, "4", arch=None, device="a2")

        command = " ".join(plan.docker_cmd)
        self.assertIn("--cache-from type=registry,ref=", command)
        self.assertIn("--cache-to type=registry,ref=", command)
        self.assertIn(f"build-cache:{context.global_tag}-index4-common-multi", command)

    def test_build_command_disables_registry_cache_with_env(self):
        """测试可通过环境变量关闭 registry cache"""
        context = BuildContext(PROJECT_ROOT)
        with patch.dict(os.environ, {"ENABLE_REGISTRY_BUILD_CACHE": "0"}):
            with patch("image_planner.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
                plan = create_image_build_plan(context, "4", arch=None, device="a2")

        self.assertNotIn("--cache-from", plan.docker_cmd)
        self.assertNotIn("--cache-to", plan.docker_cmd)

    def test_disable_docker_cache_omits_registry_cache_and_adds_no_cache(self):
        """测试禁用 Docker cache 时不会写 registry cache"""
        context = BuildContext(PROJECT_ROOT)
        with patch.dict(os.environ, {"DISABLE_DOCKER_BUILD_CACHE": "1"}):
            with patch("image_planner.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
                plan = create_image_build_plan(context, "4", arch=None, device="a2")

        self.assertIn("--no-cache", plan.docker_cmd)
        self.assertNotIn("--cache-from", plan.docker_cmd)
        self.assertNotIn("--cache-to", plan.docker_cmd)

    def test_registry_cache_ref_includes_device_for_device_layers(self):
        """测试设备层 cache ref 包含 device，避免互相污染"""
        context = BuildContext(PROJECT_ROOT)

        self.assertTrue(
            registry_cache_ref(context, "8", "amd64", "a3").endswith(
                f":{context.global_tag}-index8-a3-amd64"
            )
        )
        self.assertTrue(
            registry_cache_ref(context, "4", "amd64", "a3").endswith(
                f":{context.global_tag}-index4-common-amd64"
            )
        )

    def test_existing_multi_arch_image_is_skipped(self):
        """测试目标镜像已包含双架构时跳过构建"""
        context = BuildContext(PROJECT_ROOT)
        plan = create_image_build_plan(context, "10", arch=None, device="a2")
        output = "Name: image\nPlatform: linux/amd64\nPlatform: linux/arm64\n"

        with patch("build_runner.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = output

            self.assertTrue(should_skip_existing_image(plan, arch=None, force=False))

    def test_missing_platform_image_is_not_skipped(self):
        """测试目标镜像缺平台时不跳过"""
        context = BuildContext(PROJECT_ROOT)
        plan = create_image_build_plan(context, "10", arch=None, device="a2")

        with patch("build_runner.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "Platform: linux/amd64\n"

            self.assertFalse(should_skip_existing_image(plan, arch=None, force=False))

    def test_force_disables_existing_image_skip(self):
        """测试 force 会绕过已存在镜像跳过逻辑"""
        context = BuildContext(PROJECT_ROOT)
        plan = create_image_build_plan(context, "10", arch=None, device="a2")

        with patch("build_runner.subprocess.run") as run:
            self.assertFalse(should_skip_existing_image(plan, arch=None, force=True))

        run.assert_not_called()

    def test_existing_container_arch_path_prefers_downloaded_name(self):
        """测试下载后的容器架构命名路径优先被使用"""
        cpu_path = os.path.join(PROJECT_ROOT, "tmp", "uv", "uv-x86_64-unknown-linux-gnu.tar.gz")
        container_path = os.path.join(PROJECT_ROOT, "tmp", "uv", "uv-amd64-unknown-linux-gnu.tar.gz")
        with patch("tools.os.path.exists", side_effect=lambda path: path == container_path):
            self.assertEqual(existing_container_arch_path(cpu_path), container_path)

    def test_arch_mapping_is_centralized(self):
        """测试 CPU、容器、Node 架构映射由统一入口提供"""
        self.assertEqual(supported_cpu_arches(), ["x86_64", "aarch64"])
        self.assertEqual(cpu_to_container_arch("x86_64"), "amd64")
        self.assertEqual(cpu_to_container_arch("aarch64"), "arm64")
        self.assertEqual(container_to_cpu_arch("amd64"), "x86_64")
        self.assertEqual(container_to_cpu_arch("arm64"), "aarch64")
        self.assertEqual(node_arch_for_cpu("x86_64"), "x64")
        self.assertEqual(node_arch_for_cpu("aarch64"), "arm64")
        self.assertEqual(container_arch_path("uv-x86_64-aarch64.tar.gz"), "uv-amd64-arm64.tar.gz")

        with open(os.path.join(PROJECT_ROOT, "scripts", "tools.py"), encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn('if cpu_arch == "x86_64"', content)
        self.assertNotIn('arch = ""', content)
        self.assertNotIn('.replace("x86_64", "amd64")', content)

    def test_default_cann_version_is_resolved_from_config(self):
        """测试默认 CANN 版本来自配置"""
        context = BuildContext(PROJECT_ROOT)
        cann_version = resolve_env_var(context.software_version("cann"))

        self.assertEqual(cann_version, "9.0.0")

    def test_prepare_steps_are_declared_in_config(self):
        """测试本地依赖准备项由 config.json 声明"""
        context = BuildContext(PROJECT_ROOT)

        self.assertEqual(context.prepare_steps("1"), ["uv", "rustup", "nodejs"])
        self.assertEqual(context.prepare_steps("2"), ["miniforge"])
        self.assertEqual(
            context.prepare_steps("4"),
            [
                "cann_common",
                "mindstudio_jupyter",
                "torch_npu",
                "onnxruntime_cann",
                "torchvision_npu",
                "torchcodec",
                "yunchang",
            ],
        )
        self.assertEqual(context.prepare_steps("5"), ["mindie_sd"])
        self.assertEqual(context.prepare_steps("6"), ["sii"])
        self.assertEqual(context.prepare_steps("8"), ["cann_device_ops"])
        self.assertEqual(context.prepare_steps("9"), ["triton_ascend", "sgl_kernel_npu"])

    def test_prepare_build_dependencies_uses_explicit_steps(self):
        """测试本地依赖准备只执行显式传入的步骤"""
        with patch("tools.run_prepare_step") as run_prepare_step:
            prepare_build_dependencies("8", "amd64", ["cann_device_ops"], "9.0.0", "a3")

        run_prepare_step.assert_called_once_with("cann_device_ops", "x86_64", "9.0.0", "a3")

        with patch("tools.run_prepare_step") as run_prepare_step:
            prepare_build_dependencies("7", "amd64", [], "9.0.0", "a3")

        run_prepare_step.assert_not_called()

    def test_layer_prepare_skips_source_artifact_steps_by_default(self):
        """测试普通层构建不会重复执行源码 wheel prepare"""
        with patch("tools.run_prepare_step") as run_prepare_step:
            prepare_build_dependencies(
                "4",
                "amd64",
                ["cann_common", "onnxruntime_cann", "torchvision_npu"],
                "9.0.0",
                "a2",
            )

        run_prepare_step.assert_called_once_with("cann_common", "x86_64", "9.0.0", "a2")

    def test_prepare_environment_exports_source_artifact_context(self):
        """测试 prepare 阶段能拿到构建 wheel 所需的目标环境上下文"""
        context = BuildContext(PROJECT_ROOT)

        with prepare_environment(context, "4", "a2"):
            self.assertEqual(os.environ["SOURCE_ARTIFACT_BASE_IMAGE"], create_image_build_plan(context, "2", arch=None, device="a2").dest_image)
            self.assertEqual(os.environ["CANN_VERSION"], "9.0.0")
            self.assertEqual(os.environ["PYTHON_VERSION"], "3.13")
            self.assertEqual(os.environ["MAMBA_ENV"], "ascend-torch")

    def test_download_cann_common_skips_existing_offline_runfiles(self):
        """测试 CANN 共享离线包已存在时不会重复下载"""
        with patch("tools.download_cpu_arch_file") as download:
            download_cann_common("x86_64", "8.5.1")

        download.assert_not_called()

    def test_cann_package_names_split_common_and_device_ops(self):
        """测试 CANN 共享包和设备 ops 包分开声明"""
        self.assertEqual(
            cann_common_package_names("8.5.1"),
            [
                "Ascend-cann-toolkit_8.5.1_linux-{arch}.run",
                "Ascend-cann-nnal_8.5.1_linux-{arch}.run",
            ],
        )
        self.assertEqual(cann_device_package_names("8.5.1", "a2"), ["Ascend-cann-910b-ops_8.5.1_linux-{arch}.run"])
        self.assertEqual(cann_device_package_names("8.5.1", "a3"), ["Ascend-cann-A3-ops_8.5.1_linux-{arch}.run"])
        self.assertEqual(cann_device_package_names("8.5.1", "a5"), ["Ascend-cann-950-ops_8.5.1_linux-{arch}.run"])

    def test_download_cann_device_ops_prepares_normalized_ops_run(self):
        """测试设备 ops 下载后归一化为 Dockerfile 固定读取的 ops.run"""
        copied = []

        def fake_copy(src, dst):
            copied.append((src, dst))

        with patch("tools.download_cpu_arch_file"):
            with patch("tools.os.makedirs"):
                with patch("tools.shutil.copy2", side_effect=fake_copy):
                    download_cann_device_ops("x86_64", "8.5.1", "a3")

        self.assertTrue(any(dst.endswith("tmp/cann_device/amd64/a3/ops.run") for _, dst in copied))

    def test_ascend_torch_installs_cann_from_local_runfiles(self):
        """测试 CANN 安装不再通过 apt 下载或安装"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/cann${CANN_VERSION}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/cann/", content)
        self.assertIn('install_run "Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"', content)
        self.assertIn('install_run "Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"', content)
        self.assertNotIn("ops_pkg=", content)
        self.assertNotIn('if [ "${DEVICE}"', content)
        self.assertNotIn("apt-get download", content)
        self.assertNotIn("apt-get install -y --no-install-recommends ascend-cann", content)

    def test_device_ops_are_delayed_to_device_layer(self):
        """测试设备 ops 安装延后到最小设备差异层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "8-ascend-device.dockerfile"), encoding="utf-8") as f:
            device_layer = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_layer = f.read()

        self.assertIn("COPY tmp/cann_device/${TARGETARCH}/${DEVICE}/ops.run /tmp/cann/ops.run", device_layer)
        self.assertIn("bash /tmp/cann/ops.run --install", device_layer)
        self.assertNotIn("Ascend-cann-*ops", device_layer)
        self.assertNotIn("910b-ops", torch_layer)
        self.assertNotIn("A3-ops", torch_layer)
        self.assertNotIn("950-ops", torch_layer)

    def test_ascend_torch_receives_torch_version_arg(self):
        """测试 index 4 的 Docker 构建接收 TORCH_VERSION"""
        context = BuildContext(PROJECT_ROOT)

        with patch("image_planner.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            plan = create_image_build_plan(context, "4", arch="amd64", device="a2")

        build_arg_values = [
            plan.docker_cmd[i + 1]
            for i, item in enumerate(plan.docker_cmd[:-1])
            if item == "--build-arg"
        ]
        self.assertIn("TORCH_VERSION=2.10.0", build_arg_values)

    def test_ascend_torch_uses_prepared_arch_wheels_without_shell_branch(self):
        """测试架构 wheel 选择前移到下载准备阶段"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/torch_npu/${TARGETARCH}/torch_npu.whl /tmp/torch_npu.whl", content)
        self.assertIn(
            "COPY tmp/mindstudio_jupyter/${TARGETARCH}/mindstudio_jupyter.whl /tmp/mindstudio_jupyter.whl",
            content,
        )
        self.assertIn(
            "COPY tmp/onnxruntime_cann/${TARGETARCH}/onnxruntime_cann.whl /tmp/onnxruntime_cann.whl",
            content,
        )
        self.assertIn(
            "COPY tmp/torchvision_npu/${TARGETARCH}/torchvision_npu.whl /tmp/torchvision_npu.whl",
            content,
        )
        self.assertIn("COPY tmp/torchcodec/${TARGETARCH}/torchcodec.whl /tmp/torchcodec.whl", content)
        self.assertIn("COPY tmp/yunchang/${TARGETARCH}/yunchang.whl /tmp/yunchang.whl", content)
        self.assertNotIn("COPY requirements/${TARGETARCH}.txt ${REQUIREMENTS_DIR}/arch.txt", content)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/arch.txt", content)
        self.assertNotIn('if [ "$TARGETARCH" = "amd64" ]', content)
        self.assertNotIn('if [ "$TARGETARCH" = "arm64" ]', content)
        self.assertNotIn("ls /tmp/torch_npu-", content)

    def test_torchvision_npu_is_installed_in_ascend_torch_layer(self):
        """测试 torchvision-npu 前移到 ascend-torch 层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            ascend_torch_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent_base_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "7-ascend-runtime-base.dockerfile"), encoding="utf-8") as f:
            agent_incremental_dockerfile = f.read()

        self.assertIn("COPY tmp/torchvision_npu/${TARGETARCH}/torchvision_npu.whl", ascend_torch_dockerfile)
        self.assertIn("/tmp/torchvision_npu.whl", ascend_torch_dockerfile)
        self.assertNotIn("git clone https://gitcode.com/Ascend/vision.git", ascend_torch_dockerfile)
        self.assertNotIn("uv pip install dist/torchvision_npu*.whl", ascend_torch_dockerfile)
        self.assertNotIn("torchvision_npu", agent_base_dockerfile)
        self.assertNotIn("Ascend/vision", agent_base_dockerfile)
        self.assertNotIn("torchvision_npu", agent_incremental_dockerfile)

    def test_arch_requirements_stay_aligned_with_documented_exceptions(self):
        """测试架构 requirements 只保留明确的 wheel 可用性差异"""
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            dockerfile = f.read()

        self.assertFalse(os.path.exists(os.path.join(PROJECT_ROOT, "requirements", "amd64.txt")))
        self.assertFalse(os.path.exists(os.path.join(PROJECT_ROOT, "requirements", "arm64.txt")))
        self.assertIn("COPY tmp/torchcodec/${TARGETARCH}/torchcodec.whl", dockerfile)
        self.assertIn("decord2==3.3.0", common_requirements)
        self.assertNotIn("decord==0.6.0", common_requirements)
        self.assertNotIn("intel_extension_for_pytorch", common_requirements)
        self.assertNotIn("COPY requirements/${TARGETARCH}.txt ${REQUIREMENTS_DIR}/arch.txt", dockerfile)

    def test_download_prepares_targetarch_wheel_names(self):
        """测试下载准备阶段生成 Dockerfile 固定读取的架构 wheel 名称"""
        copied = []

        def fake_copy(src, dst):
            copied.append((src, dst))

        with patch("tools.valid_wheel", return_value=True):
            with patch("tools.os.makedirs"):
                with patch("tools.shutil.copy2", side_effect=fake_copy):
                    download_torch_npu("x86_64")

        with patch("tools.download_cpu_arch_file"):
            with patch("tools.os.makedirs"):
                with patch("tools.shutil.copy2", side_effect=fake_copy):
                    download_mindstudio_jupyterlab("aarch64")

        self.assertTrue(any(dst.endswith("tmp/torch_npu/amd64/torch_npu.whl") for _, dst in copied))
        self.assertTrue(
            any(dst.endswith("tmp/mindstudio_jupyter/arm64/mindstudio_jupyter.whl") for _, dst in copied)
        )

    def test_triton_ascend_uses_local_cp313_wheel(self):
        """测试 triton-ascend 使用离线 cp313 wheel，而不是 PyPI 旧版本"""
        copied = []

        def fake_copy(src, dst):
            copied.append((src, dst))

        with patch("tools.valid_wheel", return_value=True):
            with patch("tools.os.makedirs"):
                with patch("tools.shutil.copy2", side_effect=fake_copy):
                    download_triton_ascend("x86_64")

        with open(os.path.join(PROJECT_ROOT, "requirements", "ascend-infer.txt"), encoding="utf-8") as f:
            infer_requirements = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertTrue(any(dst.endswith("tmp/triton_ascend/amd64/triton_ascend.whl") for _, dst in copied))
        self.assertNotIn("triton-ascend==3.2.0", infer_requirements)
        self.assertIn("COPY tmp/triton_ascend/${TARGETARCH}/triton_ascend.whl", infer_dockerfile)
        self.assertIn("uv pip install /tmp/triton_ascend.whl", infer_dockerfile)

    def test_onnxruntime_cann_prepare_reuses_cached_wheel(self):
        """测试 onnxruntime-cann 源码构建产物缓存到宿主机 tmp 后复用"""
        with patch("tools.valid_wheel", return_value=True), \
                patch("tools.run_command") as run_command, \
                patch("tools.os.makedirs"):
            build_onnxruntime_cann("x86_64")

        run_command.assert_not_called()

    def test_onnxruntime_cann_prepare_exports_docker_build_artifact(self):
        """测试 onnxruntime-cann 通过 Docker 构建并导出本地缓存产物"""
        commands = []

        def fake_run_command(command, check=True):
            del check
            commands.append(command)

        with patch("tools.valid_wheel", side_effect=[False, True]), \
                patch("tools.glob.glob", return_value=[]), \
                patch("tools.os.makedirs"), \
                patch("tools.run_command", side_effect=fake_run_command):
            build_onnxruntime_cann("x86_64")

        command = commands[0]
        self.assertIn("docker buildx build", command)
        self.assertIn("--platform linux/amd64", command)
        self.assertIn("--output type=local,dest=", command)
        self.assertIn("tmp/onnxruntime_cann/amd64", command)
        self.assertIn("--build-arg SOURCE_ARTIFACT=onnxruntime_cann", command)
        self.assertIn("build-source-artifact.dockerfile", command)

    def test_multi_wheel_source_artifact_exports_all_normalized_wheels(self):
        """测试多 wheel 源码产物需要所有归一化 wheel 都存在"""
        commands = []

        def fake_run_command(command, check=True):
            del check
            commands.append(command)

        with patch("tools.valid_wheel", side_effect=[False, True, True]), \
                patch("tools.os.makedirs"), \
                patch("tools.run_command", side_effect=fake_run_command):
            build_source_wheel_artifact("sgl_kernel_npu", "x86_64")

        command = commands[0]
        self.assertIn("tmp/sgl_kernel_npu/amd64", command)
        self.assertIn("--build-arg SOURCE_ARTIFACT=sgl_kernel_npu", command)

    def test_rust_toolchain_download_does_not_use_docker_build(self):
        """测试 Rust 工具链准备阶段直接下载，不拉起 Docker 构建器"""
        commands = []
        built = {"done": False}

        def fake_run_command(command, check=True):
            del check
            commands.append(command)
            if "install.sh" in command:
                built["done"] = True

        def fake_exists(path):
            if path.endswith(("bin/rustc", "bin/cargo")):
                return built["done"]
            return False

        with patch("tools.os.path.exists", side_effect=fake_exists), \
                patch("tools.os.makedirs"), \
                patch("tools.download_cpu_arch_file"), \
                patch("tools.valid_tar_archive", return_value=True), \
                patch("tools.rust_toolchain_url_from_manifest", return_value="https://static.rust-lang.org/dist/rust-stable-x86_64-unknown-linux-gnu.tar.xz"), \
                patch("tools.run_command", side_effect=fake_run_command):
            download_rustup("x86_64")

        command = " ".join(commands)
        self.assertIn("install.sh --prefix=", command)
        self.assertNotIn("docker buildx build", command)
        self.assertNotIn("build-rust-toolchain.dockerfile", command)
        self.assertNotIn("ubuntu:24.04", command)

    def test_downloads_stream_progress_to_terminal(self):
        """测试大文件下载不捕获输出，wget 进度可直接显示在终端"""
        with patch("tools.os.path.exists", return_value=False), \
                patch("tools.os.makedirs"), \
                patch("tools.run_command") as run_command, \
                patch("tools.run_streaming_command") as run_streaming_command:
            download_cpu_arch_file("https://example.com/pkg.whl", "/tmp/pkg.whl")

        run_streaming_command.assert_called_once()
        run_command.assert_not_called()
        self.assertIn("--progress=dot:giga", run_streaming_command.call_args.args[0])

    def test_rust_toolchain_manifest_url_parser(self):
        """测试 Rust stable manifest 中按 target triple 解析完整 toolchain 包 URL"""
        manifest_path = os.path.join(PROJECT_ROOT, "tmp", "test-channel-rust-stable.toml")
        os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            f.write(
                '[pkg.rust.target.x86_64-unknown-linux-gnu]\n'
                'available = true\n'
                'url = "https://static.rust-lang.org/dist/rust-1.92.0-x86_64-unknown-linux-gnu.tar.xz"\n'
            )

        try:
            self.assertEqual(
                rust_toolchain_url_from_manifest(manifest_path, "x86_64-unknown-linux-gnu"),
                "https://static.rust-lang.org/dist/rust-1.92.0-x86_64-unknown-linux-gnu.tar.xz",
            )
        finally:
            os.remove(manifest_path)

    def test_memfabric_uses_zbal_package(self):
        """测试 memfabric 依赖切换到 memfabric-zbal"""
        with open(os.path.join(PROJECT_ROOT, "requirements", "ascend-infer.txt"), encoding="utf-8") as f:
            infer_requirements = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("memfabric-zbal==1.1.0", infer_requirements)
        self.assertNotIn("memfabric-hybrid", infer_requirements)
        self.assertIn("s/^memfabric_hybrid$/memfabric-zbal==1.1.0/", infer_dockerfile)

    def test_ubuntu_uses_prepared_targetarch_uv_without_shell_branch(self):
        """测试 uv 架构选择前移到下载准备阶段"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/uv/${TARGETARCH}/ /usr/local/bin/", content)
        self.assertNotIn("UV_ARCH=", content)
        self.assertNotIn("uv-${UV_ARCH}", content)


    def test_rust_toolchain_prefers_huaweicloud_before_rsproxy(self):
        """Rust 离线下载默认优先华为云镜像，rsproxy 仅作为后置 fallback。"""
        with open(os.path.join(PROJECT_ROOT, "scripts", "tools.py"), encoding="utf-8") as f:
            content = f.read()

        huaweicloud_index = content.index("https://repo.huaweicloud.com/rustup/dist")
        rsproxy_index = content.index("https://rsproxy.cn/dist")
        self.assertLess(huaweicloud_index, rsproxy_index)

    def test_rustup_runtime_is_prepared_in_ubuntu_layer(self):
        """测试 Rust 工具链前移到准备阶段，避免 Docker build 再执行 rustup 联网安装"""
        with open(os.path.join(PROJECT_ROOT, "config", "config.common.json"), encoding="utf-8") as f:
            common_config = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn('"rustup"', common_config)
        self.assertIn("COPY tmp/rustup/${TARGETARCH}/rust/ /opt/rust/", content)
        self.assertIn("PATH=/opt/rust/bin:${PATH}", content)
        self.assertIn("rustc --version && cargo --version", content)
        self.assertNotIn("rustup-init.sh", content)

    def test_node_runtime_is_prepared_in_ubuntu_layer(self):
        """测试 Node.js 运行时前移到 ubuntu 基础层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            ubuntu = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent = f.read()

        self.assertIn("COPY tmp/nodejs/node-linux-${TARGETARCH} /usr/share/node-linux-${TARGETARCH}", ubuntu)
        self.assertIn("ENV PATH=$PATH:/usr/share/node-linux-${TARGETARCH}/bin", ubuntu)
        self.assertIn("export PATH=$PATH:/usr/share/node-linux-\\${TARGETARCH}/bin", ubuntu)
        self.assertNotIn("COPY tmp/nodejs/node-linux-${TARGETARCH}", agent)
        self.assertNotIn("export PATH=$PATH:/usr/share/node-linux-\\${TARGETARCH}/bin", agent)

    def test_python_layer_does_not_write_unused_cpu_arch_marker(self):
        """测试 python 层不再写未使用的架构标记文件"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("cpu_arch_", content)
        self.assertNotIn('if [ ${TARGETARCH} = "amd64" ]', content)

    def test_start_script_has_interpreter_and_default_command(self):
        """测试 start.sh 不是空 executable，避免 exec format error"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("echo '#!/usr/bin/env bash'", content)
        self.assertIn('echo \'exec "$@"\'', content)
        self.assertIn('ENTRYPOINT ["/usr/local/bin/start.sh"]', content)
        self.assertIn('CMD ["/bin/bash"]', content)
        self.assertNotIn("touch /usr/local/bin/start.sh", content)

    def test_ascend_images_use_shared_dependency_excludes(self):
        """测试昇腾 NPU 共享依赖只在 ascend-torch 层安装一次"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_layer = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_layer = f.read()

        normalized = " ".join(torch_layer.split())
        self.assertRegex(
            normalized,
            re.escape("uv pip install -r ${REQUIREMENTS_DIR}/npu.txt")
            + r"\s+\\?\s+"
            + re.escape("--exclude ${REQUIREMENTS_DIR}/exclude.txt"),
        )
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/npu.txt", mind_layer)
        for content in (torch_layer, mind_layer):
            self.assertNotIn("--no-config", content)
            self.assertNotIn("--default-index", content)
            self.assertNotIn("--index-strategy", content)
            self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/npu.txt --exclude /tmp/exclude.txt", content)

    def test_uv_global_config_includes_cpu_torch_index(self):
        """测试全局 uv 配置包含 PyTorch CPU 源"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("index-strategy = \"unsafe-best-match\"", content)
        self.assertIn("https://pypi.tuna.tsinghua.edu.cn/simple", content)
        self.assertNotIn("https://pypi.org/simple", content)
        self.assertIn("download.pytorch.org/whl/cpu", content)

    def test_pip_config_has_official_pypi_fallback(self):
        """测试 pip 配置保留官方 PyPI 兜底源"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("pip3 config set global.extra-index-url https://pypi.org/simple", content)

    def test_package_installs_use_uv_pip(self):
        """测试执行路径不再使用裸 pip install 安装包"""
        search_roots = ("dockerfiles", "scripts")
        bare_pip_install = re.compile(
            r"(?:\bpip3?\s+install\b|\bpython[0-9.]*\s+-m\s+pip\s+install\b)"
        )

        for root in search_roots:
            root_path = os.path.join(PROJECT_ROOT, root)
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

    def test_dynamic_image_metadata_stays_after_expensive_ubuntu_layers(self):
        """测试动态镜像元信息不破坏第 1 层大缓存"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        metadata_index = content.index("COPY tmp/ascend_install.md /opt/ascend_install.md")
        self.assertLess(content.index("apt-get install --no-install-recommends"), metadata_index)
        self.assertLess(content.index("COPY tmp/rustup/${TARGETARCH}/rust/"), metadata_index)
        self.assertLess(content.index("COPY tmp/nodejs/node-linux-${TARGETARCH}"), metadata_index)
        self.assertLess(content.index("RUN echo \"source /usr/local/Ascend/ascend-toolkit/set_env.sh\""), metadata_index)

    def test_late_npu_layers_do_not_install_apt_packages(self):
        """测试后续 NPU 层不再安装通用 apt 包"""
        for dockerfile in ("4-ascend-torch.dockerfile", "5-ascend-mind.dockerfile", "9-ascend-infer.dockerfile"):
            with open(os.path.join(PROJECT_ROOT, "dockerfiles", dockerfile), encoding="utf-8") as f:
                content = f.read()

            self.assertNotIn("apt-get", content, dockerfile)

    def test_python_build_helpers_are_in_npu_requirements(self):
        """测试 Python 构建辅助包统一放在 NPU requirements"""
        with open(os.path.join(PROJECT_ROOT, "requirements", "npu.txt"), encoding="utf-8") as f:
            common_manifest = f.read()
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("-r npu-dev-tools.txt", common_manifest)
        self.assertIn("setuptools-scm", common_requirements)
        self.assertIn("nanobind", common_requirements)
        self.assertNotIn("uv pip install setuptools-scm nanobind", infer_dockerfile)

    def test_onnxruntime_cann_is_cached_for_ascend_torch_layer(self):
        """测试 onnxruntime-cann 源码构建产物归属在 ascend-torch 缓存 wheel"""
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            torch_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "build-source-artifact.dockerfile"), encoding="utf-8") as f:
            source_build_dockerfile = f.read()

        self.assertIn("onnxruntime==1.24.4", common_requirements)
        self.assertNotIn("onnxruntime-cann", common_requirements)
        self.assertIn("COPY tmp/onnxruntime_cann/${TARGETARCH}/onnxruntime_cann.whl", torch_dockerfile)
        self.assertIn("uv pip install /tmp/onnxruntime_cann.whl", torch_dockerfile)
        self.assertNotIn("git clone --depth 1 -b v1.24.4 https://github.com/microsoft/onnxruntime.git", torch_dockerfile)
        self.assertNotIn("git clone --depth 1 https://gitcode.com/leland17/yunchang.git", torch_dockerfile)
        self.assertIn("ARG SOURCE_ARTIFACT", source_build_dockerfile)
        self.assertIn('"${SOURCE_ARTIFACT}" = "onnxruntime_cann"', source_build_dockerfile)
        self.assertIn('"${SOURCE_ARTIFACT}" = "torchvision_npu"', source_build_dockerfile)
        self.assertIn('"${SOURCE_ARTIFACT}" = "torchcodec"', source_build_dockerfile)
        self.assertIn('"${SOURCE_ARTIFACT}" = "yunchang"', source_build_dockerfile)
        self.assertIn('"${SOURCE_ARTIFACT}" = "mindie_sd"', source_build_dockerfile)
        self.assertIn('"${SOURCE_ARTIFACT}" = "sgl_kernel_npu"', source_build_dockerfile)
        self.assertNotIn("onnxruntime clone retry", source_build_dockerfile)
        self.assertIn("--use_cann", source_build_dockerfile)
        self.assertIn("--build_wheel", source_build_dockerfile)

    def test_source_built_wheels_are_consumed_from_tmp_cache(self):
        """测试源码编译 wheel 统一从 tmp 缓存消费"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("COPY tmp/mindie_sd/${TARGETARCH}/mindiesd.whl", mind_dockerfile)
        self.assertIn("uv pip install /tmp/mindiesd.whl", mind_dockerfile)
        self.assertNotIn("git clone -b ${MINDIE_VERSION} https://gitcode.com/Ascend/MindIE-SD.git", mind_dockerfile)
        self.assertIn("COPY tmp/sgl_kernel_npu/${TARGETARCH}/deep_ep.whl", infer_dockerfile)
        self.assertIn("COPY tmp/sgl_kernel_npu/${TARGETARCH}/sgl_kernel_npu.whl", infer_dockerfile)
        self.assertNotIn("git clone https://gitcode.com/leland17/sgl-kernel-npu.git", infer_dockerfile)

    def test_npu_requirements_are_grouped_by_build_use(self):
        """测试 npu 只作为 NPU 共享依赖入口，实际包按用途拆分"""
        with open(os.path.join(PROJECT_ROOT, "requirements", "npu.txt"), encoding="utf-8") as f:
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
            self.assertTrue(os.path.exists(os.path.join(PROJECT_ROOT, "requirements", grouped_file)))

    def test_npu_runtime_requirements_are_removed(self):
        """测试上层 clone 环境不再安装 npu-runtime 覆盖依赖"""
        common_requirements = read_requirement_closure("npu.txt")
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "5-ascend-mind.dockerfile"), encoding="utf-8") as f:
            mind_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertFalse(os.path.exists(os.path.join(PROJECT_ROOT, "requirements", "npu-runtime.txt")))
        self.assertFalse(os.path.exists(os.path.join(PROJECT_ROOT, "requirements", "ascend-mind.txt")))
        self.assertNotIn("npu-runtime.txt", mind_dockerfile)
        self.assertNotIn("npu-runtime.txt", infer_dockerfile)
        self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/${MAMBA_MIND}.txt", mind_dockerfile)
        self.assertIn("easydict==1.13", common_requirements)
        self.assertIn("librosa==0.11.0", common_requirements)
        self.assertIn("remote_pdb==2.1.0", common_requirements)

    def test_cuda_layer_uses_requirements_for_plain_python_packages(self):
        """测试 CUDA 层普通 Python 依赖不再散落在 Dockerfile 中"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "3-cuda-torch.dockerfile"), encoding="utf-8") as f:
            cuda_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "requirements", "cuda.txt"), encoding="utf-8") as f:
            cuda_requirements = f.read()
        npu_requirements = read_requirement_closure("npu.txt")

        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/cuda.txt", cuda_dockerfile)
        self.assertIn("git+https://github.com/descriptinc/audiotools", cuda_requirements)
        self.assertIn("git+https://github.com/descriptinc/audiotools", npu_requirements)
        self.assertNotIn("audiotool\n", cuda_requirements)
        self.assertNotIn("descript-audiotools==0.7.2", cuda_requirements)
        self.assertNotIn("descript-audiotools==0.7.2", npu_requirements)
        self.assertNotIn("uv pip install diffusers peft librosa audiotool yunchang", cuda_dockerfile)

    def test_agent_temp_exports_are_in_incremental_layer(self):
        """测试 agent 临时导出内容独立到增量层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "6-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent_base_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "7-ascend-runtime-base.dockerfile"), encoding="utf-8") as f:
            agent_incremental_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "requirements", "multi-version.txt"), encoding="utf-8") as f:
            multi_version_requirements = f.read()

        self.assertNotIn("transformers==4.57.6", agent_base_dockerfile)
        self.assertNotIn("numpy==1.26.4", agent_base_dockerfile)
        self.assertNotIn("uv pip install transformers==4.57.6", agent_incremental_dockerfile)
        self.assertNotIn("uv pip install numpy==1.26.4", agent_incremental_dockerfile)
        self.assertIn("transformers==4.57.6", multi_version_requirements)
        self.assertIn("numpy==1.26.4", multi_version_requirements)
        self.assertIn(
            "uv pip install -r ${REQUIREMENTS_DIR}/multi-version.txt --target=$WORKSPACE/transformers-4.57.6",
            agent_incremental_dockerfile,
        )
        self.assertIn(
            "uv pip install -r ${REQUIREMENTS_DIR}/multi-version.txt --target=$WORKSPACE/numpy-1.26.4",
            agent_incremental_dockerfile,
        )

    def test_openclaw_dependency_is_removed(self):
        """测试工程不再包含 openclaw 依赖内容"""
        search_roots = ["config", "dockerfiles"]
        for root in search_roots:
            path = os.path.join(PROJECT_ROOT, root)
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
        context = BuildContext(PROJECT_ROOT)
        infer_plan = create_image_build_plan(context, "9", arch="amd64", device="a2")
        release_plan = create_image_build_plan(context, "10", arch="amd64", device="a2")

        self.assertNotIn("/ascend-a2-ubuntu:", infer_plan.dest_image)
        self.assertIn("/ascend-a2-ubuntu:", release_plan.dest_image)
        self.assertTrue(release_plan.dockerfile.endswith("dockerfiles/10-ascend-latest.dockerfile"))
        self.assertIn("swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest", release_plan.docker_cmd)

    def test_latest_layer_is_thin_patch_layer(self):
        """测试第 10 层只做轻量 latest 增量修补"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "10-ascend-latest.dockerfile"), encoding="utf-8") as f:
            latest_dockerfile = f.read()

        self.assertIn("COPY requirements/latest.txt ${REQUIREMENTS_DIR}/latest.txt", latest_dockerfile)
        self.assertIn("uv pip install -r", latest_dockerfile)
        self.assertNotIn("git clone", latest_dockerfile)
        self.assertNotIn("COPY tmp/cann", latest_dockerfile)
        self.assertNotIn("COPY tmp/triton_ascend", latest_dockerfile)
        self.assertNotIn("conda create", latest_dockerfile)

if __name__ == "__main__":
    unittest.main()
