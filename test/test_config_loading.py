#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Domain-specific test entry point.

This file is a thin runner that delegates to test_build_script.TestBuildScript.
Tests are organized by domain for easier navigation. Run the full suite via:
    python test/test_build_script.py
"""
import os
import sys
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from test.test_build_script import TestBuildScript

# TODO: Extract tests from TestBuildScript into this file directly.
# For now, run the full suite from test_build_script.py.

if __name__ == "__main__":
    unittest.main(module="test.test_build_script")
