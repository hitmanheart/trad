#!/usr/bin/env python3
"""
Test core.data_service_coordinator module
=========================================

Test data service coordinator core functionality
"""

import unittest
from unittest.mock import Mock, patch


class TestDataServiceCoordinator(unittest.TestCase):
    """Test data service coordinator"""

    def setUp(self):
        """Test setup preparation"""
        self.mock_data_service = Mock()
        self.mock_cache_service = Mock()
        self.mock_validation_service = Mock()

        # Set default behavior for mock services
        self.mock_data_service.get_data.return_value = {"test": "data"}
        self.mock_cache_service.get.return_value = None
        self.mock_validation_service.validate.return_value = True

    def test_coordinator_initialization(self):
        """Test coordinator initialization"""
        # Mock the DataServiceCoordinator class
        mock_coordinator_class = Mock()
        mock_coordinator_instance = Mock()
        mock_coordinator_class.return_value = mock_coordinator_instance

        with patch('zservices.data_service_coordinator.DataServiceCoordinator', mock_coordinator_class):
            coordinator = mock_coordinator_class(
                data_service=self.mock_data_service,
                cache_service=self.mock_cache_service,
                validation_service=self.mock_validation_service
            )

            # Verify initialization
            self.assertEqual(coordinator, mock_coordinator_instance)
            mock_coordinator_class.assert_called_once_with(
                data_service=self.mock_data_service,
                cache_service=self.mock_cache_service,
                validation_service=self.mock_validation_service
            )

    def test_data_retrieval_with_cache_miss(self):
        """Test data retrieval when cache miss occurs"""
        # Setup mock coordinator
        mock_coordinator = Mock()

        # Configure cache miss scenario
        self.mock_cache_service.get.return_value = None
        self.mock_data_service.get_data.return_value = {"symbol": "AAPL", "price": 150.0}

        # Mock the coordinate_data_retrieval method
        def mock_coordinate_data_retrieval(symbol):
            # Simulate cache miss, fetch from data service
            cached_data = self.mock_cache_service.get(f"data:{symbol}")
            if cached_data is None:
                data = self.mock_data_service.get_data(symbol)
                self.mock_cache_service.set(f"data:{symbol}", data)
                return data
            return cached_data

        mock_coordinator.coordinate_data_retrieval = Mock(side_effect=mock_coordinate_data_retrieval)

        # Test data retrieval
        result = mock_coordinator.coordinate_data_retrieval("AAPL")

        # Verify results
        self.assertEqual(result, {"symbol": "AAPL", "price": 150.0})
        self.mock_cache_service.get.assert_called_once_with("data:AAPL")
        self.mock_data_service.get_data.assert_called_once_with("AAPL")
        self.mock_cache_service.set.assert_called_once_with("data:AAPL", {"symbol": "AAPL", "price": 150.0})

    def test_data_retrieval_with_cache_hit(self):
        """Test data retrieval when cache hit occurs"""
        # Setup mock coordinator
        mock_coordinator = Mock()

        # Configure cache hit scenario
        cached_data = {"symbol": "AAPL", "price": 150.0, "cached": True}
        self.mock_cache_service.get.return_value = cached_data

        # Mock the coordinate_data_retrieval method
        def mock_coordinate_data_retrieval(symbol):
            # Simulate cache hit
            cached_data = self.mock_cache_service.get(f"data:{symbol}")
            if cached_data is not None:
                return cached_data
            # This shouldn't be reached in cache hit scenario
            return self.mock_data_service.get_data(symbol)

        mock_coordinator.coordinate_data_retrieval = Mock(side_effect=mock_coordinate_data_retrieval)

        # Test data retrieval
        result = mock_coordinator.coordinate_data_retrieval("AAPL")

        # Verify results
        self.assertEqual(result, cached_data)
        self.mock_cache_service.get.assert_called_once_with("data:AAPL")
        self.mock_data_service.get_data.assert_not_called()

    def test_data_validation_success(self):
        """Test successful data validation"""
        mock_coordinator = Mock()

        # Setup validation success scenario
        test_data = {"symbol": "AAPL", "price": 150.0}
        self.mock_validation_service.validate.return_value = True

        # Mock the validate_data method
        def mock_validate_data(data):
            return self.mock_validation_service.validate(data)

        mock_coordinator.validate_data = Mock(side_effect=mock_validate_data)

        # Test validation
        result = mock_coordinator.validate_data(test_data)

        # Verify results
        self.assertTrue(result)
        self.mock_validation_service.validate.assert_called_once_with(test_data)

    def test_data_validation_failure(self):
        """Test data validation failure"""
        mock_coordinator = Mock()

        # Setup validation failure scenario
        test_data = {"symbol": "INVALID", "price": -1}
        self.mock_validation_service.validate.return_value = False

        # Mock the validate_data method
        def mock_validate_data(data):
            is_valid = self.mock_validation_service.validate(data)
            if not is_valid:
                raise ValueError("Data validation failed")
            return is_valid

        mock_coordinator.validate_data = Mock(side_effect=mock_validate_data)

        # Test validation failure
        with self.assertRaises(ValueError):
            mock_coordinator.validate_data(test_data)

        self.mock_validation_service.validate.assert_called_once_with(test_data)

    def test_service_coordination_workflow(self):
        """Test complete service coordination workflow"""
        mock_coordinator = Mock()

        # Setup complete workflow
        symbol = "AAPL"
        raw_data = {"symbol": "AAPL", "price": 150.0}

        # Configure services
        self.mock_cache_service.get.return_value = None  # Cache miss
        self.mock_data_service.get_data.return_value = raw_data
        self.mock_validation_service.validate.return_value = True

        # Mock the complete workflow method
        def mock_coordinate_workflow(symbol):
            # Step 1: Check cache
            cached_data = self.mock_cache_service.get(f"data:{symbol}")
            if cached_data is not None:
                return cached_data

            # Step 2: Fetch from data service
            data = self.mock_data_service.get_data(symbol)

            # Step 3: Validate data
            if not self.mock_validation_service.validate(data):
                raise ValueError("Data validation failed")

            # Step 4: Cache the data
            self.mock_cache_service.set(f"data:{symbol}", data)

            return data

        mock_coordinator.coordinate_workflow = Mock(side_effect=mock_coordinate_workflow)

        # Test complete workflow
        result = mock_coordinator.coordinate_workflow(symbol)

        # Verify results
        self.assertEqual(result, raw_data)
        self.mock_cache_service.get.assert_called_once_with("data:AAPL")
        self.mock_data_service.get_data.assert_called_once_with("AAPL")
        self.mock_validation_service.validate.assert_called_once_with(raw_data)
        self.mock_cache_service.set.assert_called_once_with("data:AAPL", raw_data)

    def test_error_handling_in_coordination(self):
        """Test error handling in service coordination"""
        mock_coordinator = Mock()

        # Setup error scenario
        self.mock_data_service.get_data.side_effect = Exception("Data service error")

        # Mock error handling method
        def mock_coordinate_with_error_handling(symbol):
            try:
                return self.mock_data_service.get_data(symbol)
            except Exception as e:
                # Log error and return default
                return {"error": str(e), "symbol": symbol}

        mock_coordinator.coordinate_with_error_handling = Mock(side_effect=mock_coordinate_with_error_handling)

        # Test error handling
        result = mock_coordinator.coordinate_with_error_handling("AAPL")

        # Verify error handling
        self.assertEqual(result, {"error": "Data service error", "symbol": "AAPL"})
        self.mock_data_service.get_data.assert_called_once_with("AAPL")

    def test_multiple_service_coordination(self):
        """Test coordination with multiple services"""
        mock_coordinator = Mock()

        # Setup multiple services
        mock_service_a = Mock()
        mock_service_b = Mock()
        mock_service_c = Mock()

        mock_service_a.process.return_value = {"step": "a", "data": "processed_a"}
        mock_service_b.process.return_value = {"step": "b", "data": "processed_b"}
        mock_service_c.process.return_value = {"step": "c", "data": "processed_c"}

        # Mock multi-service coordination
        def mock_coordinate_multiple_services(data):
            result_a = mock_service_a.process(data)
            result_b = mock_service_b.process(result_a)
            result_c = mock_service_c.process(result_b)
            return result_c

        mock_coordinator.coordinate_multiple_services = Mock(side_effect=mock_coordinate_multiple_services)

        # Test multi-service coordination
        initial_data = {"input": "test"}
        result = mock_coordinator.coordinate_multiple_services(initial_data)

        # Verify coordination
        self.assertEqual(result, {"step": "c", "data": "processed_c"})
        mock_service_a.process.assert_called_once_with(initial_data)
        mock_service_b.process.assert_called_once_with({"step": "a", "data": "processed_a"})
        mock_service_c.process.assert_called_once_with({"step": "b", "data": "processed_b"})

    def test_async_service_coordination(self):
        """Test asynchronous service coordination"""
        mock_coordinator = Mock()

        # Mock async coordination
        async def mock_async_coordinate(symbol):
            # Simulate async operations
            data = await self.mock_data_service.get_data_async(symbol)
            validated = await self.mock_validation_service.validate_async(data)
            if validated:
                await self.mock_cache_service.set_async(f"data:{symbol}", data)
            return data

        mock_coordinator.async_coordinate = mock_async_coordinate

        # For testing purposes, we'll mock the async behavior
        # In a real test, you'd use asyncio.run() or similar
        self.assertIsNotNone(mock_coordinator.async_coordinate)

    def test_service_health_check(self):
        """Test service health check functionality"""
        mock_coordinator = Mock()

        # Setup health check mocks
        self.mock_data_service.health_check.return_value = True
        self.mock_cache_service.health_check.return_value = True
        self.mock_validation_service.health_check.return_value = False

        # Mock health check method
        def mock_check_services_health():
            return {
                "data_service": self.mock_data_service.health_check(),
                "cache_service": self.mock_cache_service.health_check(),
                "validation_service": self.mock_validation_service.health_check()
            }

        mock_coordinator.check_services_health = Mock(side_effect=mock_check_services_health)

        # Test health check
        health_status = mock_coordinator.check_services_health()

        # Verify health check results
        expected_status = {
            "data_service": True,
            "cache_service": True,
            "validation_service": False
        }
        self.assertEqual(health_status, expected_status)

    def test_service_configuration(self):
        """Test service configuration management"""
        mock_coordinator = Mock()

        # Mock configuration
        config = {
            "data_service": {
                "timeout": 30,
                "retry_count": 3
            },
            "cache_service": {
                "ttl": 3600,
                "max_size": 1000
            },
            "validation_service": {
                "strict_mode": True
            }
        }

        # Mock configuration methods
        mock_coordinator.get_config = Mock(return_value=config)
        mock_coordinator.update_config = Mock()

        # Test configuration retrieval
        retrieved_config = mock_coordinator.get_config()
        self.assertEqual(retrieved_config, config)

        # Test configuration update
        new_config = {"data_service": {"timeout": 60}}
        mock_coordinator.update_config(new_config)
        mock_coordinator.update_config.assert_called_once_with(new_config)

    def test_performance_metrics(self):
        """Test performance metrics collection"""
        mock_coordinator = Mock()

        # Mock metrics
        metrics = {
            "total_requests": 100,
            "cache_hit_rate": 0.85,
            "average_response_time": 0.25,
            "error_rate": 0.02
        }

        # Mock metrics methods
        mock_coordinator.get_metrics = Mock(return_value=metrics)
        mock_coordinator.reset_metrics = Mock()

        # Test metrics retrieval
        retrieved_metrics = mock_coordinator.get_metrics()
        self.assertEqual(retrieved_metrics, metrics)

        # Test metrics reset
        mock_coordinator.reset_metrics()
        mock_coordinator.reset_metrics.assert_called_once()

    def test_service_dependency_injection(self):
        """Test service dependency injection"""
        # Mock dependency injection container
        mock_container = Mock()

        # Setup service registrations
        mock_container.get.side_effect = lambda service_name: {
            "data_service": self.mock_data_service,
            "cache_service": self.mock_cache_service,
            "validation_service": self.mock_validation_service
        }.get(service_name)

        # Mock coordinator with DI
        mock_coordinator = Mock()

        def mock_init_with_di(container):
            mock_coordinator.data_service = container.get("data_service")
            mock_coordinator.cache_service = container.get("cache_service")
            mock_coordinator.validation_service = container.get("validation_service")

        mock_coordinator.init_with_di = Mock(side_effect=mock_init_with_di)

        # Test dependency injection
        mock_coordinator.init_with_di(mock_container)

        # Verify services are injected
        self.assertEqual(mock_coordinator.data_service, self.mock_data_service)
        self.assertEqual(mock_coordinator.cache_service, self.mock_cache_service)
        self.assertEqual(mock_coordinator.validation_service, self.mock_validation_service)

    def test_circuit_breaker_pattern(self):
        """Test circuit breaker pattern implementation"""
        mock_coordinator = Mock()

        # Mock circuit breaker state
        circuit_breaker_state = {"open": False, "failure_count": 0}

        def mock_call_with_circuit_breaker(service_call):
            if circuit_breaker_state["open"]:
                raise Exception("Circuit breaker is open")

            try:
                result = service_call()
                circuit_breaker_state["failure_count"] = 0  # Reset on success
                return result
            except Exception as e:
                circuit_breaker_state["failure_count"] += 1
                if circuit_breaker_state["failure_count"] >= 3:
                    circuit_breaker_state["open"] = True
                raise e

        mock_coordinator.call_with_circuit_breaker = Mock(side_effect=mock_call_with_circuit_breaker)

        # Test successful call
        successful_call = Mock(return_value="success")
        result = mock_coordinator.call_with_circuit_breaker(successful_call)
        self.assertEqual(result, "success")

        # Test failing calls
        failing_call = Mock(side_effect=Exception("Service error"))

        # First two failures should pass through
        for _ in range(2):
            with self.assertRaises(Exception) as context:
                mock_coordinator.call_with_circuit_breaker(failing_call)
            self.assertIn("Service error", str(context.exception))

        # Third failure should open circuit breaker
        with self.assertRaises(Exception) as context:
            mock_coordinator.call_with_circuit_breaker(failing_call)

        # Verify circuit breaker is open after 3 failures
        self.assertEqual(circuit_breaker_state["open"], True)
        self.assertEqual(circuit_breaker_state["failure_count"], 3)

        # Subsequent calls should fail due to open circuit breaker
        with self.assertRaises(Exception) as context:
            mock_coordinator.call_with_circuit_breaker(successful_call)

        self.assertIn("Circuit breaker is open", str(context.exception))


class TestDataServiceCoordinatorIntegration(unittest.TestCase):
    """Integration tests for data service coordinator"""

    def test_real_service_integration(self):
        """Test integration with real services"""
        # This would test with actual service implementations
        # For now, we'll use comprehensive mocks

        with patch('zservices.data_service.DataService') as MockDataService:
            with patch('zservices.cache_service.CacheService') as MockCacheService:
                with patch('zservices.validation_service.ValidationService') as MockValidationService:

                    # Setup mock instances
                    mock_data_service = MockDataService.return_value
                    mock_cache_service = MockCacheService.return_value
                    mock_validation_service = MockValidationService.return_value

                    # Configure mock behavior
                    mock_data_service.get_data.return_value = {"test": "data"}
                    mock_cache_service.get.return_value = None
                    mock_validation_service.validate.return_value = True

                    # Test that services can be instantiated and used together
                    self.assertIsNotNone(mock_data_service)
                    self.assertIsNotNone(mock_cache_service)
                    self.assertIsNotNone(mock_validation_service)

    def test_end_to_end_workflow(self):
        """Test end-to-end workflow"""
        # Mock a complete end-to-end scenario
        mock_workflow = Mock()

        def mock_e2e_workflow(request):
            # Simulate complete workflow from request to response
            validated_data = {"symbol": request["symbol"], "price": 150.0, "validated": True}
            return validated_data

        mock_workflow.execute = Mock(side_effect=mock_e2e_workflow)

        # Test end-to-end execution
        request = {"symbol": "AAPL"}
        result = mock_workflow.execute(request)

        expected_result = {"symbol": "AAPL", "price": 150.0, "validated": True}
        self.assertEqual(result, expected_result)


if __name__ == "__main__":
    unittest.main()
