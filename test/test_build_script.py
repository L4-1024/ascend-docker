#!/usr/bin/env python3
"""Build system configuration and invariant tests.

Validates layer configuration, Dockerfile invariants, and build system
consistency. Run with: python test/test_build_script.py
"""
import json
import os
import re
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


def _read(path: str) -> str:
    with open(os.path.join(PROJECT_ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def _load_json(path: str):
    with open(os.path.join(PROJECT_ROOT, path), encoding="utf-8") as fh:
        return json.load(fh)


def _load_all_layers():
    """Load all layer configs from the three scenario files."""
    from build_system.config.loader import load_config_data
    return load_config_data(PROJECT_ROOT)


class TestLayerConfiguration(unittest.TestCase):
    """Validate layer JSON structure and consistency."""

    def setUp(self):
        self.config_data = _load_all_layers()

    def test_all_indices_unique(self):
        indices = [item["index"] for item in self.config_data]
        self.assertEqual(len(indices), len(set(indices)), "Duplicate layer index found")

    def test_index_continuity(self):
        indices = sorted(item["index"] for item in self.config_data)
        expected = list(range(1, len(indices) + 1))
        self.assertEqual(indices, expected, f"Layer indices should be 1..{len(indices)}, got {indices}")

    def test_required_fields(self):
        for item in self.config_data:
            for field in ("index", "name", "type", "tag"):
                self.assertIn(field, item, f"Layer {item.get('index')} missing field '{field}'")

    def test_valid_types(self):
        valid = {"common", "gpu", "npu"}
        for item in self.config_data:
            self.assertIn(item["type"], valid, f"Layer {item['index']} has invalid type '{item['type']}'")

    def test_base_references_exist(self):
        indices = {item["index"] for item in self.config_data}
        for item in self.config_data:
            if item["index"] == 1:
                continue
            base = item.get("base", {})
            self.assertIn("index", base, f"Layer {item['index']} missing base.index")
            self.assertIn(base["index"], indices, f"Layer {item['index']} base.index {base['index']} not found")

    def test_dockerfiles_exist(self):
        for item in self.config_data:
            dockerfile = f"dockerfiles/{item['index']}-{item['name']}.dockerfile"
            path = os.path.join(PROJECT_ROOT, dockerfile)
            self.assertTrue(os.path.exists(path), f"Missing Dockerfile: {dockerfile}")

    def test_device_variant_is_bool(self):
        for item in self.config_data:
            if "device_variant" in item:
                self.assertIsInstance(item["device_variant"], bool,
                    f"Layer {item['index']} device_variant must be bool")

    def test_single_release_layer(self):
        release_layers = [item for item in self.config_data if item.get("release_image")]
        self.assertEqual(len(release_layers), 1, "Exactly one layer should have release_image=true")

    def test_release_layer_is_last(self):
        release = [item for item in self.config_data if item.get("release_image")][0]
        max_index = max(item["index"] for item in self.config_data)
        self.assertEqual(release["index"], max_index, "Release layer must be the last in chain")

    def test_npu_target_chain(self):
        """NPU target should be 1,2,3,5,6,7,8,9 — excludes GPU layer 4."""
        from build_system.config.loader import load_build_config
        config = load_build_config(PROJECT_ROOT)
        npu_final = config["targets"]["npu"]["final_layers"]
        self.assertEqual(npu_final, [9])

    def test_gpu_target_chain(self):
        from build_system.config.loader import load_build_config
        config = load_build_config(PROJECT_ROOT)
        gpu_final = config["targets"]["gpu"]["final_layers"]
        self.assertEqual(gpu_final, [4])

    def test_no_cycle_in_dependencies(self):
        from build_system.planning.dependencies import topological_sort_with_levels
        from build_system.core.context import BuildContext
        ctx = BuildContext(project_root=PROJECT_ROOT, strict_config=True)
        all_targets = ctx.all_indices()
        levels = topological_sort_with_levels(all_targets, ctx)
        resolved = {idx for level in levels for idx in level}
        self.assertEqual(resolved, set(all_targets), "Cycle detected or missing layers in topo sort")


class TestDeviceConfiguration(unittest.TestCase):
    """Validate device manifest."""

    def setUp(self):
        self.devices = _load_json("config/manifests/devices.json")

    def test_expected_devices(self):
        for device in ("a2", "a3", "a5"):
            self.assertIn(device, self.devices, f"Missing device: {device}")

    def test_required_fields(self):
        for device, info in self.devices.items():
            for field in ("cann_ops_package", "soc_version", "release_suffix", "chip", "enabled"):
                self.assertIn(field, info, f"Device {device} missing field '{field}'")

    def test_cann_ops_packages(self):
        expected = {
            "a2": "Ascend-cann-910b-ops",
            "a3": "Ascend-cann-A3-ops",
            "a5": "Ascend-cann-950-ops",
        }
        for device, pkg in expected.items():
            self.assertEqual(self.devices[device]["cann_ops_package"], pkg)


class TestDockerfileInvariants(unittest.TestCase):
    """Validate Dockerfile content invariants."""

    def _dockerfile(self, name: str) -> str:
        return _read(f"dockerfiles/{name}")

    def test_npu_cann_apt_must_be_noninteractive(self):
        """If an NPU Dockerfile installs CANN via apt, it must be non-interactive (-y)."""
        npu_files = [
            "5-ascend-cann-torch.dockerfile",
            "6-infer-deps.dockerfile",
            "7-ascend-infer-engines.dockerfile",
            "8-ascend-device.dockerfile",
            "9-ascend-release.dockerfile",
        ]
        for name in npu_files:
            content = self._dockerfile(name)
            for line in content.splitlines():
                if "apt-get" in line and "ascend-cann" in line and "install" in line:
                    self.assertIn("-y", line, f"{name} apt CANN install must pass -y: {line}")
                    self.assertIn(
                        "DEBIAN_FRONTEND=noninteractive",
                        content,
                        f"{name} apt CANN install must set DEBIAN_FRONTEND=noninteractive",
                    )

    def test_no_cuda_index_in_npu_dockerfiles(self):
        """NPU Dockerfiles must not reference CUDA PyTorch indexes."""
        npu_files = [
            "5-ascend-cann-torch.dockerfile",
            "7-ascend-infer-engines.dockerfile",
            "3-node-toolkit.dockerfile",
            "8-ascend-device.dockerfile",
            "9-ascend-release.dockerfile",
        ]
        for name in npu_files:
            content = self._dockerfile(name)
            self.assertNotIn("download.pytorch.org/whl/cu", content,
                f"{name} must not use CUDA PyTorch index")

    def test_layer1_has_start_entrypoint(self):
        content = self._dockerfile("1-ubuntu.dockerfile")
        self.assertIn("ENTRYPOINT", content)
        self.assertIn("start.sh", content)

    def test_layer5_installs_cann_from_runfiles(self):
        content = self._dockerfile("5-ascend-cann-torch.dockerfile")
        self.assertIn("install_cann.sh", content,
            "Layer 5 should install CANN via staged install script")

    def test_layer8_device_variant(self):
        content = self._dockerfile("8-ascend-device.dockerfile")
        self.assertIn("DEVICE", content, "Layer 8 should use DEVICE build arg")
        self.assertIn("CANN_OPS_PACKAGE", content, "Layer 8 should use CANN_OPS_PACKAGE build arg")

    def test_layer9_has_release_metadata(self):
        content = self._dockerfile("9-ascend-release.dockerfile")
        self.assertIn("ascend_install.md", content)
        # image.info 已合并到 ascend_install.md，不再单独 COPY

    def test_layer7_symlink_block_syntax(self):
        """Layer 7 link_site_package calls must all be terminated with ; or ; \\."""
        content = self._dockerfile("7-ascend-infer-engines.dockerfile")
        lines = content.split("\n")
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("link_site_package ") and not stripped.endswith(";") and not stripped.endswith("\\"):
                if not stripped.endswith("; \\"):
                    self.fail(
                        f"Line {i+1} in 7-ascend-infer-engines.dockerfile: "
                        f"link_site_package call not terminated: {stripped}")


class TestBuildContext(unittest.TestCase):
    """Validate BuildContext initialization and derived properties."""

    def setUp(self):
        from build_system.core.context import BuildContext
        self.ctx = BuildContext(project_root=PROJECT_ROOT, strict_config=True)

    def test_all_indices(self):
        self.assertEqual(set(self.ctx.all_indices()), {"1", "2", "3", "4", "5", "6", "7", "8", "9"})

    def test_enabled_devices(self):
        devices = self.ctx.enabled_devices()
        self.assertIn("a2", devices)
        self.assertIn("a3", devices)
        self.assertIn("a5", devices)

    def test_npu_target_indices(self):
        npu = self.ctx.npu_targets()
        self.assertEqual(npu, ["1", "2", "3", "5", "6", "7", "8", "9"])

    def test_device_variant_indices(self):
        variants = self.ctx.device_variant_indices()
        self.assertIn("8", variants)
        self.assertIn("9", variants)
        self.assertNotIn("5", variants)
        self.assertNotIn("6", variants)

    def test_release_indices(self):
        releases = self.ctx.release_indices()
        self.assertEqual(releases, ["9"])

    def test_global_tag(self):
        tag = self.ctx.global_tag
        self.assertTrue(len(tag) > 0, "global_tag should not be empty")

    def test_build_dependencies_chain(self):
        deps = self.ctx.build_dependencies()
        self.assertIsNone(deps["1"])
        self.assertEqual(deps["2"], "1")
        self.assertEqual(deps["3"], "2")
        self.assertEqual(deps["5"], "3")
        self.assertEqual(deps["9"], "8")


class TestSoftwareMetadata(unittest.TestCase):
    """Validate software.json files exist and have required structure."""

    def test_all_layers_have_software_json(self):
        config_data = _load_all_layers()
        for item in config_data:
            path = f"config/layers/{item['index']}-{item['name']}/software.json"
            full = os.path.join(PROJECT_ROOT, path)
            self.assertTrue(os.path.exists(full), f"Missing software.json: {path}")

    def test_software_entries_have_version(self):
        config_data = _load_all_layers()
        for item in config_data:
            path = f"config/layers/{item['index']}-{item['name']}/software.json"
            data = _load_json(path)
            for key, value in data.items():
                if key.startswith("_"):
                    continue
                if isinstance(value, dict) and "version" in value:
                    self.assertIn("method", value,
                        f"{path}: {key} has version but no method")
                    self.assertIn("cache_reuse", value,
                        f"{path}: {key} has version but no cache_reuse")

    def test_cache_reuse_values(self):
        valid_modes = {"project_bound", "arch_bound", "device_bound"}
        config_data = _load_all_layers()
        for item in config_data:
            path = f"config/layers/{item['index']}-{item['name']}/software.json"
            data = _load_json(path)
            for key, value in data.items():
                if not isinstance(value, dict):
                    continue
                mode = value.get("cache_reuse")
                if mode:
                    self.assertIn(mode, valid_modes,
                        f"{path}: {key} has invalid cache_reuse '{mode}'")


class TestDockerignore(unittest.TestCase):
    """Validate .dockerignore does not exclude required build files."""

    def test_cache_ascend_install_md_not_excluded(self):
        content = _read(".dockerignore")
        lines = content.strip().split("\n")
        # Check that !cache/ascend_install.md negation exists
        has_negation = any("!cache/ascend_install.md" in line for line in lines)
        self.assertTrue(has_negation,
            ".dockerignore must include !cache/ascend_install.md negation")


class TestBuildHelpText(unittest.TestCase):
    """Validate build.sh help text matches actual layer structure."""

    def test_no_layer_10_reference(self):
        content = _read("build.sh")
        # More precise: check the help block doesn't mention layer 10
        help_match = re.search(r'print_help\(\)\s*\{(.*?)\}', content, re.DOTALL)
        if help_match:
            help_text = help_match.group(1)
            self.assertNotRegex(help_text, r'\b10\b.*latest',
                "build.sh help should not reference layer 10")

    def test_npu_target_list(self):
        content = _read("build.sh")
        self.assertIn("[1,2,3,5,6,7,8,9]", content,
            "build.sh help should list npu target as [1,2,3,5,6,7,8,9]")




class TestYqAndScopedInstallMd(unittest.TestCase):
    """Validate yq installation and per-device/per-arch ascend_install.md isolation."""

    def test_default_python_path_in_system_profile_and_local_bin(self):
        l1 = _read("dockerfiles/1-ubuntu.dockerfile")
        self.assertNotIn("node-linux-\\${TARGETARCH}", l1, "Layer 1 myenv.sh must expand TARGETARCH at build time")
        for df in ("dockerfiles/2-python-runtime.dockerfile", "dockerfiles/9-ascend-release.dockerfile"):
            content = _read(df)
            self.assertIn("/etc/profile.d/mamba.sh", content)
            self.assertIn("/etc/environment", content)
            self.assertIn("/usr/local/bin/${bin}", content)

    def test_layer1_installs_yq(self):
        content = _read("dockerfiles/1-ubuntu.dockerfile")
        self.assertRegex(content, r"(?m)^\s+yq\s+\\$", "Layer 1 must install yq via apt")

    def test_layer9_copies_scoped_ascend_install_md_and_links_yq(self):
        content = _read("dockerfiles/9-ascend-release.dockerfile")
        self.assertIn(
            "COPY cache/ascend_install/${DEVICE}/${TARGETARCH}/ascend_install.md /opt/ascend_install.md",
            content,
        )
        self.assertIn("/usr/local/bin/yq", content)

    def test_dockerignore_allows_scoped_ascend_install_dir(self):
        content = _read(".dockerignore")
        self.assertIn("!cache/ascend_install/", content)
        self.assertIn("!cache/ascend_install/**", content)

    def test_write_ascend_install_md_isolates_device_and_arch(self):
        from pathlib import Path
        import tempfile
        from build_system.core.context import BuildContext
        from build_system.execution.runner import write_ascend_install_md, _extract_plan_arches

        self.assertEqual(
            _extract_plan_arches(["docker", "buildx", "build", "--platform", "linux/amd64,linux/arm64"]),
            ["amd64", "arm64"],
        )
        self.assertEqual(
            _extract_plan_arches(["docker", "buildx", "build", "--platform=linux/arm64"]),
            ["arm64"],
        )

        from unittest.mock import PropertyMock, patch

        ctx = BuildContext(project_root=PROJECT_ROOT, strict_config=True)
        with tempfile.TemporaryDirectory() as td:
            with patch.object(BuildContext, "tmp_dir", new_callable=PropertyMock, return_value=td):
                write_ascend_install_md(ctx, device="a2", arch="amd64")
                write_ascend_install_md(ctx, device="a2", arch="arm64")
                write_ascend_install_md(ctx, device="a5", arch="arm64")

            a2_amd64 = Path(td, "ascend_install", "a2", "amd64", "ascend_install.md").read_text(encoding="utf-8")
            a2_arm64 = Path(td, "ascend_install", "a2", "arm64", "ascend_install.md").read_text(encoding="utf-8")
            a5_arm64 = Path(td, "ascend_install", "a5", "arm64", "ascend_install.md").read_text(encoding="utf-8")

            self.assertIn("| 设备 | a2 (Ascend A2 / 910B) |", a2_amd64)
            self.assertIn("| CPU 架构 | x86_64 |", a2_amd64)
            self.assertIn("| 容器架构 | amd64 |", a2_amd64)

            self.assertIn("| 设备 | a2 (Ascend A2 / 910B) |", a2_arm64)
            self.assertIn("| CPU 架构 | aarch64 |", a2_arm64)
            self.assertIn("| 容器架构 | arm64 |", a2_arm64)

            self.assertIn("| 设备 | a5 (Ascend A5 / 950) |", a5_arm64)
            self.assertIn("| 芯片 | Ascend950 |", a5_arm64)
            self.assertIn("| CPU 架构 | aarch64 |", a5_arm64)
            self.assertIn("| 容器架构 | arm64 |", a5_arm64)




import json as _json
from pathlib import Path as _Path

class TestSmokeRegressionGuards(unittest.TestCase):
    def test_layer5_cpu_torch_meta_forbids_pypi_extra_index(self):
        meta = _json.loads(
            _Path("config/layers/5-ascend-cann-torch/download/meta.json").read_text(encoding="utf-8")
        )
        for pkg in ("torch", "torchvision", "torchaudio"):
            build_cfg = meta[pkg]["build"]
            self.assertIn("/whl/cpu", build_cfg["index_url"])
            self.assertFalse(
                build_cfg.get("extra_index_urls"),
                f"{pkg} must not set extra_index_urls to avoid CUDA wheel pollution from PyPI",
            )

    def test_verify_cpu_torch_wheel_rejects_cuda_and_non_cpu_tag(self):
        import tempfile
        from build_system.artifacts.prepare import _verify_cpu_torch_wheel

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = _Path(td) / "unpacked"
            cache_dir = _Path(td) / "cache"
            tmp_dir.mkdir()
            cache_dir.mkdir()

            # Non-+cpu wheel filename must be rejected
            (cache_dir / "torchvision-0.28.0-cp313-cp313-manylinux_2_28_x86_64.whl").write_bytes(b"")
            with self.assertRaises(RuntimeError):
                _verify_cpu_torch_wheel(
                    "torchvision",
                    "https://download.pytorch.org/whl/cpu/",
                    str(tmp_dir),
                    str(cache_dir),
                )

            # +cpu wheel without CUDA binaries passes
            for f in cache_dir.glob("*.whl"):
                f.unlink()
            (cache_dir / "torchvision-0.28.0+cpu-cp313-cp313-manylinux_2_28_x86_64.whl").write_bytes(b"")
            _verify_cpu_torch_wheel(
                "torchvision",
                "https://download.pytorch.org/whl/cpu/",
                str(tmp_dir),
                str(cache_dir),
            )

    def test_layer5_install_and_layer7_zbal_guards_present(self):
        inst = _Path("config/layers/5-ascend-cann-torch/install/install_npu_torch.sh").read_text(encoding="utf-8")
        self.assertIn("+cpu-", inst)
        self.assertIn("torchvision.ops", inst)

        zbal = _Path("config/layers/7-ascend-infer-engines/build/memfabric_zbal.sh").read_text(encoding="utf-8")
        self.assertIn('"zbal_core", "zbal_kernel", "opapi", "nnopbase"', zbal)
        self.assertIn("readelf", zbal)




class TestAuditRegressionGuards(unittest.TestCase):
    """Regression guards for Dockerfile env/arg hygiene, fail-fast staging, and thread safety."""

    def test_layer5_ld_library_path_not_overwritten_or_escaped(self):
        content = _read("dockerfiles/5-ascend-cann-torch.dockerfile")
        self.assertNotIn("\\$LD_LIBRARY_PATH", content)
        self.assertNotIn("\\$PYTHONPATH", content)
        self.assertIn("/usr/local/Ascend/driver/lib64/common/", content)
        self.assertIn("${ASCEND_TOOLKIT_HOME}/lib64:", content)
        self.assertIn("${ASCEND_TOOLKIT_HOME}/tools/aml/lib64", content)
        # Ensure LD_LIBRARY_PATH is not assigned multiple times within a single ENV block
        for block in content.split("\nENV "):
            first_stmt = block.split("\n\n")[0]
            self.assertLessEqual(
                first_stmt.count("LD_LIBRARY_PATH="),
                1,
                f"Duplicate LD_LIBRARY_PATH assignment in single ENV block: {first_stmt[:120]}",
            )

    def test_layer2_runtime_declares_python_version_and_arch_agnostic_conda_channels(self):
        content = _read("dockerfiles/2-python-runtime.dockerfile")
        runtime_part = content.split("### runtime", 1)[1]
        self.assertIn("PYTHON_VERSION=", runtime_part)
        self.assertNotIn("/linux-64", runtime_part)

    def test_layer3_declares_label_args(self):
        content = _read("dockerfiles/3-node-toolkit.dockerfile")
        self.assertIn("DEST_IMAGE=", content)
        self.assertIn("AUTHOR=", content)

    def test_layer4_uses_buildkit_bind_mount(self):
        content = _read("dockerfiles/4-nvidia-cuda-torch.dockerfile")
        self.assertIn("--mount=type=bind,source=stage/${BUILD_VERSION}/4-nvidia-cuda-torch/${TARGETARCH},target=/tmp/stage,ro", content)
        self.assertNotIn("COPY stage/${BUILD_VERSION}/4-nvidia-cuda-torch/", content)

    def test_runner_stage_fails_fast_and_respects_skip_env(self):
        import unittest.mock as mock
        from build_system.execution import runner
        from build_system.planning.image import ImageBuildPlan

        plan = ImageBuildPlan(
            target="5",
            device="a2",
            dest_image="example/test:v1",
            dockerfile="dockerfiles/5-ascend-cann-torch.dockerfile",
            docker_cmd=["docker", "buildx", "build", "--platform", "linux/amd64"],
            build_params={},
            log_filename="test.log",
        )
        ctx = mock.Mock(project_root=str(PROJECT_ROOT))

        with mock.patch.dict(os.environ, {"ASCEND_SKIP_INTERNAL_STAGE": "1"}):
            with mock.patch("build_system.stage.stage_artifacts_for_build") as mock_stage:
                runner._stage_layer_artifacts(ctx, plan)
                mock_stage.assert_not_called()

        with mock.patch.dict(os.environ, {"ASCEND_SKIP_INTERNAL_STAGE": "0"}):
            with mock.patch(
                "build_system.stage.stage_artifacts_for_build",
                side_effect=RuntimeError("boom"),
            ):
                with self.assertRaises(RuntimeError):
                    runner._stage_layer_artifacts(ctx, plan)

    def test_layer9_staging_fails_fast_when_assets_dir_missing(self):
        import tempfile
        import unittest.mock as mock
        from build_system.stage.preparer import _stage_layer9_manifest_assets

        with tempfile.TemporaryDirectory() as tmp:
            missing_assets = os.path.join(tmp, "does-not-exist")
            stage_dir = os.path.join(tmp, "stage")
            os.makedirs(stage_dir, exist_ok=True)
            with mock.patch.dict(
                os.environ,
                {"LAYER9_ASSETS_DIR": missing_assets, "ALLOW_LEGACY_LAYER9": "0"},
            ):
                with self.assertRaises(FileNotFoundError):
                    _stage_layer9_manifest_assets("a2", "amd64", stage_dir, str(PROJECT_ROOT))


class TestSingleArchNativeCiAndCnb(unittest.TestCase):
    """Verify single-arch native CI planning (push, tag suffix, dynamic builder) and CNB config."""

    def test_single_arch_push_and_tag_suffix_chain(self):
        import unittest.mock as mock
        from build_system.core.context import BuildContext
        from build_system.planning.image import create_image_build_plan

        ctx = BuildContext(str(PROJECT_ROOT))
        env = {
            "SINGLE_ARCH_PUSH": "1",
            "ARCH_TAG_SUFFIX": "1",
            "BUILDX_BUILDER": "native-single-arch-builder",
            "BUILDX_MEMORY": "none",
        }
        with mock.patch.dict(os.environ, env):
            plan1 = create_image_build_plan(ctx, "1", arch="arm64", device="a2")
            plan2 = create_image_build_plan(ctx, "2", arch="arm64", device="a2")
            plan9 = create_image_build_plan(ctx, "9", arch="arm64", device="a2")

        self.assertIn("--push", plan1.docker_cmd)
        self.assertNotIn("--load", plan1.docker_cmd)
        self.assertIn("native-single-arch-builder", plan1.docker_cmd)
        self.assertFalse(any(tok.startswith("--memory=") for tok in plan1.docker_cmd))
        self.assertTrue(plan1.dest_image.endswith("-arm64"))
        # Layer 1 upstream base stays unsuffixed; Layer 2 base chains from Layer 1 -arm64
        self.assertIn("BASE_IMAGE=swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base", plan1.docker_cmd)
        self.assertIn(f"BASE_IMAGE={plan1.dest_image}", plan2.docker_cmd)
        # Layer 9 release image carries -arm64 suffix matching publish_multiarch_manifest.sh
        self.assertIn(f"ascend-a2-ubuntu:{ctx.global_tag}-arm64", plan9.dest_image)

    def test_default_builder_omits_builder_flag(self):
        import unittest.mock as mock
        from build_system.core.context import BuildContext
        from build_system.planning.image import create_image_build_plan

        ctx = BuildContext(str(PROJECT_ROOT))
        with mock.patch.dict(os.environ, {"BUILDX_BUILDER": "default"}):
            plan = create_image_build_plan(ctx, "1", arch="amd64", device="a2")
        self.assertNotIn("--builder", plan.docker_cmd)

    def test_build_sh_has_native_single_arch_bypass_and_cnb_yml_exists(self):
        build_sh = _read("build.sh")
        self.assertIn("ensure_native_single_arch_builder", build_sh)
        self.assertIn("host_container_arch", build_sh)
        self.assertIn("SINGLE_ARCH_PUSH=1", build_sh)
        self.assertIn("ARCH_TAG_SUFFIX=1", build_sh)

        cnb_yml = _read(".cnb.yml")
        self.assertIn("cnb:arch:amd64", cnb_yml)
        self.assertIn("cnb:arch:arm64:v8", cnb_yml)
        self.assertIn("publish_multiarch_manifest.sh", cnb_yml)


    def test_classic_multi_arch_builder_plan_unchanged(self):
        import unittest.mock as mock
        from build_system.core.context import BuildContext
        from build_system.planning.image import create_image_build_plan

        ctx = BuildContext(str(PROJECT_ROOT))
        env = {
            "SINGLE_ARCH_PUSH": "0",
            "ARCH_TAG_SUFFIX": "0",
            "BUILDX_BUILDER": "multi-arch-builder",
            "BUILDX_MEMORY": "none",
        }
        with mock.patch.dict(os.environ, env):
            plan = create_image_build_plan(ctx, "9", arch=None, device="a2")

        self.assertIn("multi-arch-builder", plan.docker_cmd)
        self.assertIn("linux/amd64,linux/arm64", plan.docker_cmd)
        self.assertIn("--push", plan.docker_cmd)
        self.assertFalse(plan.dest_image.endswith("-amd64"))
        self.assertFalse(plan.dest_image.endswith("-arm64"))
        self.assertIn(f"ascend-a2-ubuntu:{ctx.global_tag}", plan.dest_image)

    def test_auto_merge_manifest_cross_path_behavior(self):
        import subprocess
        import unittest.mock as mock
        from build_system.execution import runner

        dest = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.4-amd64"
        expected_base = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.4"
        expected_arm64 = f"{expected_base}-arm64"

        # Disabled by default
        with mock.patch.dict(os.environ, {"AUTO_MERGE_MANIFEST": "0"}):
            self.assertFalse(runner.maybe_merge_multiarch_manifest(dest, "amd64"))

        # Enabled & peer arch ready -> merges via imagetools create
        with mock.patch.dict(os.environ, {"AUTO_MERGE_MANIFEST": "1"}):
            with mock.patch.object(runner, "image_has_platforms", return_value=True) as mock_has:
                with mock.patch.object(
                    subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
                ) as mock_run:
                    merged = runner.maybe_merge_multiarch_manifest(dest, "amd64")
                    self.assertTrue(merged)
                    mock_has.assert_called_once_with(expected_arm64, ["linux/arm64"])
                    mock_run.assert_called_once()
                    cmd = mock_run.call_args[0][0]
                    self.assertEqual(
                        cmd,
                        ["docker", "buildx", "imagetools", "create", "-t", expected_base, dest, expected_arm64],
                    )

        # Enabled & peer arch missing -> skips cleanly without calling imagetools create
        with mock.patch.dict(os.environ, {"AUTO_MERGE_MANIFEST": "1"}):
            with mock.patch.object(runner, "image_has_platforms", return_value=False):
                with mock.patch.object(subprocess, "run") as mock_run:
                    self.assertFalse(runner.maybe_merge_multiarch_manifest(dest, "amd64"))
                    mock_run.assert_not_called()

if __name__ == "__main__":
    unittest.main(verbosity=2)
