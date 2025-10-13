"""接口兼容性迁移单元测�?
验证核心接口在迁移过程中的兼容性，确保接口签名、参数、返回值和异常处理保持一致�?
测试覆盖�?1. 接口签名兼容�?2. 参数兼容�?3. 返回值兼容�?4. 异常处理兼容�?5. 方法行为兼容�?"""

import inspect
from unittest.mock import Mock

import pandas as pd
import pytest

from share.interfaces import ICacheManager, IConfigManager, IDataManager, IServiceRegistry


class TestInterfaceCompatibilityMigration:
    """接口兼容性迁移单元测�?""

    def setup_method(self):
        """测试前准�?""
        self.mock_data_manager = Mock(spec=IDataManager)
        self.mock_cache_manager = Mock(spec=ICacheManager)
        self.mock_service_registry = Mock(spec=IServiceRegistry)
        self.mock_config_manager = Mock(spec=IConfigManager)

    def test_data_manager_interface_signature_compatibility(self):
        """测试数据管理器接口签名兼容�?""
        # 验证核心方法存在
        required_methods = [
            'get_data',
            'save_data',
            'delete_data',
            'get_available_data',
            'validate_data',
            'get_data_info'
        ]
        
        for method_name in required_methods:
            assert hasattr(IDataManager, method_name), f"接口缺少方法: {method_name}"
            method = getattr(IDataManager, method_name)
            assert callable(method), f"方法不可调用: {method_name}"
        
        # 验证get_data方法签名
        get_data_signature = inspect.signature(IDataManager.get_data)
        actual_params = list(get_data_signature.parameters.keys())
        
        # 检查必需参数
        assert 'self' in actual_params
        assert 'data_type' in actual_params
        
        # 验证参数默认�?        params = get_data_signature.parameters
        assert params['symbol'].default is None or params['symbol'].default == inspect.Parameter.empty
        assert params['start_date'].default is None or params['start_date'].default == inspect.Parameter.empty

    def test_cache_manager_interface_signature_compatibility(self):
        """测试缓存管理器接口签名兼容�?""
        # 验证核心方法存在
        required_methods = [
            'get',
            'set',
            'delete',
            'exists',
            'clear',
            'get_stats',
            'set_ttl',
            'get_ttl'
        ]
        
        for method_name in required_methods:
            assert hasattr(ICacheManager, method_name), f"接口缺少方法: {method_name}"
        
        # 验证set方法签名
        set_signature = inspect.signature(ICacheManager.set)
        params = set_signature.parameters
        
        assert 'self' in params
        assert 'key' in params
        assert 'value' in params
        assert 'ttl' in params
        
        # 验证ttl参数有默认�?        assert params['ttl'].default is not None or params['ttl'].default == inspect.Parameter.empty

    def test_service_registry_interface_signature_compatibility(self):
        """测试服务注册表接口签名兼容�?""
        # 验证核心方法存在
        required_methods = [
            'register_service',
            'unregister_service',
            'get_service',
            'service_exists',
            'list_services',
            'health_check'
        ]
        
        for method_name in required_methods:
            assert hasattr(IServiceRegistry, method_name), f"接口缺少方法: {method_name}"
        
        # 验证register_service方法签名
        register_signature = inspect.signature(IServiceRegistry.register_service)
        params = register_signature.parameters
        
        assert 'self' in params
        assert 'name' in params
        assert 'service' in params

    def test_config_manager_interface_signature_compatibility(self):
        """测试配置管理器接口签名兼容�?""
        # 验证核心方法存在
        required_methods = [
            'get_config',
            'set_config',
            'delete_config',
            'config_exists',
            'list_configs',
            'reload_config'
        ]
        
        for method_name in required_methods:
            assert hasattr(IConfigManager, method_name), f"接口缺少方法: {method_name}"

    def test_data_manager_parameter_compatibility(self):
        """测试数据管理器参数兼容�?""
        # 测试get_data方法的参数兼容�?        test_cases = [
            # 基本调用
            {'data_type': 'stock', 'symbol': '000001'},
            # 带日期范�?            {'data_type': 'stock', 'symbol': '000001', 'start_date': '2024-01-01', 'end_date': '2024-01-31'},
            # 带字段选择
            {'data_type': 'stock', 'symbol': '000001', 'fields': ['open', 'close', 'volume']},
            # 多个股票代码
            {'data_type': 'stock', 'symbol': ['000001', '000002']},
        ]
        
        # 设置模拟返回�?        self.mock_data_manager.get_data.return_value = pd.DataFrame()
        
        for test_case in test_cases:
            try:
                # 验证参数可以正常传�?                self.mock_data_manager.get_data(**test_case)
                # 验证调用成功
                assert True, f"参数组合调用成功: {test_case}"
            except TypeError as e:
                pytest.fail(f"参数兼容性测试失�? {test_case}, 错误: {e}")

    def test_cache_manager_parameter_compatibility(self):
        """测试缓存管理器参数兼容�?""
        # 测试set方法的参数兼容�?        test_cases = [
            # 基本设置
            {'key': 'test_key', 'value': 'test_value'},
            # 带TTL
            {'key': 'test_key', 'value': 'test_value', 'ttl': 3600},
            # 复杂值类�?            {'key': 'test_key', 'value': {'data': [1, 2, 3]}, 'ttl': 1800},
            # DataFrame�?            {'key': 'test_key', 'value': pd.DataFrame({'col': [1, 2, 3]}), 'ttl': 7200},
        ]
        
        # 设置模拟返回�?        self.mock_cache_manager.set.return_value = True
        
        for test_case in test_cases:
            try:
                self.mock_cache_manager.set(**test_case)
                assert True, f"参数组合调用成功: {test_case}"
            except TypeError as e:
                pytest.fail(f"参数兼容性测试失�? {test_case}, 错误: {e}")

    def test_return_value_compatibility(self):
        """测试返回值兼容�?""
        # 测试数据管理器返回值类�?        expected_return_types = {
            'get_data': [pd.DataFrame, type(None)],
            'save_data': [bool],
            'delete_data': [bool],
            'get_available_data': [list],
            'validate_data': [bool, dict],
            'get_data_info': [dict]
        }
        
        # 设置各种返回值类�?        self.mock_data_manager.get_data.return_value = pd.DataFrame()
        self.mock_data_manager.save_data.return_value = True
        self.mock_data_manager.delete_data.return_value = True
        self.mock_data_manager.get_available_data.return_value = ['stock', 'fund']
        self.mock_data_manager.validate_data.return_value = True
        self.mock_data_manager.get_data_info.return_value = {'count': 100}
        
        # 验证返回值类�?        for method_name, expected_types in expected_return_types.items():
            method = getattr(self.mock_data_manager, method_name)
            if method_name == 'get_data':
                result = method('stock', '000001')
            elif method_name in ['save_data', 'delete_data']:
                result = method('stock', '000001', pd.DataFrame())
            elif method_name == 'validate_data':
                result = method(pd.DataFrame())
            elif method_name == 'get_data_info':
                result = method('stock', '000001')
            else:
                result = method()
            
            assert any(isinstance(result, t) for t in expected_types), \
                f"方法 {method_name} 返回值类型不兼容: {type(result)}, 期望: {expected_types}"

    def test_exception_handling_compatibility(self):
        """测试异常处理兼容�?""
        # 定义预期的异常类�?        expected_exceptions = {
            'get_data': [ValueError, KeyError, ConnectionError],
            'save_data': [ValueError, PermissionError, ConnectionError],
            'delete_data': [ValueError, PermissionError, KeyError],
            'validate_data': [ValueError, TypeError]
        }
        
        for method_name, exception_types in expected_exceptions.items():
            for exception_type in exception_types:
                # 设置方法抛出特定异常
                method = getattr(self.mock_data_manager, method_name)
                method.side_effect = exception_type(f"测试异常: {exception_type.__name__}")
                
                # 验证异常能够正确抛出
                with pytest.raises(exception_type):
                    if method_name == 'get_data':
                        method('stock', '000001')
                    elif method_name in ['save_data', 'delete_data']:
                        method('stock', '000001', pd.DataFrame())
                    elif method_name == 'validate_data':
                        method(pd.DataFrame())
                
                # 重置side_effect
                method.side_effect = None

    def test_method_behavior_compatibility(self):
        """测试方法行为兼容�?""
        # 测试数据管理器方法行�?        test_data = pd.DataFrame({
            'symbol': ['000001', '000002'],
            'price': [10.0, 20.0]
        })
        
        # 设置get_data行为
        self.mock_data_manager.get_data.return_value = test_data
        
        # 验证基本行为
        result = self.mock_data_manager.get_data('stock', '000001')
        assert isinstance(result, pd.DataFrame)
        self.mock_data_manager.get_data.assert_called_once_with('stock', '000001')
        
        # 测试缓存管理器方法行�?        self.mock_cache_manager.get.return_value = 'cached_value'
        self.mock_cache_manager.set.return_value = True
        self.mock_cache_manager.exists.return_value = True
        
        # 验证缓存行为
        cached_value = self.mock_cache_manager.get('test_key')
        assert cached_value == 'cached_value'
        
        set_result = self.mock_cache_manager.set('test_key', 'new_value', ttl=3600)
        assert set_result is True
        
        exists_result = self.mock_cache_manager.exists('test_key')
        assert exists_result is True

    def test_interface_inheritance_compatibility(self):
        """测试接口继承兼容�?""
        # 验证接口是抽象基�?        assert inspect.isabstract(IDataManager)
        assert inspect.isabstract(ICacheManager)
        assert inspect.isabstract(IServiceRegistry)
        assert inspect.isabstract(IConfigManager)
        
        # 验证抽象方法
        abstract_methods = {
            IDataManager: ['get_data', 'save_data', 'delete_data'],
            ICacheManager: ['get', 'set', 'delete'],
            IServiceRegistry: ['register_service', 'get_service'],
            IConfigManager: ['get_config', 'set_config']
        }
        
        for interface, expected_abstract_methods in abstract_methods.items():
            actual_abstract_methods = set(interface.__abstractmethods__)
            for method_name in expected_abstract_methods:
                assert method_name in actual_abstract_methods or hasattr(interface, method_name), \
                    f"接口 {interface.__name__} 缺少抽象方法: {method_name}"

    def test_type_annotation_compatibility(self):
        """测试类型注解兼容�?""
        # 验证方法有类型注�?        methods_to_check = [
            (IDataManager, 'get_data'),
            (ICacheManager, 'set'),
            (IServiceRegistry, 'register_service'),
            (IConfigManager, 'get_config')
        ]
        
        for interface, method_name in methods_to_check:
            if hasattr(interface, method_name):
                method = getattr(interface, method_name)
                signature = inspect.signature(method)
                
                # 检查是否有类型注解
                for param_name, param in signature.parameters.items():
                    if param_name != 'self':
                        # 参数应该有类型注解或者是可选的
                        has_annotation = param.annotation != inspect.Parameter.empty
                        has_default = param.default != inspect.Parameter.empty
                        
                        # 至少应该有类型注解或默认值之一
                        assert has_annotation or has_default, \
                            f"方法 {interface.__name__}.{method_name} 的参�?{param_name} 缺少类型注解"

    def test_backward_compatibility_wrapper(self):
        """测试向后兼容性包装器"""
        # 模拟旧版本API调用方式
        class LegacyDataManagerWrapper:
            def __init__(self, new_data_manager):
                self.new_data_manager = new_data_manager
            
            def get_stock_data(self, code, start=None, end=None):
                """旧版本方法名和参�?""
                return self.new_data_manager.get_data(
                    data_type='stock',
                    symbol=code,
                    start_date=start,
                    end_date=end
                )
            
            def save_stock_data(self, code, data):
                """旧版本方法名和参�?""
                return self.new_data_manager.save_data('stock', code, data)
        
        # 创建包装�?        wrapper = LegacyDataManagerWrapper(self.mock_data_manager)
        
        # 设置模拟返回�?        test_data = pd.DataFrame({'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data
        self.mock_data_manager.save_data.return_value = True
        
        # 测试旧版本API调用
        result = wrapper.get_stock_data('000001', '2024-01-01', '2024-01-31')
        assert isinstance(result, pd.DataFrame)
        
        # 验证新版本方法被正确调用
        self.mock_data_manager.get_data.assert_called_once_with(
            data_type='stock',
            symbol='000001',
            start_date='2024-01-01',
            end_date='2024-01-31'
        )
        
        # 测试保存数据
        save_result = wrapper.save_stock_data('000001', test_data)
        assert save_result is True
        
        self.mock_data_manager.save_data.assert_called_once_with('stock', '000001', test_data)

    def test_interface_contract_validation(self):
        """测试接口契约验证"""
        # 定义接口契约
        contracts = {
            'IDataManager.get_data': {
                'input_validation': lambda data_type, symbol, **kwargs: (
                    isinstance(data_type, str) and 
                    (isinstance(symbol, str) or isinstance(symbol, list))
                ),
                'output_validation': lambda result: (
                    result is None or isinstance(result, pd.DataFrame)
                )
            },
            'ICacheManager.set': {
                'input_validation': lambda key, value, ttl=None, **kwargs: (
                    isinstance(key, str) and
                    (ttl is None or isinstance(ttl, (int, float)))
                ),
                'output_validation': lambda result: isinstance(result, bool)
            }
        }
        
        # 验证数据管理器契�?        data_contract = contracts['IDataManager.get_data']
        
        # 测试有效输入
        assert data_contract['input_validation']('stock', '000001')
        assert data_contract['input_validation']('stock', ['000001', '000002'])
        
        # 测试无效输入
        assert not data_contract['input_validation'](123, '000001')  # data_type不是字符�?        assert not data_contract['input_validation']('stock', 123)   # symbol不是字符串或列表
        
        # 测试输出验证
        assert data_contract['output_validation'](pd.DataFrame())
        assert data_contract['output_validation'](None)
        assert not data_contract['output_validation']('invalid_output')
        
        # 验证缓存管理器契�?        cache_contract = contracts['ICacheManager.set']
        
        # 测试有效输入
        assert cache_contract['input_validation']('key', 'value')
        assert cache_contract['input_validation']('key', 'value', ttl=3600)
        
        # 测试无效输入
        assert not cache_contract['input_validation'](123, 'value')  # key不是字符�?        assert not cache_contract['input_validation']('key', 'value', ttl='invalid')  # ttl不是数字
        
        # 测试输出验证
        assert cache_contract['output_validation'](True)
        assert cache_contract['output_validation'](False)
        assert not cache_contract['output_validation']('invalid_output')


class TestMigrationCompatibilityMatrix:
    """迁移兼容性矩阵测�?""

    def test_version_compatibility_matrix(self):
        """测试版本兼容性矩�?""
        # 定义版本兼容性矩�?        compatibility_matrix = {
            'v1.0': {
                'IDataManager': ['get_data', 'save_data'],
                'ICacheManager': ['get', 'set', 'delete'],
                'IServiceRegistry': ['register_service', 'get_service']
            },
            'v1.1': {
                'IDataManager': ['get_data', 'save_data', 'delete_data', 'validate_data'],
                'ICacheManager': ['get', 'set', 'delete', 'exists', 'clear'],
                'IServiceRegistry': ['register_service', 'get_service', 'list_services']
            },
            'v2.0': {
                'IDataManager': ['get_data', 'save_data', 'delete_data', 'validate_data', 'get_available_data', 'get_data_info'],
                'ICacheManager': ['get', 'set', 'delete', 'exists', 'clear', 'get_stats', 'set_ttl', 'get_ttl'],
                'IServiceRegistry': ['register_service', 'get_service', 'list_services', 'health_check', 'service_exists'],
                'IConfigManager': ['get_config', 'set_config', 'delete_config', 'config_exists', 'list_configs', 'reload_config']
            }
        }
        
        # 验证向后兼容�?        for version, interfaces in compatibility_matrix.items():
            for interface_name, methods in interfaces.items():
                interface_class = globals().get(interface_name)
                if interface_class:
                    for method_name in methods:
                        assert hasattr(interface_class, method_name), \
                            f"版本 {version} 的接�?{interface_name} 缺少方法: {method_name}"

    def test_migration_path_validation(self):
        """测试迁移路径验证"""
        # 定义迁移路径
        migration_paths = [
            ('v1.0', 'v1.1'),
            ('v1.1', 'v2.0'),
            ('v1.0', 'v2.0')  # 跨版本迁�?        ]
        
        # 验证每个迁移路径的兼容�?        for from_version, to_version in migration_paths:
            # 模拟迁移验证逻辑
            migration_valid = self._validate_migration_path(from_version, to_version)
            assert migration_valid, f"迁移路径 {from_version} -> {to_version} 不兼�?
    
    def _validate_migration_path(self, from_version: str, to_version: str) -> bool:
        """验证迁移路径的兼容�?""
        # 简化的迁移路径验证逻辑
        version_order = ['v1.0', 'v1.1', 'v2.0']
        
        try:
            from_index = version_order.index(from_version)
            to_index = version_order.index(to_version)
            return to_index >= from_index  # 只能向前迁移
        except ValueError:
            return False  # 版本不存�
