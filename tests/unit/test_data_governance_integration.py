#!/usr/bin/env python3
"""
数据治理系统集成测试

验证数据治理系统的核心功能，包括�?- 数据类型注册和查�?- 消费者注册和管理
- 统一数据访问服务集成
"""

import pytest
from unittest.mock import Mock, patch

from share.types.data_types import DataType
from zinfra.governance.data_governance_registry import (
    DataGovernanceManager,
    DataPriority,
    DataFrequency,
    ConsumerType,
    TushareApiInfo,
    TushareDataRegistry,
    DataConsumerInfo,
    DataConsumerMapping,
)
from zinfra.governance.tushare_data_initializer import TushareDataInitializer
from zinfra.governance.consumer_registry_initializer import ConsumerRegistryInitializer
from zinfra.persistence.unified_data_access_service import UnifiedDataAccessService


class TestDataGovernanceIntegration:
    """数据治理系统集成测试"""
    
    def setup_method(self):
        """测试前置设置"""
        self.governance_manager = DataGovernanceManager()
        self.unified_service = UnifiedDataAccessService()
    
    def test_tushare_data_initializer_basic_functionality(self):
        """测试Tushare数据初始化器基本功能"""
        initializer = TushareDataInitializer(self.governance_manager)
        
        # 测试获取可用数据类型
        available_types = initializer.get_available_data_types()
        assert len(available_types) > 0
        assert DataType.STOCK_DAILY in available_types
        assert DataType.INDEX_DAILY in available_types
        
        # 测试获取注册定义
        stock_daily_def = initializer.get_registry_definition(DataType.STOCK_DAILY)
        assert stock_daily_def is not None
        assert stock_daily_def.data_type == DataType.STOCK_DAILY
        assert stock_daily_def.priority == DataPriority.HIGH
        assert stock_daily_def.frequency == DataFrequency.DAILY
        
        # 验证API信息
        api_info = stock_daily_def.api_info
        assert api_info.api_name == "daily"
        assert "ts_code" in api_info.required_params
        assert "trade_date" in api_info.required_params
        assert len(api_info.output_fields) > 0
        
        # 验证字段映射
        field_mapping = stock_daily_def.field_mapping
        assert "ts_code" in field_mapping
        assert field_mapping["ts_code"] == "symbol"
        assert field_mapping["trade_date"] == "date"
    
    def test_consumer_registry_initializer_basic_functionality(self):
        """测试消费者注册初始化器基本功�?""
        initializer = ConsumerRegistryInitializer(self.governance_manager)
        
        # 测试获取可用消费�?        available_consumers = initializer.get_available_consumers()
        assert len(available_consumers) > 0
        assert "stock_analyst_ai" in available_consumers
        assert "fund_analyst_ai" in available_consumers
        
        # 测试按类型获取消费�?        ai_roles = initializer.get_ai_role_consumers()
        system_components = initializer.get_system_component_consumers()
        
        assert len(ai_roles) > 0
        assert len(system_components) > 0
        assert "stock_analyst_ai" in ai_roles
        assert "data_dashboard" in system_components
        
        # 测试获取消费者定�?        stock_analyst_def = initializer.get_consumer_definition("stock_analyst_ai")
        assert stock_analyst_def is not None
        assert stock_analyst_def.consumer.consumer_type == ConsumerType.AI_ROLE
        assert DataType.STOCK_DAILY in stock_analyst_def.consumer.data_requirements
        assert stock_analyst_def.consumer.data_requirements[DataType.STOCK_DAILY] == DataPriority.HIGH
    
    def test_data_governance_manager_registration(self):
        """测试数据治理管理器注册功�?""
        # 创建测试用的Tushare数据注册
        test_registry = TushareDataRegistry(
            data_type=DataType.STOCK_BASIC,
            api_info=TushareApiInfo(
                api_name="test_api",
                description="测试API",
                required_params=["param1"],
                optional_params=["param2"],
                output_fields=["field1", "field2"],
                field_descriptions={"field1": "字段1"},
                rate_limit=100,
                points_cost=1
            ),
            standard_fields=["std_field1", "field2"],
            field_mapping={"field1": "std_field1", "field2": "field2"},
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.WEEKLY,
            quality_rules={"required_fields": ["field1"]}
        )
        
        # 注册数据类型
        self.governance_manager.register_tushare_data(test_registry)
        
        # 验证注册成功
        registered_types = self.governance_manager.get_registered_data_types()
        assert DataType.STOCK_BASIC in registered_types
        
        # 获取注册信息
        retrieved_registry = self.governance_manager.get_tushare_data_registry(DataType.STOCK_BASIC)
        assert retrieved_registry is not None
        assert retrieved_registry.api_info.api_name == "test_api"
        
        # 创建测试用的消费者映�?        test_consumer = DataConsumerMapping(
            data_type=DataType.STOCK_BASIC,
            consumer=DataConsumerInfo(
                consumer_id="test_consumer",
                consumer_name="测试消费�?,
                consumer_type=ConsumerType.AI_ROLE,
                description="测试用消费�?,
                required_fields=["ts_code", "name", "area"]
            ),
            usage_pattern="测试模式",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="100�?�?
        )
        
        # 注册消费�?        self.governance_manager.register_data_consumer(test_consumer)
        
        # 验证消费者注册成�?        all_consumers = self.governance_manager.get_all_consumers()
        consumer_ids = [c.consumer.consumer_id for c in all_consumers]
        assert "test_consumer" in consumer_ids
        
        # 按数据类型获取消费�?        consumers_for_stock_basic = self.governance_manager.get_consumers_by_data_type(DataType.STOCK_BASIC)
        assert len(consumers_for_stock_basic) > 0
        test_consumer_found = any(
            c.consumer.consumer_id == "test_consumer" 
            for c in consumers_for_stock_basic
        )
        assert test_consumer_found
    
    def test_unified_data_access_service_integration(self):
        """测试统一数据访问服务集成"""
        # 初始化治理系�?        result = self.unified_service.initialize_governance_system()
        
        # 验证初始化结�?        assert result["status"] == "success"
        assert result["initialized_data_types"] > 0
        assert result["initialized_consumers"] > 0
        assert result["ai_roles"] > 0
        assert result["system_components"] > 0
        
        # 验证数据类型列表
        assert len(result["data_types"]) > 0
        assert "stock_daily" in result["data_types"]
        
        # 验证消费者详�?        consumer_details = result["consumer_details"]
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
        """测试获取数据覆盖信息"""
        # 先初始化治理系统
        self.unified_service.initialize_governance_system()
        
        # 获取股票日线数据覆盖信息
        coverage_info = self.unified_service.get_data_coverage_info("stock_daily")
        
        # 验证覆盖信息结构
        assert coverage_info["status"] == "registered"
        assert coverage_info["data_type"] == "stock_daily"
        
        # 验证API信息
        api_info = coverage_info["api_info"]
        assert api_info["api_name"] == "daily"
        assert "ts_code" in api_info["output_fields"]
        assert api_info["rate_limit"] > 0
        
        # 验证治理信息
        governance_info = coverage_info["governance_info"]
        assert governance_info["priority"] == "HIGH"
        assert governance_info["frequency"] == "DAILY"
        assert len(governance_info["standard_fields"]) > 0
        assert len(governance_info["field_mapping"]) > 0
        
        # 验证消费者信�?        consumers = coverage_info["consumers"]
        assert len(consumers) > 0
        assert coverage_info["consumer_count"] == len(consumers)
        
        # 验证至少有一个AI角色消费�?        ai_role_consumer_found = any(
            consumer["consumer_type"] == "ai_role"
            for consumer in consumers
        )
        assert ai_role_consumer_found
    
    def test_get_governance_summary(self):
        """测试获取治理系统概览"""
        # 先初始化治理系统
        self.unified_service.initialize_governance_system()
        
        # 获取治理系统概览
        summary = self.unified_service.get_governance_summary()
        
        # 验证概览信息结构
        assert summary["status"] == "active"
        
        # 验证数据类型信息
        data_types_info = summary["data_types"]
        assert data_types_info["total"] > 0
        assert len(data_types_info["registered"]) > 0
        assert "stock_daily" in data_types_info["registered"]
        
        # 验证消费者信�?        consumers_info = summary["consumers"]
        assert consumers_info["total"] > 0
        assert consumers_info["ai_roles"] > 0
        assert consumers_info["system_components"] > 0
        assert len(consumers_info["ai_role_list"]) > 0
        assert len(consumers_info["system_component_list"]) > 0
        
        # 验证优先级分�?        priority_distribution = summary["priority_distribution"]
        assert "HIGH" in priority_distribution
        assert "MEDIUM" in priority_distribution
        assert "LOW" in priority_distribution
        
        # 验证热门数据类型
        top_data_types = summary["top_data_types"]
        assert len(top_data_types) > 0
        assert all(isinstance(item, tuple) and len(item) == 2 for item in top_data_types)
        
        # 验证治理健康�?        governance_health = summary["governance_health"]
        assert "coverage_rate" in governance_health
        assert governance_health["consumer_engagement"] is True
        assert governance_health["data_usage_balance"] is True
    
    def test_error_handling_for_unknown_data_type(self):
        """测试未知数据类型的错误处�?""
        # 先初始化治理系统
        self.unified_service.initialize_governance_system()
        
        # 测试未知数据类型
        coverage_info = self.unified_service.get_data_coverage_info("unknown_data_type")
        
        assert coverage_info["status"] == "unknown"
        assert "error" in coverage_info
        assert "未知的数据类�? in coverage_info["error"]
    
    def test_full_initialization_workflow(self):
        """测试完整的初始化工作�?""
        # 创建初始化器
        tushare_initializer = TushareDataInitializer(self.governance_manager)
        consumer_initializer = ConsumerRegistryInitializer(self.governance_manager)
        
        # 执行初始�?        tushare_initializer.initialize_all_data_types()
        consumer_initializer.initialize_all_consumers()
        
        # 验证初始化结�?        registered_data_types = self.governance_manager.get_registered_data_types()
        all_consumers = self.governance_manager.get_all_consumers()
        
        assert len(registered_data_types) >= 5  # 至少�?种数据类�?        assert len(all_consumers) >= 8  # 至少�?个消费�?        
        # 验证数据类型覆盖
        expected_data_types = [
            DataType.STOCK_DAILY, DataType.STOCK_BASIC, 
            DataType.INDEX_DAILY, DataType.FUND_DATA, DataType.NEWS
        ]
        for expected_type in expected_data_types:
            assert expected_type in registered_data_types
        
        # 验证消费者类型分�?        ai_roles = [c for c in all_consumers if c.consumer.consumer_type == ConsumerType.AI_ROLE]
        system_components = [c for c in all_consumers if c.consumer.consumer_type == ConsumerType.SYSTEM_COMPONENT]
        
        assert len(ai_roles) >= 4  # 至少4个AI角色
        assert len(system_components) >= 3  # 至少3个系统组�?        
        # 验证数据需求关�?        stock_daily_consumers = self.governance_manager.get_consumers_by_data_type(DataType.STOCK_DAILY)
        assert len(stock_daily_consumers) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
