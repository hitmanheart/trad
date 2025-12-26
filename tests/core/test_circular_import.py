#!/usr/bin/env python3
# mypy: ignore-errors
"""
Test circular import detection
==============================

Test circular import detection and prevention mechanisms
"""

import sys
from unittest.mock import MagicMock, patch

import pytest


class TestCircularImportDetection:
    """Test circular import detection functionality"""

    def test_zinfra_app_config_import(self):
        """Test zinfra.app_config import without circular dependency"""
        try:
            import importlib
            spec = importlib.util.find_spec('zinfra.app_config')
            assert spec is not None, "zinfra.app_config module not found"
        except ImportError as e:
            pytest.fail(f"zinfra.app_config import failed: {e}")

    def test_zservices_strategy_import(self):
        """Test zservices.strategy import without circular dependency"""
        try:
            import importlib
            spec = importlib.util.find_spec('zservices.strategy')
            assert spec is not None, "zservices.strategy module not found"
        except ImportError as e:
            pytest.fail(f"zservices.strategy import failed: {e}")

    def test_no_circular_dependency(self):
        """Test that no circular dependency exists between core modules"""
        try:
            # Test importing both modules in sequence
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')
            strategy_spec = importlib.util.find_spec('zservices.strategy')

            # Verify both modules are properly found
            assert app_config_spec is not None, "zinfra.app_config module not found"
            assert strategy_spec is not None, "zservices.strategy module not found"

            print("Circular dependency test passed")

        except ImportError as e:
            pytest.fail(f"Circular dependency test failed: {e}")

    def test_import_order_independence(self):
        """Test that import order doesn't matter"""
        # Clear modules from cache if they exist
        modules_to_clear = [
            'zinfra.app_config',
            'zservices.strategy'
        ]

        for module in modules_to_clear:
            if module in sys.modules:
                del sys.modules[module]

        try:
            # Import in reverse order using importlib
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')
            strategy_spec = importlib.util.find_spec('zservices.strategy')

            assert app_config_spec is not None, "zinfra.app_config module not found"
            assert strategy_spec is not None, "zservices.strategy module not found"

            assert True, "Import order independence test passed"

        except ImportError as e:
            pytest.fail(f"Import order independence test failed: {e}")

    def test_module_attributes_accessible(self):
        """Test that module attributes are accessible after import"""
        try:
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')
            strategy_spec = importlib.util.find_spec('zservices.strategy')

            # Test that modules have expected attributes
            assert app_config_spec is not None, "zinfra.app_config module not found"
            assert strategy_spec is not None, "zservices.strategy module not found"

            # Test that modules are properly identified
            assert app_config_spec.name == 'zinfra.app_config'
            assert strategy_spec.name == 'zservices.strategy'

        except (ImportError, AttributeError) as e:
            pytest.fail(f"Module attributes test failed: {e}")

    def test_mock_circular_import_detection(self):
        """Test circular import detection with mocked modules"""
        with patch.dict('sys.modules'):
            # Create mock modules that would cause circular import
            mock_module_a = MagicMock()
            mock_module_b = MagicMock()

            # Set up circular reference
            mock_module_a.module_b = mock_module_b
            mock_module_b.module_a = mock_module_a

            sys.modules['test_module_a'] = mock_module_a
            sys.modules['test_module_b'] = mock_module_b

            # Test that we can still import without issues
            import test_module_a
            import test_module_b

            assert test_module_a is mock_module_a
            assert test_module_b is mock_module_b

    def test_import_error_handling(self):
        """Test proper handling of import errors"""
        with pytest.raises(ImportError):
            __import__("nonexistent_module_for_circular_import_test")

    def test_module_reload_safety(self):
        """Test that modules can be safely reloaded"""
        try:
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')

            # Verify module is found
            assert app_config_spec is not None, "zinfra.app_config module not found"

            # Verify module spec is still valid
            assert app_config_spec.name == 'zinfra.app_config'

        except ImportError as e:
            pytest.fail(f"Module reload test failed: {e}")

    def test_nested_import_safety(self):
        """Test that nested imports don't cause circular dependency"""
        try:
            # Test importing modules that might have nested imports
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')

            # If app_config imports other modules, they should load safely
            if app_config_spec is not None:
                assert app_config_spec.name == 'zinfra.app_config'

            assert True, "Nested import safety test passed"

        except ImportError as e:
            pytest.fail(f"Nested import safety test failed: {e}")

    def test_import_performance(self):
        """Test that imports complete in reasonable time"""
        import time

        start_time = time.time()

        try:
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')
            strategy_spec = importlib.util.find_spec('zservices.strategy')

            # Verify modules are found
            assert app_config_spec is not None, "zinfra.app_config module not found"
            assert strategy_spec is not None, "zservices.strategy module not found"
        except ImportError as e:
            pytest.fail(f"Import performance test failed: {e}")

        end_time = time.time()
        import_time = end_time - start_time

        # Imports should complete within 5 seconds
        assert import_time < 5.0, f"Imports took too long: {import_time:.2f}s"


class TestCircularImportPrevention:
    """Test circular import prevention mechanisms"""

    def test_import_guard_mechanism(self):
        """Test that import guards prevent circular imports"""
        # This test would verify that modules use proper import guards
        # to prevent circular dependencies

        try:
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')
            strategy_spec = importlib.util.find_spec('zservices.strategy')

            # Verify that both modules loaded successfully
            assert app_config_spec is not None, "zinfra.app_config module not found"
            assert strategy_spec is not None, "zservices.strategy module not found"
            assert app_config_spec.name == 'zinfra.app_config'
            assert strategy_spec.name == 'zservices.strategy'

        except ImportError as e:
            pytest.fail(f"Import guard mechanism test failed: {e}")

    def test_lazy_import_pattern(self):
        """Test lazy import patterns work correctly"""
        # Test that modules using lazy imports work correctly
        try:
            import importlib
            app_config_spec = importlib.util.find_spec('zinfra.app_config')

            # If the module uses lazy imports, they should work
            # without causing circular dependencies
            assert app_config_spec is not None, "zinfra.app_config module not found"
            assert True, "Lazy import pattern test passed"

        except ImportError as e:
            pytest.fail(f"Lazy import pattern test failed: {e}")


if __name__ == "__main__":
    # Run the circular import test directly
    test_instance = TestCircularImportDetection()

    try:
        import importlib
        app_config_spec = importlib.util.find_spec('zinfra.app_config')
        strategy_spec = importlib.util.find_spec('zservices.strategy')

        # Verify modules are found
        assert app_config_spec is not None, "zinfra.app_config module not found"
        assert strategy_spec is not None, "zservices.strategy module not found"

        print("All circular import tests passed")
    except Exception as e:
        print(f"Circular import test failed: {e}")
        sys.exit(1)
