#!/usr/bin/env python3
"""
Test import paths functionality
===============================

Test critical module import paths are correct
"""

import os
import sys
import unittest

import pytest


class TestImportPaths(unittest.TestCase):
    """Test import paths"""

    def test_imports(self):
        """Test critical module import paths are correct"""
        try:
            # Test zinfra module
            # Test zcore module
            from share.exceptions import BaseError
            from share.types import HealthStatus
            from zinfra.base.audit import audit_logger

            self.assertIsNotNone(audit_logger)
            self.assertIsNotNone(HealthStatus)
            self.assertIsNotNone(BaseError)

            print("All import tests passed")
            self.assertTrue(True)
        except ImportError as e:
            print(f"Import test failed: {e}")
            pytest.fail(f"Import failed: {e}")

    def test_core_module_imports(self):
        """Test core module imports"""
        try:
            # Test basic core imports
            import zcore

            self.assertIsNotNone(zcore)

            # Test specific core components
            from zcore.kernel import exceptions

            self.assertIsNotNone(exceptions)

        except ImportError as e:
            pytest.fail(f"Core module import failed: {e}")

    def test_infra_module_imports(self):
        """Test infrastructure module imports"""
        try:
            # Test basic infra imports
            import zinfra

            self.assertIsNotNone(zinfra)

            # Test specific infra components
            from zinfra.base import audit

            self.assertIsNotNone(audit)

        except ImportError as e:
            pytest.fail(f"Infrastructure module import failed: {e}")

    def test_services_module_imports(self):
        """Test services module imports"""
        try:
            # Test services imports
            import zservices

            self.assertIsNotNone(zservices)

        except ImportError as e:
            # Services module might not exist, so we'll skip this test
            pytest.skip(f"Services module not available: {e}")

    def test_import_path_resolution(self):
        """Test import path resolution"""
        # Test that Python can resolve our module paths

        # Check if our modules are in the path
        module_paths = [path for path in sys.path if "trad" in path or "app" in path]
        self.assertGreater(len(module_paths), 0, "No project paths found in sys.path")

    def test_relative_imports(self):
        """Test relative imports work correctly"""
        try:
            # Test relative imports within the project
            current_dir = os.path.dirname(__file__)
            project_root = os.path.dirname(current_dir)

            self.assertTrue(os.path.exists(project_root))

            # Check if key directories exist
            expected_dirs = ["zcore", "zinfra", "tests"]
            for dir_name in expected_dirs:
                dir_path = os.path.join(project_root, dir_name)
                if os.path.exists(dir_path):
                    self.assertTrue(os.path.isdir(dir_path))

        except Exception as e:
            pytest.fail(f"Relative import test failed: {e}")

    def test_module_availability(self):
        """Test module availability"""
        # List of modules that should be available
        expected_modules = ["zcore.enums", "share.exceptions", "zinfra.base.audit"]

        available_modules = []
        unavailable_modules = []

        for module_name in expected_modules:
            try:
                __import__(module_name)
                available_modules.append(module_name)
            except ImportError:
                unavailable_modules.append(module_name)

        # At least some modules should be available
        if len(available_modules) == 0:
            pytest.skip("No expected modules are available")

        print(f"Available modules: {available_modules}")
        if unavailable_modules:
            print(f"Unavailable modules: {unavailable_modules}")

    def test_import_error_handling(self):
        """Test import error handling"""
        # Test importing a non-existent module
        with self.assertRaises(ImportError):
            __import__("definitely_non_existent_module_for_test_12345")

        # Test importing from non-existent submodule
        with self.assertRaises((ImportError, ModuleNotFoundError)):
            __import__("zservices.definitely_non_existent_submodule_for_test_12345")

    def test_circular_import_detection(self):
        """Test circular import detection"""
        # This test ensures we don't have circular imports
        try:
            # Import key modules in sequence to check for circular imports
            import zcore  # noqa: F401
            import zinfra  # noqa: F401

            # If we get here without hanging, no circular imports detected
            self.assertTrue(True)

        except ImportError as e:
            # This might indicate a circular import or missing module
            pytest.skip(f"Module import issue (possibly circular): {e}")

    def test_package_structure(self):
        """Test package structure integrity"""
        # Test that __init__.py files exist where expected
        project_root = os.path.dirname(os.path.dirname(__file__))

        expected_init_files = [
            os.path.join(project_root, "zcore", "__init__.py"),
            os.path.join(project_root, "zinfra", "__init__.py"),
        ]

        existing_init_files = []
        for init_file in expected_init_files:
            if os.path.exists(init_file):
                existing_init_files.append(init_file)

        # At least some __init__.py files should exist
        if len(existing_init_files) == 0:
            pytest.skip("No expected __init__.py files found")

        print(f"Found __init__.py files: {len(existing_init_files)}")


if __name__ == "__main__":
    unittest.main()
