"""自动化验证机制测试
测试 auto_validation.py 模块的核心功能，包括：
- ValidationMetrics 指标统计
- ValidationRegistry 注册表管理
- 缓存机制
- 全局API函数
"""

from unittest.mock import Mock, patch

import pytest

from share.types.validation_types import ValidationResult
from zcore.kernel.auto_validation import (
    ValidationMetrics,
    ValidationRegistry,
    clear_validation_cache,
    get_validation_metrics,
    get_validation_registry,
    register_data_contract,
    register_service_contract,
    reset_validation_metrics,
    validate_data,
)
from zcore.kernel.contracts import DataContract, ServiceContract
from zcore.kernel.validation_decorators import ContractValidationResult


class TestValidationMetrics:
    """测试验证指标类"""

    def test_metrics_initialization(self) -> None:
        """测试指标初始化"""
        metrics = ValidationMetrics()

        assert metrics.total_validations == 0
        assert metrics.successful_validations == 0
        assert metrics.failed_validations == 0
        assert metrics.total_validation_time == 0.0
        assert metrics.max_validation_time == 0.0
        assert metrics.min_validation_time == float("inf")
        assert metrics.contract_stats == {}

    def test_add_successful_validation_result(self) -> None:
        """测试添加成功验证结果"""
        metrics = ValidationMetrics()
        result = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=[],
            validation_time=0.5,
            contract_name="test_contract",
            validation_type="data",
        )

        metrics.add_validation_result(result)

        assert metrics.total_validations == 1
        assert metrics.successful_validations == 1
        assert metrics.failed_validations == 0
        assert metrics.total_validation_time == 0.5
        assert metrics.max_validation_time == 0.5
        assert metrics.min_validation_time == 0.5

        # 检查契约级别统计
        assert "test_contract" in metrics.contract_stats
        stats = metrics.contract_stats["test_contract"]
        assert stats["total"] == 1
        assert stats["successful"] == 1
        assert stats["failed"] == 0
        assert stats["avg_time"] == 0.5

    def test_add_failed_validation_result(self) -> None:
        """测试添加失败验证结果"""
        metrics = ValidationMetrics()
        result = ContractValidationResult(
            is_valid=False,
            errors=["validation error"],
            warnings=[],
            validation_time=0.3,
            contract_name="test_contract",
            validation_type="data",
        )

        metrics.add_validation_result(result)

        assert metrics.total_validations == 1
        assert metrics.successful_validations == 0
        assert metrics.failed_validations == 1
        assert metrics.total_validation_time == 0.3

    def test_success_rate_calculation(self) -> None:
        """测试成功率计算"""
        metrics = ValidationMetrics()

        # 空指标的成功率应该是0
        assert metrics.success_rate == 0.0

        # 添加成功和失败的验证结果
        success_result = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=[],
            validation_time=0.1,
            contract_name="test",
            validation_type="data",
        )
        fail_result = ContractValidationResult(
            is_valid=False,
            errors=["error"],
            warnings=[],
            validation_time=0.1,
            contract_name="test",
            validation_type="data",
        )

        metrics.add_validation_result(success_result)
        metrics.add_validation_result(fail_result)

        assert metrics.success_rate == 0.5  # 1/2

    def test_avg_validation_time_calculation(self) -> None:
        """测试平均验证时间计算"""
        metrics = ValidationMetrics()

        # 空指标的平均时间应该是0
        assert metrics.avg_validation_time == 0.0

        # 添加验证结果
        result1 = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=[],
            validation_time=0.2,
            contract_name="test",
            validation_type="data",
        )
        result2 = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=[],
            validation_time=0.4,
            contract_name="test",
            validation_type="data",
        )

        metrics.add_validation_result(result1)
        metrics.add_validation_result(result2)

        assert metrics.avg_validation_time == pytest.approx(0.3)  # (0.2 + 0.4) / 2


class TestValidationRegistry:
    """测试验证注册表类"""

    def test_registry_initialization(self) -> None:
        """测试注册表初始化"""
        registry = ValidationRegistry()

        contracts = registry.list_contracts()
        assert contracts["data_contracts"] == []
        assert contracts["service_contracts"] == []

    def test_register_data_contract(self) -> None:
        """测试注册数据契约"""
        registry = ValidationRegistry()

        # 创建模拟契约
        contract = Mock(spec=DataContract)
        contract.name = "test_data"
        contract.version = "1.0"

        registry.register_data_contract(contract)

        contracts = registry.list_contracts()
        assert "test_data:1.0" in contracts["data_contracts"]

    def test_register_service_contract(self) -> None:
        """测试注册服务契约"""
        registry = ValidationRegistry()

        contract = ServiceContract(
            service_name="test_service",
            method_name="execute",
            version="1.0",
        )

        registry.register_service_contract(contract)

        contracts = registry.list_contracts()
        assert "test_service.execute:1.0" in contracts["service_contracts"]
        assert registry.get_service_contract("test_service.execute", "1.0") == contract

    def test_get_data_contract_by_version(self) -> None:
        """测试按版本获取数据契约"""
        registry = ValidationRegistry()

        # 注册多个版本的契约
        contract_v1 = Mock(spec=DataContract)
        contract_v1.name = "test_data"
        contract_v1.version = "1.0"

        contract_v2 = Mock(spec=DataContract)
        contract_v2.name = "test_data"
        contract_v2.version = "2.0"

        registry.register_data_contract(contract_v1)
        registry.register_data_contract(contract_v2)

        # 获取特定版本
        retrieved_v1 = registry.get_data_contract("test_data", "1.0")
        assert retrieved_v1 == contract_v1

        retrieved_v2 = registry.get_data_contract("test_data", "2.0")
        assert retrieved_v2 == contract_v2

        # 获取最新版本
        latest = registry.get_data_contract("test_data", "latest")
        assert latest == contract_v2  # 应该返回版本号更高的

    def test_get_nonexistent_contract(self) -> None:
        """测试获取不存在的契约"""
        registry = ValidationRegistry()

        data_result = registry.get_data_contract("nonexistent", "1.0")
        assert data_result is None

        service_result = registry.get_service_contract("nonexistent", "1.0")
        assert service_result is None

    def test_validate_data_with_cache_success(self) -> None:
        """测试带缓存的数据验证（成功情况）"""
        registry = ValidationRegistry()

        # 创建模拟契约
        contract = Mock(spec=DataContract)
        contract.name = "test_data"
        contract.version = "1.0"

        # 模拟验证结果
        validation_result = ValidationResult(is_valid=True, errors=[], warnings=[])
        contract.validate_data.return_value = validation_result

        registry.register_data_contract(contract)

        # 执行验证
        test_data = {"field1": "value1"}
        result = registry.validate_data_with_cache("test_data", test_data)

        assert result.is_valid is True
        assert result.contract_name == "test_data"
        assert result.validation_type == "data"
        assert result.validation_time > 0

        # 验证契约的validate_data方法被调用
        contract.validate_data.assert_called_once_with(test_data)

    def test_validate_data_with_cache_failure(self) -> None:
        """测试带缓存的数据验证（失败情况）"""
        registry = ValidationRegistry()

        # 测试不存在的契约
        result = registry.validate_data_with_cache("nonexistent", {})

        assert result.is_valid is False
        assert "未找到契约" in result.errors[0]
        assert result.contract_name == "nonexistent"

    def test_cache_functionality(self) -> None:
        """测试缓存功能"""
        registry = ValidationRegistry()

        # 创建模拟契约
        contract = Mock(spec=DataContract)
        contract.name = "test_data"
        contract.version = "1.0"

        validation_result = ValidationResult(is_valid=True, errors=[], warnings=[])
        contract.validate_data.return_value = validation_result

        registry.register_data_contract(contract)

        test_data = {"field1": "value1"}

        # 第一次验证
        result1 = registry.validate_data_with_cache("test_data", test_data)
        assert result1.validation_time > 0

        # 第二次验证应该使用缓存
        result2 = registry.validate_data_with_cache("test_data", test_data)
        assert result2.validation_type == "data_cached"
        assert result2.validation_time == 0.0

        # 验证契约的validate_data方法只被调用一次
        assert contract.validate_data.call_count == 1

    def test_clear_cache(self) -> None:
        """测试清空缓存"""
        registry = ValidationRegistry()

        # 先添加一些缓存数据
        contract = Mock(spec=DataContract)
        contract.name = "test_data"
        contract.version = "1.0"
        contract.validate_data.return_value = ValidationResult(True, [], [])

        registry.register_data_contract(contract)
        registry.validate_data_with_cache("test_data", {"field": "value"})

        # 清空缓存
        registry.clear_cache()

        # 再次验证应该重新执行
        result = registry.validate_data_with_cache("test_data", {"field": "value"})
        assert result.validation_type == "data"
        assert result.validation_time > 0

    def test_metrics_integration(self) -> None:
        """测试指标集成"""
        registry = ValidationRegistry()

        # 创建模拟契约
        contract = Mock(spec=DataContract)
        contract.name = "test_data"
        contract.version = "1.0"
        contract.validate_data.return_value = ValidationResult(True, [], [])

        registry.register_data_contract(contract)

        # 执行验证
        registry.validate_data_with_cache("test_data", {"field": "value"})

        # 检查指标
        metrics = registry.get_metrics()
        assert metrics.total_validations == 1
        assert metrics.successful_validations == 1

        # 重置指标
        registry.reset_metrics()
        metrics = registry.get_metrics()
        assert metrics.total_validations == 0


class TestGlobalAPI:
    """测试全局API函数"""

    def test_get_validation_registry(self) -> None:
        """测试获取全局注册表"""
        registry = get_validation_registry()
        assert isinstance(registry, ValidationRegistry)

    @patch("zcore.kernel.auto_validation._global_registry")
    def test_register_data_contract_global(self, mock_registry: Mock) -> None:
        """测试全局数据契约注册"""
        contract = Mock(spec=DataContract)
        register_data_contract(contract)
        mock_registry.register_data_contract.assert_called_once_with(contract)

    @patch("zcore.kernel.auto_validation._global_registry")
    def test_register_service_contract_global(self, mock_registry: Mock) -> None:
        """测试全局服务契约注册"""
        contract = Mock(spec=ServiceContract)
        register_service_contract(contract)
        mock_registry.register_service_contract.assert_called_once_with(contract)

    @patch("zcore.kernel.auto_validation._global_registry")
    def test_validate_data_global_with_cache(self, mock_registry: Mock) -> None:
        """测试全局数据验证（使用缓存）"""
        mock_result = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=[],
            validation_time=0.1,
            contract_name="test",
            validation_type="data",
        )
        mock_registry.validate_data_with_cache.return_value = mock_result

        result = validate_data("test_contract", {"field": "value"}, use_cache=True)

        assert result == mock_result
        mock_registry.validate_data_with_cache.assert_called_once_with(
            "test_contract", {"field": "value"}, "latest",
        )

    @patch("zcore.kernel.auto_validation._global_registry")
    def test_validate_data_global_without_cache(self, mock_registry: Mock) -> None:
        """测试全局数据验证（不使用缓存）"""
        # 模拟契约
        mock_contract = Mock(spec=DataContract)
        mock_contract.validate_data.return_value = ValidationResult(True, [], [])
        mock_registry.get_data_contract.return_value = mock_contract

        result = validate_data("test_contract", {"field": "value"}, use_cache=False)

        assert result.is_valid is True
        assert result.contract_name == "test_contract"
        mock_registry.get_data_contract.assert_called_once_with("test_contract", "latest")

    def test_get_validation_metrics_global(self) -> None:
        """测试获取全局验证指标"""
        metrics_dict = get_validation_metrics()

        # 检查返回的字典结构
        expected_keys = [
            "total_validations",
            "successful_validations",
            "failed_validations",
            "success_rate",
            "avg_validation_time",
            "max_validation_time",
            "min_validation_time",
            "contract_stats",
            "config",
        ]

        for key in expected_keys:
            assert key in metrics_dict

        # 检查配置部分
        config = metrics_dict["config"]
        assert isinstance(config, dict)
        assert "enabled" in config
        assert "strict_mode" in config
        assert "timeout" in config

    @patch("zcore.kernel.auto_validation._global_registry")
    def test_clear_validation_cache_global(self, mock_registry: Mock) -> None:
        """测试全局清空验证缓存"""
        clear_validation_cache()
        mock_registry.clear_cache.assert_called_once()

    @patch("zcore.kernel.auto_validation._global_registry")
    def test_reset_validation_metrics_global(self, mock_registry: Mock) -> None:
        """测试全局重置验证指标"""
        reset_validation_metrics()
        mock_registry.reset_metrics.assert_called_once()


class TestEdgeCases:
    """测试边界情况"""

    def test_metrics_with_infinity_min_time(self) -> None:
        """测试指标中的无穷小时间处理"""
        metrics_dict = get_validation_metrics()

        # 当没有验证时，min_validation_time应该被转换为0.0
        assert metrics_dict["min_validation_time"] == 0.0

    def test_cache_size_limit(self) -> None:
        """测试缓存大小限制"""
        registry = ValidationRegistry()

        # 创建模拟契约
        contract = Mock(spec=DataContract)
        contract.name = "test_data"
        contract.version = "1.0"
        contract.validate_data.return_value = ValidationResult(True, [], [])

        registry.register_data_contract(contract)

        # 模拟大量缓存项（超过1000个限制）
        with patch.object(registry, "_validation_cache") as mock_cache:
            mock_cache.__len__.return_value = 1001
            mock_cache.__iter__.return_value = iter(["oldest_key"])

            # 执行验证，应该触发缓存清理
            registry.validate_data_with_cache("test_data", {"field": "value"})

            # 验证删除了最旧的缓存项
            mock_cache.__delitem__.assert_called_with("oldest_key")
