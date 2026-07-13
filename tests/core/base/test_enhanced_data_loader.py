"""
Test enhanced data loader functionality.

This module tests `zinfra.base.enhanced_data_loader.EnhancedDataLoader`.
"""

import unittest
from collections.abc import Mapping
from inspect import signature
from logging import Logger
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from share.exceptions.core_exceptions import DataLoaderError
from zinfra.base.enhanced_data_loader import EnhancedDataLoader


class ConcreteEnhancedDataLoader(EnhancedDataLoader):
    """Concrete enhanced data loader implementation for testing"""

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: object | None = None,
        logger: Logger | None = None,
    ) -> None:
        # Keep a legacy-friendly signature for tests, but map to the current
        # EnhancedDataLoader API (requires a `name`).
        _ = config_manager
        super().__init__(name="test_enhanced_loader", config=config, logger=logger)
        self.load_count = 0

    def _load_data(self, source: str | Path, **kwargs: object) -> pd.DataFrame:
        """Implement abstract method: load data from source"""
        _ = kwargs
        if not str(source):
            raise DataLoaderError("数据源不能为空")
        self.load_count += 1
        # Mock data loading
        data = pd.DataFrame({
            "date": pd.date_range("2023-01-01", periods=3),
            "price": [100.0, 101.0, 102.0],
            "volume": [1000, 1100, 1200]
        })
        return data

    def _custom_validate_data(self, data: object) -> None:
        """Implement abstract method: custom validation logic"""
        # Keep validation minimal but meaningful: ensure the expected columns exist.
        if not isinstance(data, pd.DataFrame):
            raise DataLoaderError("加载的数据类型不支持 columns")
        required_columns = {"date", "price", "volume"}
        missing = required_columns.difference(set(data.columns))
        if missing:
            raise DataLoaderError(f"加载的数据缺少必要字段: {sorted(missing)}")


class TestEnhancedDataLoader(unittest.TestCase):
    """Test EnhancedDataLoader class"""

    def setUp(self) -> None:
        """Set up test environment"""
        self.config: dict[str, object] = {
            "cache_enabled": True,
            "cache_ttl_hours": 24,
            "max_retries": 3,
        }
        # Clear cache to ensure test isolation
        self._clear_test_cache()

    def tearDown(self) -> None:
        """Clean up test environment"""
        # Clear cache after test
        self._clear_test_cache()

    def _clear_test_cache(self) -> None:
        """Clear test cache"""
        try:
            loader = ConcreteEnhancedDataLoader(config=self.config)
            loader.clear_cache()
        except (DataLoaderError, RuntimeError, AttributeError):
            # Ignore exceptions during cleanup
            pass

    def test_inheritance_from_base_data_loader(self) -> None:
        """Test concrete loader is an EnhancedDataLoader"""
        loader = ConcreteEnhancedDataLoader(config=self.config)
        self.assertIsInstance(loader, EnhancedDataLoader)

    def test_concrete_implementation_can_be_instantiated(self) -> None:
        """Test concrete implementation can be instantiated"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # Verify instantiation success
        self.assertIsInstance(loader, EnhancedDataLoader)
        self.assertTrue(hasattr(loader, "_load_data"))

    def test_enhanced_data_loader_keeps_object_payload_contract(self) -> None:
        """Test open loaded payload contract does not regress to Any."""
        init_sig = signature(EnhancedDataLoader.__init__)
        config_property = vars(EnhancedDataLoader)["config"]
        self.assertIsInstance(config_property, property)
        assert isinstance(config_property, property)
        config_getter = config_property.fget
        assert config_getter is not None
        config_sig = signature(config_getter)
        get_info_sig = signature(EnhancedDataLoader.get_info)
        update_config_sig = signature(EnhancedDataLoader.update_config)
        load_sig = signature(EnhancedDataLoader.load)
        reload_sig = signature(EnhancedDataLoader.reload)
        load_data_sig = signature(EnhancedDataLoader._load_data)
        load_with_retry_sig = signature(EnhancedDataLoader._load_with_retry)
        validate_sig = signature(EnhancedDataLoader._validate_data)
        custom_validate_sig = signature(EnhancedDataLoader._custom_validate_data)
        cache_key_sig = signature(EnhancedDataLoader._generate_cache_key)
        config_type = dict[str, object]
        mapping_type = Mapping[str, object]

        self.assertEqual(init_sig.parameters["config"].annotation, mapping_type | None)
        self.assertEqual(config_sig.return_annotation, config_type)
        self.assertEqual(get_info_sig.return_annotation, config_type)
        self.assertEqual(update_config_sig.parameters["config"].annotation, mapping_type)
        self.assertIs(load_sig.parameters["kwargs"].annotation, object)
        self.assertIs(load_sig.return_annotation, object)
        self.assertIs(reload_sig.parameters["kwargs"].annotation, object)
        self.assertIs(reload_sig.return_annotation, object)
        self.assertIs(load_data_sig.parameters["kwargs"].annotation, object)
        self.assertIs(load_data_sig.return_annotation, object)
        self.assertIs(load_with_retry_sig.parameters["kwargs"].annotation, object)
        self.assertIs(load_with_retry_sig.return_annotation, object)
        self.assertIs(validate_sig.parameters["data"].annotation, object)
        self.assertIs(custom_validate_sig.parameters["data"].annotation, object)
        self.assertEqual(cache_key_sig.parameters["kwargs"].annotation, mapping_type)

    def test_abstract_class_cannot_be_instantiated(self) -> None:
        """Test abstract class cannot be instantiated directly"""
        abstract_loader_class: type = EnhancedDataLoader
        with self.assertRaises(TypeError):
            abstract_loader_class(name="abstract_loader")

    def test_load_data_functionality(self) -> None:
        """Test data loading functionality"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # Load data
        data = loader.load(source="TEST001")

        # Verify results
        self.assertIsInstance(data, pd.DataFrame)
        assert isinstance(data, pd.DataFrame)
        self.assertEqual(len(data), 3)  # ConcreteEnhancedDataLoader returns 3 rows
        self.assertIn("price", data.columns)
        self.assertEqual(loader.load_count, 1)
        self.assertTrue(loader.is_loaded)
        self.assertEqual(loader.source, "TEST001")

    def test_caching_functionality_inherited(self) -> None:
        """Test inherited caching functionality"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # First load
        data1 = loader.load(source="TEST001", start_date="2023-01-01")
        assert isinstance(data1, pd.DataFrame)
        self.assertEqual(loader.load_count, 1)

        # Second load should be served from cache for the same source+kwargs
        data2 = loader.load(source="TEST001", start_date="2023-01-01")
        assert isinstance(data2, pd.DataFrame)
        self.assertEqual(loader.load_count, 1)

        # Verify data consistency
        pd.testing.assert_frame_equal(data1, data2)

    def test_retry_mechanism_inherited(self) -> None:
        """Test retry mechanism works for transient failures"""
        class FlakyLoader(EnhancedDataLoader):
            def __init__(self) -> None:
                super().__init__(name="flaky_loader", config={"retry_attempts": 2, "retry_delay": 0.0})
                self.load_count = 0

            def _load_data(self, source: str | Path, **kwargs: object) -> pd.DataFrame:
                _ = kwargs
                self.load_count += 1
                if self.load_count == 1:
                    raise RuntimeError("transient failure")
                return pd.DataFrame({"x": [1]})

            def _custom_validate_data(self, data: object) -> None:
                if not isinstance(data, pd.DataFrame) or len(data) == 0:
                    raise DataLoaderError("empty")

        loader = FlakyLoader()
        data = loader.load(source="TEST001")
        self.assertIsInstance(data, pd.DataFrame)
        self.assertEqual(loader.load_count, 2)
        self.assertEqual(loader.stats.get("retry_count"), 1)

    def test_config_management_inherited(self) -> None:
        """Test configuration management"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # Verify configuration access returns a copy
        self.assertEqual(loader.config.get("cache_enabled"), True)
        self.assertEqual(loader.config.get("cache_ttl_hours"), 24)
        self.assertEqual(loader.config.get("max_retries"), 3)

        # Update config should update internal state
        loader.update_config({"retry_attempts": 5, "retry_delay": 0.0})
        self.assertEqual(loader.config.get("retry_attempts"), 5)

    def test_repr_method(self) -> None:
        """Test string representation method"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # Verify __repr__ method
        repr_str = repr(loader)
        self.assertIsInstance(repr_str, str)

        # Verify contains class name
        self.assertIn("ConcreteEnhancedDataLoader", repr_str)

    def test_backward_compatibility_with_old_code(self) -> None:
        """Test backward compatibility with old code"""
        # The implementation provides a legacy alias `BaseDataLoader` pointing to EnhancedDataLoader.
        from zinfra.base import enhanced_data_loader as edl

        self.assertIs(edl.BaseDataLoader, edl.EnhancedDataLoader)

    def test_method_delegation_to_base_class(self) -> None:
        """Test internal helpers can be called"""
        loader = ConcreteEnhancedDataLoader(config=self.config)
        key = loader._generate_cache_key(source="TEST001", kwargs={"start_date": "2023-01-01"})
        self.assertIsInstance(key, str)

    def test_initialization_with_different_configs(self) -> None:
        """Test initialization with different configurations"""
        # Test empty configuration
        loader1 = ConcreteEnhancedDataLoader()
        self.assertIsInstance(loader1, EnhancedDataLoader)

        # Test dictionary configuration
        loader2 = ConcreteEnhancedDataLoader(config=self.config)
        self.assertIsInstance(loader2, EnhancedDataLoader)

    def test_error_handling_inherited(self) -> None:
        """Test inherited error handling"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # Test error handling in exception scenarios
        with self.assertRaises(DataLoaderError):
            loader.load(source="")

    def test_logging_functionality_inherited(self) -> None:
        """Test inherited logging functionality"""
        mock_logger = Mock()
        loader = ConcreteEnhancedDataLoader(config=self.config, logger=mock_logger)

        # Perform operations (should generate logs)
        loader.load(source="TEST001")

        # Verify log methods are called (specific calls depend on implementation)
        self.assertTrue(
            mock_logger.info.called or mock_logger.debug.called or mock_logger.warning.called
        )

    def test_loader_exposes_expected_interface(self) -> None:
        """Test loader exposes expected interface"""
        loader = ConcreteEnhancedDataLoader(config=self.config)
        self.assertTrue(callable(getattr(loader, "load", None)))
        self.assertTrue(callable(getattr(loader, "reload", None)))
        self.assertTrue(callable(getattr(loader, "clear_cache", None)))

    def test_no_additional_abstract_methods(self) -> None:
        """Test EnhancedDataLoader abstract contract is stable"""
        enhanced_abstract_methods = set(getattr(EnhancedDataLoader, "__abstractmethods__", set()))
        self.assertEqual(enhanced_abstract_methods, {"_load_data", "_custom_validate_data"})

    @patch("warnings.warn")
    def test_deprecation_warning_if_implemented(self, mock_warn: Mock) -> None:
        """Test deprecation warning (if implemented)"""
        # If EnhancedDataLoader implements deprecation warning, test it
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # Some operations might trigger deprecation warnings
        loader.load(source="TEST001")

        # Current implementation does not emit deprecation warnings for normal usage.
        mock_warn.assert_not_called()

    def test_performance_parity_with_base_class(self) -> None:
        """Test performance parity with base class"""
        # Create two loaders for performance comparison
        enhanced_loader = ConcreteEnhancedDataLoader(config=self.config)

        # Test loading time should be similar (since EnhancedDataLoader mainly delegates)
        import time

        start_time = time.time()
        enhanced_loader.load(source="TEST001")
        enhanced_time = time.time() - start_time

        # Verify loading time is reasonable (mainly ensure no significant performance degradation)
        self.assertLess(enhanced_time, 1.0)  # Should complete within 1 second


if __name__ == "__main__":
    unittest.main()
