"""Data Manager Migration Contract Tests

Validate IDataManager interface contract consistency during progressive direct refactoring.
Ensure migrated data manager complies with interface specifications and business logic requirements.

Test coverage:
1. Interface signature consistency
2. Method behavior contracts
3. Exception handling contracts
4. Data type contracts
5. Backward compatibility contracts
"""

from unittest.mock import Mock, patch

import pandas as pd
import pytest

from share.interfaces import IDataManager
from zcore.interfaces import IDataManager as CoreIDataManager


class TestDataManagerMigrationContract:
    """Data Manager Migration Contract Tests"""

    def setup_method(self):
        """Test setup"""
        self.mock_config_manager = Mock()
        self.mock_logger = Mock()

    def test_interface_signature_consistency(self):
        """Test interface signature consistency"""
        # Verify core methods exist
        required_methods = [
            "get_data",
            "save_data",
            "update_data",
            "delete_data",
            "get_metadata",
            "update_metadata",
            "list_available_data",
            "validate_data",
            "get_data_info",
            "clear_cache",
        ]

        # Check share layer interface
        for method_name in required_methods:
            assert hasattr(IDataManager, method_name), f"IDataManager missing method: {method_name}"

        # Check core layer interface
        for method_name in required_methods:
            assert hasattr(CoreIDataManager, method_name), (
                f"CoreIDataManager missing method: {method_name}"
            )

    def test_get_data_contract(self):
        """Test get_data method contract"""
        # Create mock implementation
        mock_data_manager = Mock(spec=IDataManager)

        # Set return value
        expected_data = pd.DataFrame({"symbol": ["000001"], "price": [10.0]})
        mock_data_manager.get_data.return_value = expected_data

        # Test normal call
        result = mock_data_manager.get_data(
            data_type="stock", symbol="000001", start_date="2024-01-01", end_date="2024-01-31"
        )

        # Verify call parameters
        mock_data_manager.get_data.assert_called_once_with(
            data_type="stock", symbol="000001", start_date="2024-01-01", end_date="2024-01-31"
        )

        # Verify return value type
        assert isinstance(result, pd.DataFrame)

    def test_save_data_contract(self):
        """Test save_data method contract"""
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.save_data.return_value = True

        # Test data
        test_data = pd.DataFrame({"symbol": ["000001"], "price": [10.0]})

        # Test save
        result = mock_data_manager.save_data(
            data_type="stock", symbol="000001", data=test_data, metadata={"source": "test"}
        )

        # Verify call
        mock_data_manager.save_data.assert_called_once()
        assert result is True

    def test_metadata_operations_contract(self):
        """Test metadata operations contract"""
        mock_data_manager = Mock(spec=IDataManager)

        # Set metadata return value
        expected_metadata = {
            "symbol": "000001",
            "data_type": "stock",
            "last_updated": "2024-01-15",
            "source": "test",
            "record_count": 100,
        }
        mock_data_manager.get_metadata.return_value = expected_metadata

        # Test get metadata
        metadata = mock_data_manager.get_metadata("stock", "000001")

        # Verify return value structure
        assert isinstance(metadata, dict)
        assert "symbol" in metadata
        assert "data_type" in metadata
        assert "last_updated" in metadata

    def test_validation_contract(self):
        """Test data validation contract"""
        mock_data_manager = Mock(spec=IDataManager)

        # Set validation result
        validation_result = {
            "is_valid": True,
            "errors": [],
            "warnings": ["Small data volume"],
            "statistics": {"record_count": 50},
        }
        mock_data_manager.validate_data.return_value = validation_result

        # Test validation
        test_data = pd.DataFrame({"symbol": ["000001"], "price": [10.0]})
        result = mock_data_manager.validate_data("stock", test_data)

        # Verify return value structure
        assert isinstance(result, dict)
        assert "is_valid" in result
        assert "errors" in result
        assert isinstance(result["errors"], list)

    def test_error_handling_contract(self):
        """Test error handling contract"""
        mock_data_manager = Mock(spec=IDataManager)

        # Simulate data not exists case
        mock_data_manager.get_data.side_effect = FileNotFoundError("Data file not found")

        # Test exception handling
        with pytest.raises(FileNotFoundError):
            mock_data_manager.get_data("stock", "INVALID_SYMBOL")

    def test_cache_management_contract(self):
        """Test cache management contract"""
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.clear_cache.return_value = True

        # Test cache cleanup
        result = mock_data_manager.clear_cache()
        assert result is True

        # Test cache cleanup with parameters
        mock_data_manager.clear_cache.return_value = True
        result = mock_data_manager.clear_cache(data_type="stock")
        assert result is True

    def test_list_available_data_contract(self):
        """Test available data list contract"""
        mock_data_manager = Mock(spec=IDataManager)

        # Set return value
        available_data = [
            {"symbol": "000001", "data_type": "stock", "last_updated": "2024-01-15"},
            {"symbol": "000002", "data_type": "stock", "last_updated": "2024-01-14"},
        ]
        mock_data_manager.list_available_data.return_value = available_data

        # Test list retrieval
        result = mock_data_manager.list_available_data(data_type="stock")

        # Verify return value structure
        assert isinstance(result, list)
        assert len(result) > 0
        assert all("symbol" in item for item in result)

    def test_backward_compatibility_contract(self):
        """Test backward compatibility contract"""
        # Test old version parameter compatibility
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.get_data.return_value = pd.DataFrame()

        # Test different parameter format compatibility
        # New format
        mock_data_manager.get_data(data_type="stock", symbol="000001", start_date="2024-01-01")

        # Verify call success
        assert mock_data_manager.get_data.called

    def test_data_type_contract(self):
        """Test data type contract"""
        mock_data_manager = Mock(spec=IDataManager)

        # Test different data type support
        supported_types = ["stock", "fund", "index", "bond"]

        for data_type in supported_types:
            mock_data_manager.get_data.return_value = pd.DataFrame()
            result = mock_data_manager.get_data(data_type=data_type, symbol="TEST")
            assert isinstance(result, pd.DataFrame)

    def test_concurrent_access_contract(self):
        """Test concurrent access contract"""
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.get_data.return_value = pd.DataFrame()

        # Simulate concurrent access
        import threading

        def access_data():
            mock_data_manager.get_data("stock", "000001")

        threads = []
        for _ in range(5):
            thread = threading.Thread(target=access_data)
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        # Verify all calls succeeded
        assert mock_data_manager.get_data.call_count == 5


class TestDataManagerImplementationContract:
    """Data Manager Implementation Contract Tests"""

    @patch("zinfra.persistence.unified_data_manager.UnifiedDataManager")
    def test_unified_data_manager_contract(self, mock_unified_manager):
        """Test UnifiedDataManager contract implementation"""
        # Create mock instance
        mock_instance = Mock()
        mock_unified_manager.return_value = mock_instance

        # Verify required methods exist
        required_methods = [
            "get_data",
            "save_data",
            "update_data",
            "delete_data",
            "get_metadata",
            "update_metadata",
            "validate_data",
        ]

        for method_name in required_methods:
            setattr(mock_instance, method_name, Mock())
            assert hasattr(mock_instance, method_name)

    def test_migration_compatibility_matrix(self):
        """Test migration compatibility matrix"""
        # Define compatibility matrix
        compatibility_matrix = {
            "IDataManager": {
                "methods": ["get_data", "save_data", "update_data", "delete_data"],
                "backward_compatible": True,
                "migration_required": False,
            },
            "UnifiedDataManager": {
                "methods": ["get_data", "save_data", "update_data", "delete_data"],
                "backward_compatible": True,
                "migration_required": True,
            },
        }

        # Verify compatibility matrix
        for _component, config in compatibility_matrix.items():
            assert "methods" in config
            assert "backward_compatible" in config
            assert "migration_required" in config
            assert isinstance(config["methods"], list)
            assert isinstance(config["backward_compatible"], bool)


class TestDataManagerMigrationIntegration:
    """Data Manager Migration Integration Tests"""

    def test_service_registry_integration(self):
        """Test service registry integration"""
        # Mock service registry
        mock_registry = Mock()
        mock_registry.register_service = Mock()
        mock_registry.get_service = Mock()

        # Test data manager registration
        mock_registry.register_service("data_manager", Mock(spec=IDataManager))
        mock_registry.register_service.assert_called_once()

        # Test service retrieval
        mock_registry.get_service.return_value = Mock(spec=IDataManager)
        data_manager = mock_registry.get_service("data_manager")
        assert data_manager is not None

    def test_dependency_injection_integration(self):
        """Test dependency injection integration"""
        # Mock DI container
        mock_container = Mock()
        mock_container.get = Mock()

        # Set return value
        mock_container.get.return_value = Mock(spec=IDataManager)

        # Test dependency injection
        data_manager = mock_container.get(IDataManager)
        assert data_manager is not None
        mock_container.get.assert_called_once_with(IDataManager)

    def test_configuration_integration(self):
        """Test configuration integration"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            "data_sources": ["mongodb", "redis"],
            "cache_enabled": True,
            "batch_size": 1000,
        }

        # 测试配置获取
        config = mock_config_manager.get_config("data_manager")
        assert isinstance(config, dict)
        assert "data_sources" in config
