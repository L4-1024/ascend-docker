#!/usr/bin/env python3
"""Regression tests for in-container Ascend smoke checks."""

import os
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from smoke_tests import ascend_container_smoke as smoke


class TestContainerSmoke(unittest.TestCase):
    def test_default_checks_cover_core_container_readiness(self):
        checks = smoke.parse_checks("default", skip_device=False)

        self.assertEqual(checks, ["cann", "npu-smi", "torch-npu", "vllm-import"])

    def test_all_checks_stay_lightweight(self):
        checks = smoke.parse_checks("all", skip_device=False)

        self.assertEqual(checks, ["cann", "npu-smi", "torch-npu", "vllm-import", "torch-npu-device"])

    def test_skip_device_removes_device_visibility_checks(self):
        checks = smoke.parse_checks("all", skip_device=True)

        self.assertNotIn("npu-smi", checks)
        self.assertNotIn("torch-npu-device", checks)
        self.assertIn("cann", checks)
        self.assertIn("vllm-import", checks)

    def test_python_json_ignores_import_warnings_before_json(self):
        parser = smoke.build_parser()
        args = parser.parse_args([])
        output = "\n".join(
            [
                "/opt/mamba/envs/ascend-infer/lib/python3.13/site-packages/torch_npu/foo.py:1: SyntaxWarning: invalid escape sequence",
                "  pattern = '\\d+'",
                '{"torch": "2.10.0+cpu", "torch_npu": "2.11.0rc3"}',
            ]
        )

        with patch("smoke_tests.ascend_container_smoke.require_command_success", return_value=output) as command:
            details = smoke.python_json(args, "print('unused')", timeout=1)

        command.assert_called_once_with([args.python, "-c", "print('unused')"], timeout=1, compact=False)
        self.assertEqual(details, '{"torch": "2.10.0+cpu", "torch_npu": "2.11.0rc3"}')

    def test_packaged_only_in_latest_release_image(self):
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "10-ascend-latest.dockerfile"), encoding="utf-8") as f:
            latest_content = f.read()
        with open(os.path.join(_PROJECT_ROOT, "dockerfiles", "9-ascend-infer.dockerfile"), encoding="utf-8") as f:
            infer_content = f.read()

        self.assertIn("COPY smoke_tests/ascend_container_smoke.py /opt/ascend-smoke/", latest_content)
        self.assertIn("COPY smoke_tests/ascend-container-smoke /usr/local/bin/ascend-container-smoke", latest_content)
        self.assertIn("chmod 755 /usr/local/bin/ascend-container-smoke", latest_content)
        self.assertNotIn("ascend-container-smoke", infer_content)

    def test_wrapper_defaults_to_ascend_infer_environment(self):
        with open(os.path.join(_PROJECT_ROOT, "smoke_tests", "ascend-container-smoke"), encoding="utf-8") as f:
            content = f.read()

        self.assertIn('env_name="${ASCEND_SMOKE_ENV:-ascend-infer}"', content)
        self.assertIn("mamba run -n", content)

    def test_main_returns_nonzero_when_a_check_fails(self):
        with patch.dict(smoke.CHECKS, {"always-fails": lambda args: (_ for _ in ()).throw(smoke.SmokeFailure("boom"))}):
            with patch.object(smoke, "ALL_CHECKS", smoke.ALL_CHECKS + ("always-fails",)):
                with redirect_stdout(StringIO()):
                    code = smoke.main(["--checks", "always-fails", "--json"])

        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
