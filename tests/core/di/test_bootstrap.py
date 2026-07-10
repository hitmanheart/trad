"""Bootstrap module unit tests

Test bootstrap module functionality, including container initialization and configuration."""

from unittest.mock import patch

from zinfra.di.bootstrap import bootstrap_container, get_container, reset_container
from zinfra.di.container import Container


class TestBootstrap:
    """Bootstrap module tests"""

    def setup_method(self) -> None:
        """Test setup"""
        # Reset global state
        reset_container()

    def teardown_method(self) -> None:
        """Test cleanup"""
        # Reset global state
        reset_container()

    def test_get_container(self) -> None:
        """Test get container"""
        # First time get container
        container1 = get_container()

        # Verify return type
        assert isinstance(container1, Container)

        # Second time get container
        container2 = get_container()

        # Verify it's the same instance (singleton)
        assert container1 is container2

    def test_reset_container(self) -> None:
        """Test reset container"""
        # Get original container
        original_container = get_container()

        # Reset container
        reset_container()

        # Get new container
        new_container = get_container()

        # Verify it's a different instance
        assert original_container is not new_container

    def test_bootstrap_container(self) -> None:
        """Test bootstrap container initialization"""
        # Reset container
        reset_container()

        # Bootstrap container initialization
        container = bootstrap_container()

        # Verify return type
        assert isinstance(container, Container)

        # Verify it's the same instance as get_container returns
        assert container is get_container()

    def test_initialize_services(self) -> None:
        """Test initialize services"""
        from zinfra.di.bootstrap import initialize_services

        # Initialize services
        container = initialize_services()

        # Verify return type
        assert isinstance(container, Container)

    def test_data_type_config_manager_compatibility_getter_uses_container_singleton(self) -> None:
        """兼容 getter 与 Bootstrap 字符串别名必须复用同一实例。"""
        from share.types import DataType
        from zinfra.config.data_type_config_manager import (
            DataTypeConfigManager,
            get_data_type_config_manager,
            resolve_data_type_config_manager,
        )
        from zinfra.di.service_bootstrap import ServiceBootstrap

        container = get_container()
        ServiceBootstrap(container)._register_config_services()

        resolved = resolve_data_type_config_manager()
        assert get_data_type_config_manager() is resolved
        assert container.resolve(DataTypeConfigManager) is resolved
        assert container.resolve("IDataTypeConfigManager") is resolved
        assert resolved.get_catalog_string(DataType.FUND_DATA) == "fund_data"
        assert resolved.validate_mapping_consistency()

    def test_get_initialized_container_when_not_initialized(self) -> None:
        """Test get initialized container (when not initialized)"""
        # Reset container
        reset_container()

        with patch("zinfra.di.bootstrap.initialize_services") as mock_initialize:
            mock_container = Container.get_instance()
            mock_initialize.return_value = mock_container

            from zinfra.di.bootstrap import get_initialized_container

            # Get initialized container
            container = get_initialized_container()

            # Verify initialization method was called
            mock_initialize.assert_called_once()

            # Verify return value
            assert container == mock_container

    def test_get_initialized_container_when_already_initialized(self) -> None:
        """Test get initialized container (when already initialized)"""
        with patch("zinfra.di.bootstrap.initialize_services") as mock_initialize:
            from zinfra.di.bootstrap import _container_cache, get_initialized_container

            # Set cache
            mock_container = Container.get_instance()
            _container_cache["initialized"] = mock_container

            # Get initialized container
            container = get_initialized_container()

            # Verify initialization method was not called
            mock_initialize.assert_not_called()

            # Verify return value
            assert container == mock_container

    def test_container_cache_behavior(self) -> None:
        """Test container cache behavior"""
        from zinfra.di.bootstrap import _container_cache

        # Reset cache
        _container_cache.clear()

        # Verify cache is empty
        assert "initialized" not in _container_cache

        with patch("zinfra.di.bootstrap.register_data_catalog_services"):
            from zinfra.di.bootstrap import get_initialized_container

            # Get initialized container
            container = get_initialized_container()

            # Verify cache is set
            assert "initialized" in _container_cache
            assert _container_cache["initialized"] == container
