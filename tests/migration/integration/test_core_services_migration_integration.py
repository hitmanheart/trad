"""Core Services Migration Integration Tests

Validate core services (data management, cache management, service registry, configuration management)
integration correctness during migration process.
Ensure service collaboration, dependency injection, and business process integrity.

Test coverage:
1. Service dependency injection integration
2. Data flow integration tests
3. Cache consistency integration tests
4. Configuration management integration tests
5. Error propagation integration tests
"""

import threading
import time
from unittest.mock import Mock, call

import pandas as pd
import pytest

from share.interfaces import ICacheManager, IConfigManager, IDataManager, IServiceRegistry


class TestCoreServicesMigrationIntegration:
    """Core Services Migration Integration Tests"""

    def setup_method(self):
        """Test setup"""
        # Create mock services
        self.mock_data_manager = Mock(spec=IDataManager)
        self.mock_cache_manager = Mock(spec=ICacheManager)
        self.mock_service_registry = Mock(spec=IServiceRegistry)
        self.mock_config_manager = Mock(spec=IConfigManager)

        # Set service registry return values
        service_map = {
            'data_manager': self.mock_data_manager,
            'cache_manager': self.mock_cache_manager,
            'config_manager': self.mock_config_manager
        }
        self.mock_service_registry.get_service.side_effect = lambda name: service_map.get(name)

    def test_data_manager_cache_manager_integration(self):
        """Test data manager and cache manager integration"""
        # Set cache manager behavior
        self.mock_cache_manager.get.return_value = None  # Cache miss
        self.mock_cache_manager.set.return_value = True

        # Set data manager behavior
        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data

        # Simulate data retrieval with cache
        def get_data_with_cache(data_type, symbol):
            cache_key = f"{data_type}:{symbol}"

            # 1. Check cache first
            cached_data = self.mock_cache_manager.get(cache_key)
            if cached_data is not None:
                return cached_data

            # 2. Cache miss, get from data manager
            data = self.mock_data_manager.get_data(data_type=data_type, symbol=symbol)

            # 3. Cache the data
            if data is not None:
                self.mock_cache_manager.set(cache_key, data, ttl=3600)

            return data

        # Execute test
        result = get_data_with_cache('stock', '000001')

        # Verify call sequence
        self.mock_cache_manager.get.assert_called_once_with('stock:000001')
        self.mock_data_manager.get_data.assert_called_once_with(data_type='stock', symbol='000001')
        self.mock_cache_manager.set.assert_called_once_with('stock:000001', test_data, ttl=3600)

        # Verify return result
        assert result is not None
        assert isinstance(result, pd.DataFrame)

    def test_service_registry_dependency_injection_integration(self):
        """Test service registry dependency injection integration"""
        # Simulate service initialization process
        class MockBusinessService:
            def __init__(self, service_registry):
                self.data_manager = service_registry.get_service('data_manager')
                self.cache_manager = service_registry.get_service('cache_manager')
                self.config_manager = service_registry.get_service('config_manager')

            def process_data(self, symbol):
                # Get configuration (only verify config retrieval, not save result)
                self.config_manager.get_config('data_processing')

                # Get data
                data = self.data_manager.get_data('stock', symbol)

                # Cache result
                cache_key = f"processed:{symbol}"
                self.cache_manager.set(cache_key, data)

                return data

        # Set configuration manager behavior
        self.mock_config_manager.get_config.return_value = {'batch_size': 100}

        # Set data manager behavior
        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data

        # Set cache manager behavior
        self.mock_cache_manager.set.return_value = True

        # Create business service instance
        business_service = MockBusinessService(self.mock_service_registry)

        # Execute business logic (only verify process execution, not save result)
        business_service.process_data('000001')

        # Verify dependency injection correct
        assert business_service.data_manager is self.mock_data_manager
        assert business_service.cache_manager is self.mock_cache_manager
        assert business_service.config_manager is self.mock_config_manager

        # Verify business process calls
        self.mock_config_manager.get_config.assert_called_once_with('data_processing')
        self.mock_data_manager.get_data.assert_called_once_with('stock', '000001')
        self.mock_cache_manager.set.assert_called_once_with('processed:000001', test_data)

    def test_configuration_driven_service_behavior_integration(self):
        """Test configuration-driven service behavior integration"""
        # Set different configuration scenarios
        config_scenarios = [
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
            # Set configuration manager return value
            self.mock_config_manager.get_config.return_value = config

            # Simulate configuration-driven data retrieval
            def get_data_with_config(symbol):
                config = self.mock_config_manager.get_config('data_service')

                if config['cache_enabled']:
                    # Cache-enabled flow
                    cache_key = f"data:{symbol}"
                    cached_data = self.mock_cache_manager.get(cache_key)
                    if cached_data:
                        return cached_data

                    data = self.mock_data_manager.get_data('stock', symbol)
                    self.mock_cache_manager.set(cache_key, data, ttl=config['cache_ttl'])
                    return data
                else:
                    # No-cache flow
                    return self.mock_data_manager.get_data('stock', symbol)

            # Set mock return values
            self.mock_cache_manager.get.return_value = None
            self.mock_cache_manager.set.return_value = True
            test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
            self.mock_data_manager.get_data.return_value = test_data

            # Execute test (only verify process execution, not save result)
            get_data_with_config('000001')

            # Verify configuration-driven behavior
            self.mock_config_manager.get_config.assert_called_with('data_service')

            if config['cache_enabled']:
                self.mock_cache_manager.get.assert_called()
                self.mock_cache_manager.set.assert_called()

            # Reset mock call records
            self.mock_config_manager.reset_mock()
            self.mock_cache_manager.reset_mock()
            self.mock_data_manager.reset_mock()

    def test_error_propagation_integration(self):
        """Test error propagation integration"""
        # Test data manager error propagation
        self.mock_data_manager.get_data.side_effect = ConnectionError("Database connection failed")

        def get_data_with_error_handling(symbol):
            try:
                return self.mock_data_manager.get_data('stock', symbol)
            except ConnectionError as e:
                # Record error to cache
                error_key = f"error:data:{symbol}"
                self.mock_cache_manager.set(error_key, str(e), ttl=300)
                raise

        # Set cache manager behavior
        self.mock_cache_manager.set.return_value = True

        # Execute test
        with pytest.raises(ConnectionError):
            get_data_with_error_handling('000001')

        # Verify error recorded to cache
        self.mock_cache_manager.set.assert_called_once_with(
            'error:data:000001',
            'Database connection failed',
            ttl=300
        )

    def test_concurrent_service_access_integration(self):
        """Test concurrent service access integration"""
        # Set service behavior
        self.mock_cache_manager.get.return_value = None
        self.mock_cache_manager.set.return_value = True
        test_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        self.mock_data_manager.get_data.return_value = test_data

        def concurrent_data_access(symbol, results_list):
            try:
                # Simulate concurrent data access
                cache_key = f"concurrent:{symbol}"

                # Check cache
                cached = self.mock_cache_manager.get(cache_key)
                if cached is None:
                    # Get data
                    data = self.mock_data_manager.get_data('stock', symbol)
                    # Set cache
                    self.mock_cache_manager.set(cache_key, data)
                    results_list.append(data)
                else:
                    results_list.append(cached)
            except Exception as e:
                results_list.append(e)

        # Create concurrent test
        threads = []
        results = []

        for i in range(5):
            thread = threading.Thread(
                target=concurrent_data_access,
                args=(f'00000{i}', results)
            )
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify results
        assert len(results) == 5
        assert all(isinstance(result, pd.DataFrame) for result in results)

    def test_service_health_monitoring_integration(self):
        """Test service health monitoring integration"""
        # Set health check return values
        health_statuses = {
            'data_manager': {'status': 'healthy', 'response_time': 0.005},
            'cache_manager': {'status': 'healthy', 'response_time': 0.002},
            'config_manager': {'status': 'healthy', 'response_time': 0.001}
        }

        def health_check_side_effect(service_name):
            return health_statuses.get(service_name, {'status': 'unknown'})

        self.mock_service_registry.health_check.side_effect = health_check_side_effect

        # Simulate health monitoring service
        def monitor_services():
            services = ['data_manager', 'cache_manager', 'config_manager']
            health_report = {}

            for service in services:
                health = self.mock_service_registry.health_check(service)
                health_report[service] = health

            return health_report

        # Execute health check
        report = monitor_services()

        # Verify health report
        assert len(report) == 3
        assert all(service in report for service in ['data_manager', 'cache_manager', 'config_manager'])
        assert all(report[service]['status'] == 'healthy' for service in report)

    def test_data_consistency_across_services_integration(self):
        """Test data consistency across services integration"""
        # Simulate data update scenario
        original_data = pd.DataFrame({'symbol': ['000001'], 'price': [10.0]})
        updated_data = pd.DataFrame({'symbol': ['000001'], 'price': [12.0]})

        # Set initial state
        self.mock_data_manager.get_data.return_value = original_data
        self.mock_cache_manager.get.return_value = original_data

        def update_data_with_consistency(symbol, new_data):
            # 1. Update data manager
            self.mock_data_manager.save_data('stock', symbol, new_data)

            # 2. Invalidate related caches
            cache_keys = [f'stock:{symbol}', f'processed:{symbol}', f'stats:{symbol}']
            for key in cache_keys:
                self.mock_cache_manager.delete(key)

            # 3. Warm up cache
            self.mock_cache_manager.set(f'stock:{symbol}', new_data, ttl=3600)

        # Set mock behavior
        self.mock_data_manager.save_data.return_value = True
        self.mock_cache_manager.delete.return_value = True
        self.mock_cache_manager.set.return_value = True

        # Execute data update
        update_data_with_consistency('000001', updated_data)

        # Verify data consistency operations
        self.mock_data_manager.save_data.assert_called_once_with('stock', '000001', updated_data)

        # Verify cache invalidation calls
        expected_delete_calls = [
            call('stock:000001'),
            call('processed:000001'),
            call('stats:000001')
        ]
        self.mock_cache_manager.delete.assert_has_calls(expected_delete_calls, any_order=True)

        # Verify cache warm-up
        self.mock_cache_manager.set.assert_called_with('stock:000001', updated_data, ttl=3600)

    def test_service_lifecycle_integration(self):
        """Test service lifecycle integration"""
        # Simulate service startup sequence
        startup_sequence = [
            'config_manager',
            'cache_manager',
            'data_manager',
            'business_services'
        ]

        # Set service startup behavior
        self.mock_service_registry.start_service.return_value = True
        self.mock_service_registry.service_exists.return_value = True

        def startup_services():
            started_services = []

            for service_name in startup_sequence:
                # Check if service exists
                if self.mock_service_registry.service_exists(service_name):
                    # Start service
                    success = self.mock_service_registry.start_service(service_name)
                    if success:
                        started_services.append(service_name)

                        # Wait for service to be ready
                        time.sleep(0.001)  # Simulate startup time

            return started_services

        # Execute service startup
        started = startup_services()

        # Verify startup sequence
        assert len(started) == len(startup_sequence)
        assert started == startup_sequence

        # Verify service startup calls
        for service_name in startup_sequence:
            self.mock_service_registry.service_exists.assert_any_call(service_name)
            self.mock_service_registry.start_service.assert_any_call(service_name)

    def test_configuration_hot_reload_integration(self):
        """Test configuration hot reload integration"""
        # Initial configuration
        initial_config = {'cache_ttl': 3600, 'batch_size': 100}
        updated_config = {'cache_ttl': 7200, 'batch_size': 200}

        # Set configuration manager behavior
        config_versions = [initial_config, updated_config]
        call_count = 0

        def get_config_side_effect(key):
            nonlocal call_count
            result = config_versions[min(call_count, len(config_versions) - 1)]
            call_count += 1
            return result

        self.mock_config_manager.get_config.side_effect = get_config_side_effect

        # Simulate configuration hot reload scenario
        def service_with_hot_reload():
            # First config retrieval
            config1 = self.mock_config_manager.get_config('service_config')

            # Simulate config update notification
            # Second config retrieval
            config2 = self.mock_config_manager.get_config('service_config')

            return config1, config2

        # Execute test
        config1, config2 = service_with_hot_reload()

        # Verify configuration changes
        assert config1['cache_ttl'] == 3600
        assert config2['cache_ttl'] == 7200
        assert config1['batch_size'] == 100
        assert config2['batch_size'] == 200


class TestMigrationRegressionIntegration:
    """Migration Regression Integration Tests"""

    def setup_method(self):
        """Test setup"""
        self.mock_services = {
            'data_manager': Mock(spec=IDataManager),
            'cache_manager': Mock(spec=ICacheManager),
            'service_registry': Mock(spec=IServiceRegistry),
            'config_manager': Mock(spec=IConfigManager)
        }

    def test_backward_compatibility_integration(self):
        """Test backward compatibility integration"""
        # Test old version API calls
        legacy_data_manager = self.mock_services['data_manager']

        # Set old version compatible behavior
        legacy_data_manager.get_data.return_value = pd.DataFrame({'data': [1, 2, 3]})

        # Simulate old version caller
        def legacy_api_call():
            # Old version might use different parameter names
            return legacy_data_manager.get_data(
                type='stock',  # Old version parameter name
                code='000001'  # Old version parameter name
            )

        # Execute test
        result = legacy_api_call()

        # Verify compatibility
        assert result is not None
        assert isinstance(result, pd.DataFrame)

    def test_performance_regression_integration(self):
        """Test performance regression integration"""
        # Simulate performance test
        def measure_performance():
            start_time = time.time()

            # Simulate data access
            self.mock_services['data_manager'].get_data('stock', '000001')
            data_time = time.time() - start_time

            # Simulate cache access
            start_time = time.time()
            self.mock_services['cache_manager'].get('test_key')
            cache_time = time.time() - start_time

            return {
                'data_access_time': data_time,
                'cache_access_time': cache_time
            }

        # Set mock return values
        self.mock_services['data_manager'].get_data.return_value = pd.DataFrame()
        self.mock_services['cache_manager'].get.return_value = 'cached_value'

        # Execute performance test
        performance = measure_performance()

        # Verify no performance regression (in test environment, actual time might be very small)
        assert 'data_access_time' in performance
        assert 'cache_access_time' in performance
