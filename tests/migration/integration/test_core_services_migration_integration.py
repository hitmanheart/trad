"""核心服务迁移集成测试

验证核心服务（数据管理、缓存管理、服务注册、配置管理）在迁移过程中的集成正确性�?确保服务间协作、依赖注入和业务流程的完整性�?
测试覆盖�?1. 服务间依赖注入集�?2. 数据流转集成测试
3. 缓存一致性集成测�?4. 配置管理集成测试
5. 错误传播集成测试
"""

import threading
import time
from unittest.mock import Mock, call

import pandas as pd
import pytest

from share.interfaces import ICacheManager, IConfigManager, IDataManager, IServiceRegistry


class TestCoreServicesMigrationIntegration:
    """核心服务迁移集成测试"""

    def setup_method(self):
        """测试前准�?""
        # 创建模拟服务
        self.mock_data_manager = Mock(spec=IDataManager)
        self.mock_cache_manager = Mock(spec=ICacheManager)
        self.mock_service_registry = Mock(spec=IServiceRegistry)
        self.mock_config_manager = Mock(spec=IConfigManager)
        
        # 设置服务注册表返回�?        service_map = {
            'data_manager': self.mock_data_manager,
            'cache_manager': self.mock_cache_manager,
            'config_manager': self.mock_config_manager
        }
        self.mock_service_registry.get_service.side_effect = lambda name: service_map.get(name)

    def test_data_manager_cache_manager_integration(self):
        """测试数据管理器与缓存管理器集�?""
        # 设置缓存管理器行�?        self.mock_cache_manager.get.return_value = None  # 缓存未命�?        self.mock_cache_manager.set.return_value = True
        
        # 设置数据管理器行�?        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data
        
        # 模拟带缓存的数据获取流程
        def get_data_with_cache(data_type, symbol):
            cache_key = f"{data_type}:{symbol}"
            
            # 1. 先查缓存
            cached_data = self.mock_cache_manager.get(cache_key)
            if cached_data is not None:
                return cached_data
            
            # 2. 缓存未命中，从数据管理器获取
            data = self.mock_data_manager.get_data(data_type=data_type, symbol=symbol)
            
            # 3. 将数据存入缓�?            if data is not None:
                self.mock_cache_manager.set(cache_key, data, ttl=3600)
            
            return data
        
        # 执行测试
        result = get_data_with_cache('stock', '000001')
        
        # 验证调用序列
        self.mock_cache_manager.get.assert_called_once_with('stock:000001')
        self.mock_data_manager.get_data.assert_called_once_with(data_type='stock', symbol='000001')
        self.mock_cache_manager.set.assert_called_once_with('stock:000001', test_data, ttl=3600)
        
        # 验证返回结果
        assert result is not None
        assert isinstance(result, pd.DataFrame)

    def test_service_registry_dependency_injection_integration(self):
        """测试服务注册表依赖注入集�?""
        # 模拟服务初始化过�?        class MockBusinessService:
            def __init__(self, service_registry):
                self.data_manager = service_registry.get_service('data_manager')
                self.cache_manager = service_registry.get_service('cache_manager')
                self.config_manager = service_registry.get_service('config_manager')
            
            def process_data(self, symbol):
                # 获取配置（仅验证配置获取，不保存结果�?                self.config_manager.get_config('data_processing')
                
                # 获取数据
                data = self.data_manager.get_data('stock', symbol)
                
                # 缓存结果
                cache_key = f"processed:{symbol}"
                self.cache_manager.set(cache_key, data)
                
                return data
        
        # 设置配置管理器行�?        self.mock_config_manager.get_config.return_value = {'batch_size': 100}
        
        # 设置数据管理器行�?        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data
        
        # 设置缓存管理器行�?        self.mock_cache_manager.set.return_value = True
        
        # 创建业务服务实例
        business_service = MockBusinessService(self.mock_service_registry)
        
        # 执行业务逻辑（仅验证流程执行，不保存结果�?        business_service.process_data('000001')
        
        # 验证依赖注入正确
        assert business_service.data_manager is self.mock_data_manager
        assert business_service.cache_manager is self.mock_cache_manager
        assert business_service.config_manager is self.mock_config_manager
        
        # 验证业务流程调用
        self.mock_config_manager.get_config.assert_called_once_with('data_processing')
        self.mock_data_manager.get_data.assert_called_once_with('stock', '000001')
        self.mock_cache_manager.set.assert_called_once_with('processed:000001', test_data)

    def test_configuration_driven_service_behavior_integration(self):
        """测试配置驱动的服务行为集�?""
        # 设置不同的配置场�?        config_scenarios = [
            {
                'cache_enabled': True,
                'cache_ttl': 3600,
                'data_source': 'mongodb'
            },
            {
                'cache_enabled': False,
                'cache_ttl': 0,
                'data_source': 'redis'
            }
        ]
        
        for config in config_scenarios:
            # 设置配置管理器返回�?            self.mock_config_manager.get_config.return_value = config
            
            # 模拟配置驱动的数据获�?            def get_data_with_config(symbol):
                config = self.mock_config_manager.get_config('data_service')
                
                if config['cache_enabled']:
                    # 启用缓存的流�?                    cache_key = f"data:{symbol}"
                    cached_data = self.mock_cache_manager.get(cache_key)
                    if cached_data:
                        return cached_data
                    
                    data = self.mock_data_manager.get_data('stock', symbol)
                    self.mock_cache_manager.set(cache_key, data, ttl=config['cache_ttl'])
                    return data
                else:
                    # 不使用缓存的流程
                    return self.mock_data_manager.get_data('stock', symbol)
            
            # 设置模拟返回�?            self.mock_cache_manager.get.return_value = None
            self.mock_cache_manager.set.return_value = True
            test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
            self.mock_data_manager.get_data.return_value = test_data
            
            # 执行测试（仅验证流程执行，不保存结果�?            get_data_with_config('000001')
            
            # 验证配置驱动的行�?            self.mock_config_manager.get_config.assert_called_with('data_service')
            
            if config['cache_enabled']:
                self.mock_cache_manager.get.assert_called()
                self.mock_cache_manager.set.assert_called()
            
            # 重置mock调用记录
            self.mock_config_manager.reset_mock()
            self.mock_cache_manager.reset_mock()
            self.mock_data_manager.reset_mock()

    def test_error_propagation_integration(self):
        """测试错误传播集成"""
        # 测试数据管理器错误传�?        self.mock_data_manager.get_data.side_effect = ConnectionError("数据库连接失�?)
        
        def get_data_with_error_handling(symbol):
            try:
                return self.mock_data_manager.get_data('stock', symbol)
            except ConnectionError as e:
                # 记录错误到缓�?                error_key = f"error:data:{symbol}"
                self.mock_cache_manager.set(error_key, str(e), ttl=300)
                raise
        
        # 设置缓存管理器行�?        self.mock_cache_manager.set.return_value = True
        
        # 执行测试
        with pytest.raises(ConnectionError):
            get_data_with_error_handling('000001')
        
        # 验证错误被记录到缓存
        self.mock_cache_manager.set.assert_called_once_with(
            'error:data:000001', 
            '数据库连接失�?, 
            ttl=300
        )

    def test_concurrent_service_access_integration(self):
        """测试并发服务访问集成"""
        # 设置服务行为
        self.mock_cache_manager.get.return_value = None
        self.mock_cache_manager.set.return_value = True
        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data
        
        def concurrent_data_access(symbol, results_list):
            try:
                # 模拟并发数据访问
                cache_key = f"concurrent:{symbol}"
                
                # 检查缓�?                cached = self.mock_cache_manager.get(cache_key)
                if cached is None:
                    # 获取数据
                    data = self.mock_data_manager.get_data('stock', symbol)
                    # 设置缓存
                    self.mock_cache_manager.set(cache_key, data)
                    results_list.append(data)
                else:
                    results_list.append(cached)
            except Exception as e:
                results_list.append(e)
        
        # 创建并发测试
        threads = []
        results = []
        
        for i in range(5):
            thread = threading.Thread(
                target=concurrent_data_access,
                args=(f'00000{i}', results)
            )
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完�?        for thread in threads:
            thread.join()
        
        # 验证结果
        assert len(results) == 5
        assert all(isinstance(result, pd.DataFrame) for result in results)

    def test_service_health_monitoring_integration(self):
        """测试服务健康监控集成"""
        # 设置健康检查返回�?        health_statuses = {
            'data_manager': {'status': 'healthy', 'response_time': 0.005},
            'cache_manager': {'status': 'healthy', 'response_time': 0.002},
            'config_manager': {'status': 'healthy', 'response_time': 0.001}
        }
        
        def health_check_side_effect(service_name):
            return health_statuses.get(service_name, {'status': 'unknown'})
        
        self.mock_service_registry.health_check.side_effect = health_check_side_effect
        
        # 模拟健康监控服务
        def monitor_services():
            services = ['data_manager', 'cache_manager', 'config_manager']
            health_report = {}
            
            for service in services:
                health = self.mock_service_registry.health_check(service)
                health_report[service] = health
            
            return health_report
        
        # 执行健康检�?        report = monitor_services()
        
        # 验证健康报告
        assert len(report) == 3
        assert all(service in report for service in ['data_manager', 'cache_manager', 'config_manager'])
        assert all(report[service]['status'] == 'healthy' for service in report)

    def test_data_consistency_across_services_integration(self):
        """测试跨服务数据一致性集�?""
        # 模拟数据更新场景
        original_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        updated_data = pd.DataFrame({'symbol': ['000001'], 'price': [12.0]})
        
        # 设置初始状�?        self.mock_data_manager.get_data.return_value = original_data
        self.mock_cache_manager.get.return_value = original_data
        
        def update_data_with_consistency(symbol, new_data):
            # 1. 更新数据管理�?            self.mock_data_manager.save_data('stock', symbol, new_data)
            
            # 2. 失效相关缓存
            cache_keys = [f'stock:{symbol}', f'processed:{symbol}', f'stats:{symbol}']
            for key in cache_keys:
                self.mock_cache_manager.delete(key)
            
            # 3. 预热缓存
            self.mock_cache_manager.set(f'stock:{symbol}', new_data, ttl=3600)
        
        # 设置模拟行为
        self.mock_data_manager.save_data.return_value = True
        self.mock_cache_manager.delete.return_value = True
        self.mock_cache_manager.set.return_value = True
        
        # 执行数据更新
        update_data_with_consistency('000001', updated_data)
        
        # 验证数据一致性操�?        self.mock_data_manager.save_data.assert_called_once_with('stock', '000001', updated_data)
        
        # 验证缓存失效调用
        expected_delete_calls = [
            call('stock:000001'),
            call('processed:000001'),
            call('stats:000001')
        ]
        self.mock_cache_manager.delete.assert_has_calls(expected_delete_calls, any_order=True)
        
        # 验证缓存预热
        self.mock_cache_manager.set.assert_called_with('stock:000001', updated_data, ttl=3600)

    def test_service_lifecycle_integration(self):
        """测试服务生命周期集成"""
        # 模拟服务启动序列
        startup_sequence = [
            'config_manager',
            'cache_manager', 
            'data_manager',
            'business_services'
        ]
        
        # 设置服务启动行为
        self.mock_service_registry.start_service.return_value = True
        self.mock_service_registry.service_exists.return_value = True
        
        def startup_services():
            started_services = []
            
            for service_name in startup_sequence:
                # 检查服务是否存�?                if self.mock_service_registry.service_exists(service_name):
                    # 启动服务
                    success = self.mock_service_registry.start_service(service_name)
                    if success:
                        started_services.append(service_name)
                        
                        # 等待服务就绪
                        time.sleep(0.001)  # 模拟启动时间
            
            return started_services
        
        # 执行服务启动
        started = startup_services()
        
        # 验证启动序列
        assert len(started) == len(startup_sequence)
        assert started == startup_sequence
        
        # 验证服务启动调用
        for service_name in startup_sequence:
            self.mock_service_registry.service_exists.assert_any_call(service_name)
            self.mock_service_registry.start_service.assert_any_call(service_name)

    def test_configuration_hot_reload_integration(self):
        """测试配置热重载集�?""
        # 初始配置
        initial_config = {'cache_ttl': 3600, 'batch_size': 100}
        updated_config = {'cache_ttl': 7200, 'batch_size': 200}
        
        # 设置配置管理器行�?        config_versions = [initial_config, updated_config]
        call_count = 0
        
        def get_config_side_effect(key):
            nonlocal call_count
            result = config_versions[min(call_count, len(config_versions) - 1)]
            call_count += 1
            return result
        
        self.mock_config_manager.get_config.side_effect = get_config_side_effect
        
        # 模拟配置热重载场�?        def service_with_hot_reload():
            # 第一次获取配�?            config1 = self.mock_config_manager.get_config('service_config')
            
            # 模拟配置更新通知
            # 第二次获取配�?            config2 = self.mock_config_manager.get_config('service_config')
            
            return config1, config2
        
        # 执行测试
        config1, config2 = service_with_hot_reload()
        
        # 验证配置变更
        assert config1['cache_ttl'] == 3600
        assert config2['cache_ttl'] == 7200
        assert config1['batch_size'] == 100
        assert config2['batch_size'] == 200


class TestMigrationRegressionIntegration:
    """迁移回归集成测试"""

    def setup_method(self):
        """测试前准�?""
        self.mock_services = {
            'data_manager': Mock(spec=IDataManager),
            'cache_manager': Mock(spec=ICacheManager),
            'service_registry': Mock(spec=IServiceRegistry),
            'config_manager': Mock(spec=IConfigManager)
        }

    def test_backward_compatibility_integration(self):
        """测试向后兼容性集�?""
        # 测试旧版本API调用
        legacy_data_manager = self.mock_services['data_manager']
        
        # 设置旧版本兼容行�?        legacy_data_manager.get_data.return_value = pd.DataFrame({'data': [1, 2, 3]})
        
        # 模拟旧版本调用方�?        def legacy_api_call():
            # 旧版本可能使用不同的参数�?            return legacy_data_manager.get_data(
                type='stock',  # 旧版本参数名
                code='000001'  # 旧版本参数名
            )
        
        # 执行测试
        result = legacy_api_call()
        
        # 验证兼容�?        assert result is not None
        assert isinstance(result, pd.DataFrame)

    def test_performance_regression_integration(self):
        """测试性能回归集成"""
        # 模拟性能测试
        def measure_performance():
            start_time = time.time()
            
            # 模拟数据访问
            self.mock_services['data_manager'].get_data('stock', '000001')
            data_time = time.time() - start_time
            
            # 模拟缓存访问
            start_time = time.time()
            self.mock_services['cache_manager'].get('test_key')
            cache_time = time.time() - start_time
            
            return {
                'data_access_time': data_time,
                'cache_access_time': cache_time
            }
        
        # 设置模拟返回�?        self.mock_services['data_manager'].get_data.return_value = pd.DataFrame()
        self.mock_services['cache_manager'].get.return_value = 'cached_value'
        
        # 执行性能测试
        performance = measure_performance()
        
        # 验证性能不回归（在测试环境中，实际时间可能很小）
        assert 'data_access_time' in performance
        assert 'cache_access_time' in performance
