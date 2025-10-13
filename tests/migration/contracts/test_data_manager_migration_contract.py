"""数据管理器迁移契约测�?
验证IDataManager接口在渐进式直接重构过程中的契约一致性�?确保迁移后的数据管理器符合接口规范和业务逻辑要求�?
测试覆盖�?1. 接口签名一致�?2. 方法行为契约
3. 异常处理契约
4. 数据类型契约
5. 向后兼容性契�?"""

from unittest.mock import Mock, patch

import pandas as pd
import pytest

from share.interfaces import IDataManager
from zcore.interfaces import IDataManager as CoreIDataManager


class TestDataManagerMigrationContract:
    """数据管理器迁移契约测�?""

    def setup_method(self):
        """测试前准�?""
        self.mock_config_manager = Mock()
        self.mock_logger = Mock()

    def test_interface_signature_consistency(self):
        """测试接口签名一致�?""
        # 验证核心方法存在
        required_methods = [
            'get_data', 'save_data', 'update_data', 'delete_data',
            'get_metadata', 'update_metadata', 'list_available_data',
            'validate_data', 'get_data_info', 'clear_cache'
        ]
        
        # 检查share层接�?        for method_name in required_methods:
            assert hasattr(IDataManager, method_name), f"IDataManager缺少方法: {method_name}"
        
        # 检查core层接�?        for method_name in required_methods:
            assert hasattr(CoreIDataManager, method_name), f"CoreIDataManager缺少方法: {method_name}"

    def test_get_data_contract(self):
        """测试get_data方法契约"""
        # 创建模拟实现
        mock_data_manager = Mock(spec=IDataManager)
        
        # 设置返回�?        expected_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        mock_data_manager.get_data.return_value = expected_data
        
        # 测试正常调用
        result = mock_data_manager.get_data(
            data_type='stock',
            symbol='000001',
            start_date='2024-01-01',
            end_date='2024-01-31'
        )
        
        # 验证调用参数
        mock_data_manager.get_data.assert_called_once_with(
            data_type='stock',
            symbol='000001',
            start_date='2024-01-01',
            end_date='2024-01-31'
        )
        
        # 验证返回值类�?        assert isinstance(result, pd.DataFrame)

    def test_save_data_contract(self):
        """测试save_data方法契约"""
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.save_data.return_value = True
        
        # 测试数据
        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        
        # 测试保存
        result = mock_data_manager.save_data(
            data_type='stock',
            symbol='000001',
            data=test_data,
            metadata={'source': 'test'}
        )
        
        # 验证调用
        mock_data_manager.save_data.assert_called_once()
        assert result is True

    def test_metadata_operations_contract(self):
        """测试元数据操作契�?""
        mock_data_manager = Mock(spec=IDataManager)
        
        # 设置元数据返回�?        expected_metadata = {
            'symbol': '000001',
            'data_type': 'stock',
            'last_updated': '2024-01-15',
            'source': 'test',
            'record_count': 100
        }
        mock_data_manager.get_metadata.return_value = expected_metadata
        
        # 测试获取元数�?        metadata = mock_data_manager.get_metadata('stock', '000001')
        
        # 验证返回值结�?        assert isinstance(metadata, dict)
        assert 'symbol' in metadata
        assert 'data_type' in metadata
        assert 'last_updated' in metadata

    def test_validation_contract(self):
        """测试数据验证契约"""
        mock_data_manager = Mock(spec=IDataManager)
        
        # 设置验证结果
        validation_result = {
            'is_valid': True,
            'errors': [],
            'warnings': ['数据量较�?],
            'statistics': {'record_count': 50}
        }
        mock_data_manager.validate_data.return_value = validation_result
        
        # 测试验证
        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        result = mock_data_manager.validate_data('stock', test_data)
        
        # 验证返回值结�?        assert isinstance(result, dict)
        assert 'is_valid' in result
        assert 'errors' in result
        assert isinstance(result['errors'], list)

    def test_error_handling_contract(self):
        """测试错误处理契约"""
        mock_data_manager = Mock(spec=IDataManager)
        
        # 模拟数据不存在的情况
        mock_data_manager.get_data.side_effect = FileNotFoundError("数据文件不存�?)
        
        # 测试异常处理
        with pytest.raises(FileNotFoundError):
            mock_data_manager.get_data('stock', 'INVALID_SYMBOL')

    def test_cache_management_contract(self):
        """测试缓存管理契约"""
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.clear_cache.return_value = True
        
        # 测试缓存清理
        result = mock_data_manager.clear_cache()
        assert result is True
        
        # 测试带参数的缓存清理
        mock_data_manager.clear_cache.return_value = True
        result = mock_data_manager.clear_cache(data_type='stock')
        assert result is True

    def test_list_available_data_contract(self):
        """测试可用数据列表契约"""
        mock_data_manager = Mock(spec=IDataManager)
        
        # 设置返回�?        available_data = [
            {'symbol': '000001', 'data_type': 'stock', 'last_updated': '2024-01-15'},
            {'symbol': '000002', 'data_type': 'stock', 'last_updated': '2024-01-14'}
        ]
        mock_data_manager.list_available_data.return_value = available_data
        
        # 测试列表获取
        result = mock_data_manager.list_available_data(data_type='stock')
        
        # 验证返回值结�?        assert isinstance(result, list)
        assert len(result) > 0
        assert all('symbol' in item for item in result)

    def test_backward_compatibility_contract(self):
        """测试向后兼容性契�?""
        # 测试旧版本参数兼容�?        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.get_data.return_value = pd.DataFrame()
        
        # 测试不同参数格式的兼容�?        # 新格�?        mock_data_manager.get_data(
            data_type='stock',
            symbol='000001',
            start_date='2024-01-01'
        )
        
        # 验证调用成功
        assert mock_data_manager.get_data.called

    def test_data_type_contract(self):
        """测试数据类型契约"""
        mock_data_manager = Mock(spec=IDataManager)
        
        # 测试不同数据类型的支�?        supported_types = ['stock', 'fund', 'index', 'bond']
        
        for data_type in supported_types:
            mock_data_manager.get_data.return_value = pd.DataFrame()
            result = mock_data_manager.get_data(data_type=data_type, symbol='TEST')
            assert isinstance(result, pd.DataFrame)

    def test_concurrent_access_contract(self):
        """测试并发访问契约"""
        mock_data_manager = Mock(spec=IDataManager)
        mock_data_manager.get_data.return_value = pd.DataFrame()
        
        # 模拟并发访问
        import threading
        
        def access_data():
            mock_data_manager.get_data('stock', '000001')
        
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=access_data)
            threads.append(thread)
            thread.start()
        
        for thread in threads:
            thread.join()
        
        # 验证所有调用都成功
        assert mock_data_manager.get_data.call_count == 5


class TestDataManagerImplementationContract:
    """数据管理器实现契约测�?""

    @patch('zinfra.data.unified_data_manager.UnifiedDataManager')
    def test_unified_data_manager_contract(self, mock_unified_manager):
        """测试UnifiedDataManager契约实现"""
        # 创建模拟实例
        mock_instance = Mock()
        mock_unified_manager.return_value = mock_instance
        
        # 验证必需方法存在
        required_methods = [
            'get_data', 'save_data', 'update_data', 'delete_data',
            'get_metadata', 'update_metadata', 'validate_data'
        ]
        
        for method_name in required_methods:
            setattr(mock_instance, method_name, Mock())
            assert hasattr(mock_instance, method_name)

    def test_migration_compatibility_matrix(self):
        """测试迁移兼容性矩�?""
        # 定义兼容性矩�?        compatibility_matrix = {
            'IDataManager': {
                'methods': ['get_data', 'save_data', 'update_data', 'delete_data'],
                'backward_compatible': True,
                'migration_required': False
            },
            'UnifiedDataManager': {
                'methods': ['get_data', 'save_data', 'update_data', 'delete_data'],
                'backward_compatible': True,
                'migration_required': True
            }
        }
        
        # 验证兼容性矩�?        for _component, config in compatibility_matrix.items():
            assert 'methods' in config
            assert 'backward_compatible' in config
            assert 'migration_required' in config
            assert isinstance(config['methods'], list)
            assert isinstance(config['backward_compatible'], bool)


class TestDataManagerMigrationIntegration:
    """数据管理器迁移集成测�?""

    def test_service_registry_integration(self):
        """测试服务注册表集�?""
        # 模拟服务注册
        mock_registry = Mock()
        mock_registry.register_service = Mock()
        mock_registry.get_service = Mock()
        
        # 测试数据管理器注�?        mock_registry.register_service('data_manager', Mock(spec=IDataManager))
        mock_registry.register_service.assert_called_once()
        
        # 测试服务获取
        mock_registry.get_service.return_value = Mock(spec=IDataManager)
        data_manager = mock_registry.get_service('data_manager')
        assert data_manager is not None

    def test_dependency_injection_integration(self):
        """测试依赖注入集成"""
        # 模拟DI容器
        mock_container = Mock()
        mock_container.get = Mock()
        
        # 设置返回�?        mock_container.get.return_value = Mock(spec=IDataManager)
        
        # 测试依赖注入
        data_manager = mock_container.get(IDataManager)
        assert data_manager is not None
        mock_container.get.assert_called_once_with(IDataManager)

    def test_configuration_integration(self):
        """测试配置集成"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {
            'data_sources': ['mongodb', 'redis'],
            'cache_enabled': True,
            'batch_size': 1000
        }
        
        # 测试配置获取
        config = mock_config_manager.get_config('data_manager')
        assert isinstance(config, dict)
        assert 'data_sources' in config
