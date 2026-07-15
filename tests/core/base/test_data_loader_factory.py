"""DataLoaderFactory unit tests

Test core functionality of data loader factory pattern:
- Singleton pattern implementation
- Loader class registration and management
- Instance creation and caching
- Configuration management
- Thread safety
"""

import logging
import threading
import unittest
from collections.abc import Mapping
from types import SimpleNamespace
from typing import get_type_hints
from unittest.mock import Mock, patch

import pandas as pd

from zinfra.base import BaseDataLoader
from zinfra.base.factory_base import SingletonFactory
from zinfra.persistence.data_loader_factory import (
    DataLoaderFactory,
    JsonDict,
    get_data_loader_factory,
    get_loader,
    register_loader,
    resolve_data_loader_factory,
)


def _reset_data_loader_factory_singleton() -> None:
    import zinfra.persistence.data_loader_factory as factory_module

    factory_module._data_loader_factory = None


class MockDataLoader(BaseDataLoader):
    """Mock data loader for testing"""

    def __init__(self, config: dict[str, object] | None = None, **kwargs: object) -> None:
        name = kwargs.get("name")
        logger = kwargs.get("logger")
        super().__init__(
            config=config,
            name=name if isinstance(name, str) else None,
            logger=logger if isinstance(logger, logging.Logger) else None,
        )
        self.init_config = config
        self.init_kwargs = kwargs

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        """Mock data loading"""
        return pd.DataFrame({"symbol": [symbol], "price": [100.0]})

    def _initialize(self, **kwargs: object) -> None:
        """Initialize method implementation"""
        pass

    def _validate_config_impl(self) -> None:
        """Config validation implementation"""
        pass

    def _on_config_updated(self, config_updates: dict[str, object]) -> None:
        """Config update handler implementation"""
        pass

    def _perform_health_check(self) -> dict[str, object]:
        """Health check implementation"""
        return {"status": "ok"}


class AnotherMockDataLoader(BaseDataLoader):
    """Another mock data loader for testing multi-type registration"""

    def __init__(self, config: dict[str, object] | None = None, **kwargs: object) -> None:
        name = kwargs.get("name")
        logger = kwargs.get("logger")
        super().__init__(
            config=config,
            name=name if isinstance(name, str) else None,
            logger=logger if isinstance(logger, logging.Logger) else None,
        )
        self.init_config = config
        self.init_kwargs = kwargs

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        """Mock data loading"""
        return pd.DataFrame({"symbol": [symbol], "price": [200.0]})

    def _initialize(self, **kwargs: object) -> None:
        """Initialize method implementation"""
        pass

    def _validate_config_impl(self) -> None:
        """Config validation implementation"""
        pass

    def _on_config_updated(self, config_updates: dict[str, object]) -> None:
        """Config update handler implementation"""
        pass

    def _perform_health_check(self) -> dict[str, object]:
        """Health check implementation"""
        return {"status": "ok"}


class TestDataLoaderFactory(unittest.TestCase):
    """DataLoaderFactory test suite"""

    def setUp(self) -> None:
        """Test setup"""
        # Reset factory instance to ensure test isolation
        _reset_data_loader_factory_singleton()

        # Get factory instance and clear internal state
        factory = get_data_loader_factory()
        factory._loaders.clear()
        factory._loader_classes.clear()
        factory._default_configs.clear()

        # Re-register default loaders (since we cleared _loader_classes)
        factory._register_default_loaders()

    def tearDown(self) -> None:
        """Test cleanup"""
        # Get factory instance and clear internal state. Cleanup failure must not
        # leak shared state into a later test.
        factory = get_data_loader_factory()
        factory._loaders.clear()
        factory._loader_classes.clear()
        factory._default_configs.clear()

        # Reset factory instance
        _reset_data_loader_factory_singleton()

    def test_singleton_pattern(self) -> None:
        """Test singleton pattern"""
        factory1 = get_data_loader_factory()
        factory2 = get_data_loader_factory()

        # Verify same instance
        self.assertIs(factory1, factory2)
        self.assertEqual(id(factory1), id(factory2))

    def test_loader_factory_has_no_generic_factory_registry_or_cache(self) -> None:
        """Loader cache is local technical state, not a second generic factory."""
        factory = get_data_loader_factory()

        self.assertFalse(issubclass(DataLoaderFactory, SingletonFactory))
        self.assertFalse(hasattr(factory, "_registry"))
        self.assertFalse(hasattr(factory, "_instances"))

    def test_singleton_thread_safety(self) -> None:
        """Test thread safety of singleton pattern"""
        instances = []

        def create_factory() -> None:
            instances.append(get_data_loader_factory())

        # Create multiple threads to create factory instances simultaneously
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_factory)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all instances are the same
        first_instance = instances[0]
        for instance in instances[1:]:
            self.assertIs(instance, first_instance)

    def test_register_loader_class(self) -> None:
        """Test loader class registration"""
        factory = get_data_loader_factory()

        # Register loader class
        config = {"test": "config"}
        factory.register_loader_class("mock", MockDataLoader, config)

        # Verify registration success
        self.assertIn("mock", factory._loader_classes)
        self.assertEqual(factory._loader_classes["mock"], MockDataLoader)
        self.assertEqual(factory._default_configs["mock"], config)

    def test_register_loader_class_without_config(self) -> None:
        """Test loader class registration without default config"""
        factory = get_data_loader_factory()

        # Register loader without default config
        factory.register_loader_class("test", MockDataLoader)

        # Verify registration success
        self.assertIn("test", factory._loader_classes)

        # Verify default config is empty
        default_config = factory.get_default_config("test")
        self.assertEqual(default_config, {})

    def test_get_loader_new_instance(self) -> None:
        """Test getting new loader instance"""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # Get loader instance
        loader = factory.get_loader("mock")

        # Verify instance type
        self.assertIsInstance(loader, MockDataLoader)
        self.assertIsInstance(loader, BaseDataLoader)

    def test_get_loader_with_config(self) -> None:
        """Test getting loader instance with config"""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # Get instance with config
        config = {"custom": "value"}
        loader = factory.get_loader("mock", config)

        # Verify config passed
        self.assertIsNotNone(loader)
        self.assertIsInstance(loader, MockDataLoader)
        # Type assertion to ensure loader is not None and is MockDataLoader type
        assert isinstance(loader, MockDataLoader)
        self.assertEqual(loader.init_config, config)

    def test_get_loader_cached_instance(self) -> None:
        """Test getting cached loader instance"""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # First get
        loader1 = factory.get_loader("mock")

        # Second get (should return cached instance)
        loader2 = factory.get_loader("mock")

        # Verify same instance
        self.assertIs(loader1, loader2)

    def test_get_loader_force_new_instance(self) -> None:
        """Test forcing new instance creation"""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # First get
        loader1 = factory.get_loader("mock")

        # Force create new instance
        loader2 = factory.get_loader("mock", force_new=True)

        # Verify different instances
        self.assertIsNot(loader1, loader2)
        self.assertIsInstance(loader2, MockDataLoader)

    def test_get_loader_unregistered_class(self) -> None:
        """Test getting unregistered loader class"""
        factory = get_data_loader_factory()

        # Try to get unregistered loader
        loader = factory.get_loader("nonexistent")

        # Should return None
        self.assertIsNone(loader)

    def test_get_loader_with_default_config(self) -> None:
        """Test getting loader with default config"""
        factory = get_data_loader_factory()
        default_config = {"default": "value"}
        factory.register_loader_class("mock", MockDataLoader, default_config)

        # Get instance (without providing config)
        loader = factory.get_loader("mock")

        # Verify default config
        self.assertIsNotNone(loader)
        self.assertIsInstance(loader, MockDataLoader)
        # Type assertion to ensure loader is not None and is MockDataLoader type
        assert isinstance(loader, MockDataLoader)
        self.assertEqual(loader.init_config, default_config)

    def test_get_loader_config_override(self) -> None:
        """Test config override"""
        factory = get_data_loader_factory()
        default_config = {"key1": "default", "key2": "default"}
        factory.register_loader_class("mock", MockDataLoader, default_config)

        # Use partial override config
        override_config = {"key1": "override"}
        loader = factory.get_loader("mock", override_config)

        # Verify config merge
        expected_config = {"key1": "override", "key2": "default"}
        self.assertIsNotNone(loader)
        self.assertIsInstance(loader, MockDataLoader)
        # Type assertion to ensure loader is not None and is MockDataLoader type
        assert isinstance(loader, MockDataLoader)
        self.assertEqual(loader.init_config, expected_config)

    def test_list_registered_loaders(self) -> None:
        """Test getting registered loader list"""
        factory = get_data_loader_factory()
        factory.register_loader_class("test1", MockDataLoader)
        factory.register_loader_class("test2", AnotherMockDataLoader)

        available_loaders = factory.get_available_loaders()

        self.assertIn("test1", available_loaders)
        self.assertIn("test2", available_loaders)

    def test_clear_cache(self) -> None:
        """Test clearing all cache"""
        factory = get_data_loader_factory()
        factory.register_loader_class("test1", MockDataLoader)
        factory.register_loader_class("test2", AnotherMockDataLoader)

        # Create multiple loader instances
        factory.get_loader("test1")
        factory.get_loader("test2")

        # Verify instances exist
        self.assertEqual(len(factory._loaders), 2)

        # Clear all cache (by re-initialization)
        factory._loaders.clear()

        # Verify cache cleared
        self.assertEqual(len(factory._loaders), 0)

    def test_clear_cache_specific_loader(self) -> None:
        """Test clearing specific loader cache"""
        factory = get_data_loader_factory()
        factory.register_loader_class("test", MockDataLoader)

        # Create a loader instance
        loader = factory.get_loader("test")
        self.assertIsNotNone(loader)

        # Verify instance exists
        self.assertIn("test", factory._loaders)

        # Force create new instance (equivalent to clearing cache)
        new_loader = factory.get_loader("test", force_new=True)

        # Verify new instance
        self.assertIsNot(loader, new_loader)

    def test_get_data_loader_factory_global_function(self) -> None:
        """Test global factory get function"""
        factory1 = get_data_loader_factory()
        factory2 = get_data_loader_factory()

        # Verify same instance returned
        self.assertIs(factory1, factory2)
        self.assertIsInstance(factory1, DataLoaderFactory)

    def test_resolve_data_loader_factory_prefers_explicit_factory(self) -> None:
        """Resolver uses explicit injection before owner/global fallback."""
        explicit_factory = Mock()
        owner_factory = Mock()
        owner = SimpleNamespace(data_loader_factory=owner_factory)

        resolved = resolve_data_loader_factory(explicit_factory, owner=owner)

        self.assertIs(resolved, explicit_factory)

    def test_resolve_data_loader_factory_uses_owner_public_factory(self) -> None:
        """Resolver can read owner-level public injection."""
        owner_factory = Mock()
        owner = SimpleNamespace(data_loader_factory=owner_factory)

        resolved = resolve_data_loader_factory(owner=owner)

        self.assertIs(resolved, owner_factory)

    def test_resolve_data_loader_factory_uses_owner_private_factory(self) -> None:
        """Resolver can read legacy private owner injection."""
        owner_factory = Mock()
        owner = SimpleNamespace(_data_loader_factory=owner_factory)

        resolved = resolve_data_loader_factory(owner=owner)

        self.assertIs(resolved, owner_factory)

    def test_resolve_data_loader_factory_falls_back_to_global_factory(self) -> None:
        """Resolver keeps legacy singleton behavior when no injection exists."""
        resolved = resolve_data_loader_factory()

        self.assertIs(resolved, get_data_loader_factory())

    def test_get_loader_global_function(self) -> None:
        """Test global loader get function"""
        # First register loader
        register_loader("mock", MockDataLoader)

        # Get loader using factory
        factory = get_data_loader_factory()
        loader = factory.get_loader("mock")

        # Verify instance type
        self.assertIsInstance(loader, MockDataLoader)

    def test_register_loader_global_function(self) -> None:
        """Test global loader registration function"""
        config = {"global": "config"}

        # Register using global function
        register_loader("mock", MockDataLoader, config)

        # Verify registration success
        factory = get_data_loader_factory()
        self.assertIn("mock", factory._loader_classes)
        self.assertEqual(factory._default_configs["mock"], config)

    def test_data_loader_factory_annotations_do_not_regress(self) -> None:
        """Factory config/readout surfaces stay JSON-like instead of open types."""
        register_hints = get_type_hints(DataLoaderFactory.register_loader_class)
        get_loader_hints = get_type_hints(DataLoaderFactory.get_loader)
        stats_hints = get_type_hints(DataLoaderFactory.get_loader_stats)
        set_config_hints = get_type_hints(DataLoaderFactory.set_default_config)
        get_config_hints = get_type_hints(DataLoaderFactory.get_default_config)
        global_get_loader_hints = get_type_hints(get_loader)
        global_register_hints = get_type_hints(register_loader)

        self.assertEqual(register_hints["default_config"], Mapping[str, object] | None)
        self.assertEqual(get_loader_hints["config"], Mapping[str, object] | None)
        self.assertEqual(stats_hints["return"], JsonDict)
        self.assertEqual(set_config_hints["config"], Mapping[str, object])
        self.assertEqual(get_config_hints["return"], JsonDict)
        self.assertEqual(global_get_loader_hints["config"], Mapping[str, object] | None)
        self.assertEqual(global_register_hints["default_config"], Mapping[str, object] | None)

        factory = get_data_loader_factory()
        config: dict[str, object] = {"nested": {"enabled": True}}
        factory.set_default_config("mock", config)
        config["changed"] = True

        self.assertEqual(factory.get_default_config("mock"), {"nested": {"enabled": True}})

    def test_thread_safety_of_loader_creation(self) -> None:
        """Test thread safety of loader creation"""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        loaders: list[BaseDataLoader | None] = []

        def create_loader() -> None:
            loader = factory.get_loader("mock")
            loaders.append(loader)

        # Create multiple threads to create loaders simultaneously
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_loader)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all loaders are same instance (caching mechanism)
        first_loader = loaders[0]
        for loader in loaders[1:]:
            self.assertIs(loader, first_loader)

    def test_error_handling_in_loader_creation(self) -> None:
        """Test error handling in loader creation"""
        factory = get_data_loader_factory()

        # Register a loader class that throws exception
        class FailingLoader(BaseDataLoader):
            """Loader that fails during creation"""

            def __init__(self, config: dict[str, object] | None = None) -> None:
                super().__init__(config=config or {})
                raise ValueError("Creation failed")

            def _load_from_source(
                self,
                symbol: str,
                start_date: str | None = None,
                end_date: str | None = None,
                **kwargs: object,
            ) -> pd.DataFrame:
                """Mock data loading"""
                return pd.DataFrame()

            def _get_default_config(self) -> dict[str, object]:
                """Get default config"""
                return {}

            def _initialize(self, **kwargs: object) -> None:
                """Execute subclass-specific initialization"""
                pass

            def _validate_config_impl(self) -> None:
                """Specific implementation of config validation"""
                pass

            def _on_config_updated(self, config_updates: dict[str, object]) -> None:
                """Config update callback"""
                pass

            def _perform_health_check(self) -> dict[str, object]:
                """Execute subclass-specific health check"""
                return {"status": "ok"}

        factory.register_loader_class("failing", FailingLoader)

        # Try to create loader (should handle exception)
        loader = factory.get_loader("failing")

        # Should return None or handle exception
        self.assertIsNone(loader)

    @patch("logging.getLogger")
    def test_logging_functionality(self, mock_get_logger: Mock) -> None:
        """Test logging functionality"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        # Create new factory instance to trigger getLogger call in __init__
        factory = DataLoaderFactory()

        # Verify logger was created
        mock_get_logger.assert_called_with("DataLoaderFactory")

        # Execute some operations (should produce logs)
        factory.register_loader_class("mock", MockDataLoader)
        factory.get_loader("mock")

        # Verify log methods were called
        self.assertTrue(mock_logger.info.called or mock_logger.debug.called)


if __name__ == "__main__":
    unittest.main()
