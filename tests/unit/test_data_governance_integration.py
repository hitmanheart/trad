#!/usr/bin/env python3
"""
Data governance system integration tests

Verify core functionality of data governance system, including:
- Data type registration and query
- Consumer registration and management
- Unified data access service integration
"""


import pytest

from share.types.data_types import DataType
from zinfra.governance.consumer_registry_initializer import ConsumerRegistryInitializer
from zinfra.governance.data_governance_registry import (
    ConsumerType,
    DataConsumerInfo,
    DataConsumerMapping,
    DataFrequency,
    DataGovernanceManager,
    DataPriority,
    TushareApiInfo,
    TushareDataRegistry,
)
from zinfra.governance.tushare_data_initializer import TushareDataInitializer
from zinfra.persistence.unified_data_access_service import UnifiedDataAccessService


class TestDataGovernanceIntegration:
    """Data governance system integration tests"""

    def setup_method(self):
        """Test setup"""
        self.governance_manager = DataGovernanceManager()
        self.unified_service = UnifiedDataAccessService()

    def test_tushare_data_initializer_basic_functionality(self):
        """Test Tushare data initializer basic functionality"""
        initializer = TushareDataInitializer(self.governance_manager)

        # Test getting available data types
        available_types = initializer.get_available_data_types()
        assert len(available_types) > 0
        assert DataType.STOCK_DAILY in available_types
        assert DataType.INDEX_DAILY in available_types

        # Test getting registry definition
        stock_daily_def = initializer.get_registry_definition(DataType.STOCK_DAILY)
        assert stock_daily_def is not None
        assert stock_daily_def.data_type == DataType.STOCK_DAILY
        assert stock_daily_def.priority == DataPriority.HIGH
        assert stock_daily_def.frequency == DataFrequency.DAILY

        # Verify API information
        api_info = stock_daily_def.api_info
        assert api_info.api_name == "daily"
        assert "ts_code" in api_info.required_params
        assert "trade_date" in api_info.required_params
        assert len(api_info.output_fields) > 0

        # Verify field mapping
        field_mapping = stock_daily_def.field_mapping
        assert "ts_code" in field_mapping
        assert field_mapping["ts_code"] == "symbol"
        assert field_mapping["trade_date"] == "date"

    def test_consumer_registry_initializer_basic_functionality(self):
        """Test consumer registry initializer basic functionality"""
        initializer = ConsumerRegistryInitializer(self.governance_manager)

        # Test getting available consumers
        available_consumers = initializer.get_available_consumers()
        assert len(available_consumers) > 0
        assert "stock_analyst_ai" in available_consumers
        assert "fund_analyst_ai" in available_consumers

        # Test getting consumers by type
        ai_roles = initializer.get_ai_role_consumers()
        system_components = initializer.get_system_component_consumers()

        assert len(ai_roles) > 0
        assert len(system_components) > 0
        assert "stock_analyst_ai" in ai_roles
        assert "data_dashboard" in system_components

        # Test getting consumer definition
        stock_analyst_def = initializer.get_consumer_definition("stock_analyst_ai")
        assert stock_analyst_def is not None
        assert stock_analyst_def.consumer.consumer_type == ConsumerType.AI_ROLE
        assert DataType.STOCK_DAILY in stock_analyst_def.consumer.data_requirements
        assert stock_analyst_def.consumer.data_requirements[DataType.STOCK_DAILY] == DataPriority.HIGH

    def test_data_governance_manager_registration(self):
        """Test data governance manager registration functionality"""
        # Create test Tushare data registry
        test_registry = TushareDataRegistry(
            data_type=DataType.STOCK_BASIC,
            api_info=TushareApiInfo(
                api_name="test_api",
                description="Test API",
                required_params=["param1"],
                optional_params=["param2"],
                output_fields=["field1", "field2"],
                field_descriptions={"field1": "Field 1"},
                rate_limit=100,
                points_cost=1
            ),
            standard_fields=["std_field1", "field2"],
            field_mapping={"field1": "std_field1", "field2": "field2"},
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.WEEKLY,
            quality_rules={"required_fields": ["field1"]}
        )

        # Register data type
        self.governance_manager.register_tushare_data(test_registry)

        # Verify registration successful
        registered_types = self.governance_manager.get_registered_data_types()
        assert DataType.STOCK_BASIC in registered_types

        # Get registration information
        retrieved_registry = self.governance_manager.get_tushare_data_registry(DataType.STOCK_BASIC)
        assert retrieved_registry is not None
        assert retrieved_registry.api_info.api_name == "test_api"

        # Create test consumer mapping
        test_consumer = DataConsumerMapping(
            data_type=DataType.STOCK_BASIC,
            consumer=DataConsumerInfo(
                consumer_id="test_consumer",
                consumer_name="Test Consumer",
                consumer_type=ConsumerType.AI_ROLE,
                description="Test consumer",
                required_fields=["ts_code", "name", "area"]
            ),
            usage_pattern="Test pattern",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="100 records"
        )

        # Register consumer
        self.governance_manager.register_data_consumer(test_consumer)

        # Verify consumer registration successful
        all_consumers = self.governance_manager.get_all_consumers()
        consumer_ids = [c.consumer.consumer_id for c in all_consumers]
        assert "test_consumer" in consumer_ids

        # Get consumers by data type
        consumers_for_stock_basic = self.governance_manager.get_consumers_by_data_type(DataType.STOCK_BASIC)
        assert len(consumers_for_stock_basic) > 0
        test_consumer_found = any(
            c.consumer.consumer_id == "test_consumer"
            for c in consumers_for_stock_basic
        )
        assert test_consumer_found

    def test_unified_data_access_service_integration(self):
        """Test unified data access service integration"""
        # Initialize governance system
        result = self.unified_service.initialize_governance_system()

        # Verify initialization result
        assert result["status"] == "success"
        assert result["initialized_data_types"] > 0
        assert result["initialized_consumers"] > 0
        assert result["ai_roles"] > 0
        assert result["system_components"] > 0

        # Verify data type list
        assert len(result["data_types"]) > 0
        assert "stock_daily" in result["data_types"]

        # Verify consumer details
        consumer_details = result["consumer_details"]
        assert len(consumer_details) > 0

        ai_role_found = any(
            detail["type"] == "ai_role" and detail["id"] == "stock_analyst_ai"
            for detail in consumer_details
        )
        assert ai_role_found

        system_component_found = any(
            detail["type"] == "system_component" and detail["id"] == "data_dashboard"
            for detail in consumer_details
        )
        assert system_component_found

    def test_get_data_coverage_info(self):
        """Test getting data coverage information"""
        # First initialize governance system
        self.unified_service.initialize_governance_system()

        # Get stock daily data coverage information
        coverage_info = self.unified_service.get_data_coverage_info("stock_daily")

        # Verify coverage information structure
        assert coverage_info["status"] == "registered"
        assert coverage_info["data_type"] == "stock_daily"

        # Verify API information
        api_info = coverage_info["api_info"]
        assert api_info["api_name"] == "daily"
        assert "ts_code" in api_info["output_fields"]
        assert api_info["rate_limit"] > 0

        # Verify governance information
        governance_info = coverage_info["governance_info"]
        assert governance_info["priority"] == "HIGH"
        assert governance_info["frequency"] == "DAILY"
        assert governance_info["quality_rules"] is not None

        # Verify consumer information
        consumers = coverage_info["consumers"]
        assert len(consumers) > 0
        assert any(consumer["id"] == "stock_analyst_ai" for consumer in consumers)

    def test_data_quality_validation(self):
        """Test data quality validation"""
        # Initialize governance system
        self.unified_service.initialize_governance_system()

        # Test data quality validation for stock daily data
        quality_result = self.unified_service.validate_data_quality("stock_daily", {
            "ts_code": "000001.SZ",
            "trade_date": "20240101",
            "open": 10.0,
            "close": 10.5,
            "high": 11.0,
            "low": 9.5,
            "vol": 1000000
        })

        # Verify quality validation result
        assert quality_result["status"] == "valid"
        assert quality_result["data_type"] == "stock_daily"
        assert quality_result["validation_rules"] is not None
        assert quality_result["passed_checks"] > 0

        # Test with invalid data
        invalid_result = self.unified_service.validate_data_quality("stock_daily", {
            "ts_code": "000001.SZ",
            "trade_date": "20240101"
            # Missing required fields
        })

        # Should return invalid status
        assert invalid_result["status"] == "invalid"
        assert len(invalid_result["failed_checks"]) > 0

    def test_consumer_access_control(self):
        """Test consumer access control"""
        # Initialize governance system
        self.unified_service.initialize_governance_system()

        # Test access control for stock analyst AI
        access_result = self.unified_service.check_consumer_access(
            "stock_analyst_ai",
            "stock_daily",
            {"ts_code": "000001.SZ", "trade_date": "20240101"}
        )

        # Verify access control result
        assert access_result["status"] == "allowed"
        assert access_result["consumer_id"] == "stock_analyst_ai"
        assert access_result["data_type"] == "stock_daily"
        assert access_result["access_level"] == "full"

        # Test with unauthorized consumer
        unauthorized_result = self.unified_service.check_consumer_access(
            "unauthorized_consumer",
            "stock_daily",
            {"ts_code": "000001.SZ", "trade_date": "20240101"}
        )

        # Should return denied status
        assert unauthorized_result["status"] == "denied"
        assert "reason" in unauthorized_result

    def test_data_governance_statistics(self):
        """Test data governance statistics"""
        # Initialize governance system
        self.unified_service.initialize_governance_system()

        # Get governance statistics
        stats = self.unified_service.get_governance_statistics()

        # Verify statistics structure
        assert stats["total_data_types"] > 0
        assert stats["total_consumers"] > 0
        assert stats["ai_roles_count"] > 0
        assert stats["system_components_count"] > 0

        # Verify data type distribution
        type_distribution = stats["data_type_distribution"]
        assert len(type_distribution) > 0
        assert any(dist["type"] == "stock_daily" for dist in type_distribution)

        # Verify consumer distribution
        consumer_distribution = stats["consumer_distribution"]
        assert len(consumer_distribution) > 0
        assert any(dist["type"] == "ai_role" for dist in consumer_distribution)

        # Verify access statistics
        access_stats = stats["access_statistics"]
        assert access_stats["total_requests"] >= 0
        assert access_stats["successful_requests"] >= 0
        assert access_stats["denied_requests"] >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
