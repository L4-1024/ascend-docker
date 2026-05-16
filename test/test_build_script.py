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

from build import prepare_build_targets
from build import parse_args
from build import main
from build_context import BuildContext
from image_planner import create_image_build_plan
from tools import (
    cann_package_names,
    container_to_cpu_arch,
    container_arch_path,
    cpu_to_container_arch,
    download_cann,
    download_mindstudio_jupyterlab,
    download_torch_npu,
    download_triton_ascend,
    existing_container_arch_path,
    node_arch_for_cpu,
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
        self.assertEqual(build_targets, ["1", "2", "4", "5", "6", "7", "8"])
        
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
        self.assertEqual(build_targets, ["1", "2", "4", "5", "6", "7", "8", "3"])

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

    def test_parallel_build_failure_exits_nonzero(self):
        """测试并行构建失败时 CLI 返回非零退出码"""
        with patch.object(sys, "argv", ["build.py", "--device", "a2", "npu"]):
            with patch("build.build_parallel_with_dependencies", return_value={"1": True, "2": False}):
                with self.assertRaises(SystemExit) as exc:
                    main()

        self.assertEqual(exc.exception.code, 1)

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

    def test_download_cann_skips_existing_offline_runfiles(self):
        """测试 CANN 离线包已存在时不会重复下载"""
        with patch("tools.download_cpu_arch_file") as download:
            download_cann("x86_64", "8.5.1", "a3")

        download.assert_not_called()

    def test_cann_package_names_are_device_specific(self):
        """测试不同设备选择对应的 CANN ops 离线包"""
        self.assertIn("Ascend-cann-910b-ops_8.5.1_linux-{arch}.run", cann_package_names("8.5.1", "a2"))
        self.assertIn("Ascend-cann-A3-ops_8.5.1_linux-{arch}.run", cann_package_names("8.5.1", "a3"))
        self.assertIn("Ascend-cann-950-ops_8.5.1_linux-{arch}.run", cann_package_names("8.5.1", "a5"))

    def test_ascend_torch_installs_cann_from_local_runfiles(self):
        """测试 CANN 安装不再通过 apt 下载或安装"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("COPY tmp/cann${CANN_VERSION}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/cann/", content)
        self.assertIn('install_run "Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"', content)
        self.assertNotIn("apt-get download", content)
        self.assertNotIn("apt-get install -y --no-install-recommends ascend-cann", content)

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
        self.assertIn("COPY requirements/${TARGETARCH}.txt ${REQUIREMENTS_DIR}/arch.txt", content)
        self.assertNotIn('if [ "$TARGETARCH" = "amd64" ]', content)
        self.assertNotIn('if [ "$TARGETARCH" = "arm64" ]', content)
        self.assertNotIn("ls /tmp/torch_npu-", content)

    def test_torchvision_npu_is_installed_in_ascend_torch_layer(self):
        """测试 torchvision-npu 前移到 ascend-torch 层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            ascend_torch_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "7-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent_base_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "8-ascend-runtime.dockerfile"), encoding="utf-8") as f:
            agent_incremental_dockerfile = f.read()

        self.assertIn("git clone https://gitcode.com/Ascend/vision.git", ascend_torch_dockerfile)
        self.assertIn("uv pip install dist/torchvision_npu*.whl", ascend_torch_dockerfile)
        self.assertNotIn("torchvision_npu", agent_base_dockerfile)
        self.assertNotIn("Ascend/vision", agent_base_dockerfile)
        self.assertNotIn("torchvision_npu", agent_incremental_dockerfile)

    def test_arm64_builds_torchcodec_from_source(self):
        """测试 arm64 场景从源码安装 torchcodec"""
        with open(os.path.join(PROJECT_ROOT, "requirements", "amd64.txt"), encoding="utf-8") as f:
            amd64_requirements = f.read()
        with open(os.path.join(PROJECT_ROOT, "requirements", "arm64.txt"), encoding="utf-8") as f:
            arm64_requirements = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "4-ascend-torch.dockerfile"), encoding="utf-8") as f:
            dockerfile = f.read()

        self.assertIn("torchcodec==0.10.0", amd64_requirements)
        self.assertIn("git+https://github.com/pytorch/torchcodec.git@v0.10.0", arm64_requirements)
        self.assertIn("COPY requirements/${TARGETARCH}.txt ${REQUIREMENTS_DIR}/arch.txt", dockerfile)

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
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "6-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertTrue(any(dst.endswith("tmp/triton_ascend/amd64/triton_ascend.whl") for _, dst in copied))
        self.assertNotIn("triton-ascend==3.2.0", infer_requirements)
        self.assertIn("COPY tmp/triton_ascend/${TARGETARCH}/triton_ascend.whl", infer_dockerfile)
        self.assertIn("uv pip install /tmp/triton_ascend.whl", infer_dockerfile)

    def test_memfabric_uses_zbal_package(self):
        """测试 memfabric 依赖切换到 memfabric-zbal"""
        with open(os.path.join(PROJECT_ROOT, "requirements", "ascend-infer.txt"), encoding="utf-8") as f:
            infer_requirements = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "6-ascend-infer.dockerfile"), encoding="utf-8") as f:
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

    def test_node_runtime_is_prepared_in_ubuntu_layer(self):
        """测试 Node.js 运行时前移到 ubuntu 基础层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "1-ubuntu.dockerfile"), encoding="utf-8") as f:
            ubuntu = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "7-ascend-agent.dockerfile"), encoding="utf-8") as f:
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
        """测试昇腾镜像通用依赖安装复用共享排除清单"""
        for dockerfile in ("4-ascend-torch.dockerfile", "5-ascend-mind.dockerfile"):
            with open(os.path.join(PROJECT_ROOT, "dockerfiles", dockerfile), encoding="utf-8") as f:
                content = f.read()

            normalized = " ".join(content.split())
            self.assertRegex(
                normalized,
                re.escape("uv pip install -r ${REQUIREMENTS_DIR}/common.txt")
                + r"\s+\\?\s+"
                + re.escape("--exclude ${REQUIREMENTS_DIR}/exclude.txt"),
            )
            self.assertNotIn("--no-config", content)
            self.assertNotIn("--default-index", content)
            self.assertNotIn("--index-strategy", content)
            self.assertNotIn("uv pip install -r ${REQUIREMENTS_DIR}/common.txt --exclude /tmp/exclude.txt", content)

    def test_uv_global_config_includes_cpu_torch_index(self):
        """测试全局 uv 配置包含 PyTorch CPU 源"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("index-strategy = \"unsafe-best-match\"", content)
        self.assertIn("https://pypi.tuna.tsinghua.edu.cn/simple", content)
        self.assertIn("https://pypi.org/simple", content)
        self.assertIn("download.pytorch.org/whl/cpu", content)

    def test_pip_config_has_official_pypi_fallback(self):
        """测试 pip 配置保留官方 PyPI 兜底源"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "2-python.dockerfile"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn("pip3 config set global.extra-index-url https://pypi.org/simple", content)

    def test_late_npu_layers_do_not_install_apt_packages(self):
        """测试后续 NPU 层不再安装通用 apt 包"""
        for dockerfile in ("4-ascend-torch.dockerfile", "5-ascend-mind.dockerfile", "6-ascend-infer.dockerfile"):
            with open(os.path.join(PROJECT_ROOT, "dockerfiles", dockerfile), encoding="utf-8") as f:
                content = f.read()

            self.assertNotIn("apt-get", content, dockerfile)

    def test_python_build_helpers_are_in_common_requirements(self):
        """测试 Python 构建辅助包统一放在 common requirements"""
        with open(os.path.join(PROJECT_ROOT, "requirements", "common.txt"), encoding="utf-8") as f:
            common_requirements = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "6-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_dockerfile = f.read()

        self.assertIn("setuptools-scm", common_requirements)
        self.assertIn("nanobind", common_requirements)
        self.assertNotIn("uv pip install setuptools-scm nanobind", infer_dockerfile)

    def test_cuda_layer_uses_requirements_for_plain_python_packages(self):
        """测试 CUDA 层普通 Python 依赖不再散落在 Dockerfile 中"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "3-torch-cuda.dockerfile"), encoding="utf-8") as f:
            cuda_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "requirements", "cuda.txt"), encoding="utf-8") as f:
            cuda_requirements = f.read()

        self.assertIn("uv pip install -r ${REQUIREMENTS_DIR}/cuda.txt", cuda_dockerfile)
        self.assertIn("audiotool", cuda_requirements)
        self.assertNotIn("uv pip install diffusers peft librosa audiotool yunchang", cuda_dockerfile)

    def test_agent_temp_exports_are_in_incremental_layer(self):
        """测试 agent 临时导出内容独立到增量层"""
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "7-ascend-agent.dockerfile"), encoding="utf-8") as f:
            agent_base_dockerfile = f.read()
        with open(os.path.join(PROJECT_ROOT, "dockerfiles", "8-ascend-runtime.dockerfile"), encoding="utf-8") as f:
            agent_incremental_dockerfile = f.read()

        self.assertNotIn("transformers==4.57.6", agent_base_dockerfile)
        self.assertNotIn("numpy==1.26.4", agent_base_dockerfile)
        self.assertIn(
            "uv pip install transformers==4.57.6 --target=$WORKSPACE/transformers-4.57.6",
            agent_incremental_dockerfile,
        )
        self.assertIn(
            "uv pip install numpy==1.26.4 --target=$WORKSPACE/numpy-1.26.4",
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

    def test_final_agent_image_name_stays_unchanged(self):
        """测试 8 层保持最终 agent 镜像命名"""
        context = BuildContext(PROJECT_ROOT)
        plan = create_image_build_plan(context, "8", arch="amd64", device="a2")

        self.assertIn("/ascend-a2-ubuntu:", plan.dest_image)
        self.assertTrue(plan.dockerfile.endswith("dockerfiles/8-ascend-runtime.dockerfile"))

if __name__ == "__main__":
    unittest.main()
