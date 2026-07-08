"""validation_decorators模块测试

测试契约验证装饰器的各种功能，包括：
- 输入/输出数据契约验证装饰器
- 服务契约验证装饰器
- 验证配置管理
- 验证结果处理
- 超时机制
- 便捷函数
"""

import os
from unittest.mock import Mock, patch

import pytest

from share.types.validation_types import ValidationResult
from zcore.kernel.contracts import DataContract, ServiceContract
from zcore.kernel.validation_decorators import (
    ContractValidationResult,
    ValidationConfig,
    _handle_validation_result,
    _validate_class_contract,
    _validate_with_timeout,
    create_data_contract,
    get_validation_stats,
    validate_input_contract,
    validate_output_contract,
    validate_service_contract,
)


class TestValidationConfig:
    """测试验证配置管理"""

    def test_is_enabled_default_true(self):
        """测试默认启用验证"""
        with patch.dict(os.environ, {}, clear=True):
            assert ValidationConfig.is_enabled() is True

    def test_is_enabled_explicit_true(self):
        """测试显式启用验证"""
        with patch.dict(os.environ, {"ENABLE_AUTO_CONTRACT_VALIDATION": "true"}):
            assert ValidationConfig.is_enabled() is True

    def test_is_enabled_false(self):
        """测试禁用验证"""
        with patch.dict(os.environ, {"ENABLE_AUTO_CONTRACT_VALIDATION": "false"}):
            assert ValidationConfig.is_enabled() is False

    def test_is_strict_mode_default_false(self):
        """测试默认非严格模式"""
        with patch.dict(os.environ, {}, clear=True):
            assert ValidationConfig.is_strict_mode() is False

    def test_is_strict_mode_true(self):
        """测试严格模式"""
        with patch.dict(os.environ, {"CONTRACT_VALIDATION_STRICT": "true"}):
            assert ValidationConfig.is_strict_mode() is True

    def test_get_timeout_default(self):
        """测试默认超时时间"""
        with patch.dict(os.environ, {}, clear=True):
            assert ValidationConfig.get_timeout() == 1.0

    def test_get_timeout_custom(self):
        """测试自定义超时时间"""
        with patch.dict(os.environ, {"CONTRACT_VALIDATION_TIMEOUT": "2.5"}):
            assert ValidationConfig.get_timeout() == 2.5


class TestContractValidationResult:
    """测试契约验证结果"""

    def test_validation_result_creation(self):
        """测试验证结果创建"""
        result = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=["warning1"],
            validation_time=0.1,
            contract_name="test_contract",
            validation_type="input",
        )

        assert result.is_valid is True
        assert result.errors == []
        assert result.warnings == ["warning1"]
        assert result.validation_time == 0.1
        assert result.contract_name == "test_contract"
        assert result.validation_type == "input"


class TestInputContractDecorator:
    """测试输入契约验证装饰器"""

    def test_decorator_disabled(self):
        """测试装饰器禁用时不执行验证"""
        contract = Mock(spec=DataContract)

        with patch.object(ValidationConfig, "is_enabled", return_value=False):

            @validate_input_contract(contract)
            def test_func(data: dict) -> dict:
                return {"result": "success"}

            result = test_func({"test": "data"})
            assert result == {"result": "success"}
            contract.validate_data.assert_not_called()

    def test_decorator_with_dict_arg(self):
        """测试装饰器处理字典参数"""
        contract = Mock(spec=DataContract)
        contract.name = "test_contract"  # 添加name属性
        contract.validate_data.return_value = ValidationResult(
            is_valid=True, errors=[], warnings=[],
        )

        with patch.object(ValidationConfig, "is_enabled", return_value=True):

            @validate_input_contract(contract)
            def test_func(data: dict) -> dict:
                return {"result": "success"}

            result = test_func({"test": "data"})
            assert result == {"result": "success"}
            contract.validate_data.assert_called_once_with({"test": "data"})

    def test_decorator_with_dict_kwarg(self):
        """测试装饰器处理字典关键字参数"""
        contract = Mock(spec=DataContract)
        contract.name = "test_contract"  # 添加name属性
        contract.validate_data.return_value = ValidationResult(
            is_valid=True, errors=[], warnings=[],
        )

        with patch.object(ValidationConfig, "is_enabled", return_value=True):

            @validate_input_contract(contract)
            def test_func(data: dict) -> dict:
                return {"result": "success"}

            result = test_func(data={"test": "data"})
            assert result == {"result": "success"}
            contract.validate_data.assert_called_once_with({"test": "data"})

    def test_decorator_no_dict_data(self):
        """测试装饰器处理无字典数据的情况"""
        contract = Mock(spec=DataContract)

        with patch.object(ValidationConfig, "is_enabled", return_value=True):

            @validate_input_contract(contract)
            def test_func(value: str) -> dict:
                return {"result": value}

            result = test_func("test")
            assert result == {"result": "test"}
            contract.validate_data.assert_not_called()


class TestOutputContractDecorator:
    """测试输出契约验证装饰器"""

    def test_decorator_disabled(self):
        """测试装饰器禁用时不执行验证"""
        contract = Mock(spec=DataContract)

        with patch.object(ValidationConfig, "is_enabled", return_value=False):

            @validate_output_contract(contract)
            def test_func() -> dict:
                return {"result": "success"}

            result = test_func()
            assert result == {"result": "success"}
            contract.validate_data.assert_not_called()

    def test_decorator_with_dict_result(self):
        """测试装饰器处理字典返回值"""
        contract = Mock(spec=DataContract)
        contract.name = "test_contract"  # 添加name属性
        contract.validate_data.return_value = ValidationResult(
            is_valid=True, errors=[], warnings=[],
        )

        with patch.object(ValidationConfig, "is_enabled", return_value=True):

            @validate_output_contract(contract)
            def test_func() -> dict:
                return {"result": "success"}

            result = test_func()
            assert result == {"result": "success"}
            contract.validate_data.assert_called_once_with({"result": "success"})

    def test_decorator_with_non_dict_result(self):
        """测试装饰器处理非字典返回值"""
        contract = Mock(spec=DataContract)

        with patch.object(ValidationConfig, "is_enabled", return_value=True):

            @validate_output_contract(contract)
            def test_func() -> str:
                return "success"

            result = test_func()
            assert result == "success"
            contract.validate_data.assert_not_called()


class TestServiceContractDecorator:
    """测试服务契约验证装饰器"""

    def test_decorator_disabled(self):
        """测试装饰器禁用时不执行验证"""
        contract = Mock(spec=ServiceContract)

        with patch.object(ValidationConfig, "is_enabled", return_value=False):

            @validate_service_contract(contract)
            class TestService:
                def test_method(self):
                    return "success"

            service = TestService()
            assert service.test_method() == "success"

    def test_decorator_with_function(self):
        """测试装饰器处理函数"""
        contract = Mock(spec=ServiceContract)

        with patch.object(ValidationConfig, "is_enabled", return_value=True):

            @validate_service_contract(contract)
            def test_func():
                return "success"

            result = test_func()
            assert result == "success"

    def test_decorator_with_class(self):
        """测试装饰器处理类"""
        contract = Mock(spec=ServiceContract)
        contract.required_methods = ["test_method"]

        with patch.object(ValidationConfig, "is_enabled", return_value=True), patch(
        "zcore.kernel.validation_decorators._validate_class_contract",
        ) as mock_validate:

            @validate_service_contract(contract)
            class TestService:
                def test_method(self):
                    return "success"

            mock_validate.assert_called_once()
            service = TestService()
            assert service.test_method() == "success"


class TestValidationHelpers:
    """测试验证辅助函数"""

    def test_validate_with_timeout_success(self):
        """测试带超时的验证成功"""
        contract = Mock(spec=DataContract)
        contract.name = "test_contract"
        contract.validate_data.return_value = ValidationResult(
            is_valid=True, errors=[], warnings=["warning1"],
        )

        result = _validate_with_timeout(contract, {"test": "data"}, "input")

        assert result.is_valid is True
        assert result.errors == []
        assert result.warnings == ["warning1"]
        assert result.contract_name == "test_contract"
        assert result.validation_type == "input"
        assert result.validation_time >= 0

    def test_validate_with_timeout_exception(self):
        """测试验证过程中的异常处理"""
        contract = Mock(spec=DataContract)
        contract.name = "test_contract"
        contract.validate_data.side_effect = Exception("Validation error")

        result = _validate_with_timeout(contract, {"test": "data"}, "input")

        assert result.is_valid is False
        assert "验证异常: Validation error" in result.errors
        assert result.contract_name == "test_contract"
        assert result.validation_type == "input"

    def test_handle_validation_result_success(self):
        """测试处理成功的验证结果"""
        result = ContractValidationResult(
            is_valid=True,
            errors=[],
            warnings=["warning1"],
            validation_time=0.05,
            contract_name="test_contract",
            validation_type="input",
        )

        with patch("zcore.kernel.validation_decorators.logger") as mock_logger:
            _handle_validation_result(result, "test_func")
            mock_logger.warning.assert_called_once()

    def test_handle_validation_result_failure_strict(self):
        """测试严格模式下处理失败的验证结果"""
        result = ContractValidationResult(
            is_valid=False,
            errors=["error1"],
            warnings=[],
            validation_time=0.05,
            contract_name="test_contract",
            validation_type="input",
        )

        with patch.object(ValidationConfig, "is_strict_mode", return_value=True):
            with pytest.raises(ValueError, match="契约验证失败"):
                _handle_validation_result(result, "test_func")

    def test_handle_validation_result_failure_non_strict(self):
        """测试非严格模式下处理失败的验证结果"""
        result = ContractValidationResult(
            is_valid=False,
            errors=["error1"],
            warnings=[],
            validation_time=0.05,
            contract_name="test_contract",
            validation_type="input",
        )

        with patch.object(ValidationConfig, "is_strict_mode", return_value=False):
            with patch("zcore.kernel.validation_decorators.logger") as mock_logger:
                _handle_validation_result(result, "test_func")
                mock_logger.warning.assert_called_once()

    def test_validate_class_contract_success(self):
        """测试类契约验证成功"""
        contract = Mock(spec=ServiceContract)
        contract.required_methods = ["test_method"]

        class TestService:
            def test_method(self):
                pass

        # 不应该抛出异常
        result = _validate_class_contract(TestService, contract)
        assert result is None

    def test_validate_class_contract_missing_methods_strict(self):
        """测试严格模式下类缺少必需方法"""
        contract = Mock(spec=ServiceContract)
        contract.required_methods = ["missing_method"]

        class TestService:
            def test_method(self):
                pass

        with patch.object(ValidationConfig, "is_strict_mode", return_value=True):
            with pytest.raises(ValueError, match="缺少契约要求的方法"):
                _validate_class_contract(TestService, contract)

    def test_validate_class_contract_missing_methods_non_strict(self):
        """测试非严格模式下类缺少必需方法"""
        contract = Mock(spec=ServiceContract)
        contract.required_methods = ["missing_method"]

        class TestService:
            def test_method(self):
                pass

        with patch.object(ValidationConfig, "is_strict_mode", return_value=False):
            with patch("zcore.kernel.validation_decorators.logger") as mock_logger:
                _validate_class_contract(TestService, contract)
                mock_logger.warning.assert_called_once()


class TestConvenienceFunctions:
    """测试便捷函数"""

    def test_create_data_contract(self):
        """测试创建数据契约便捷函数"""
        contract = create_data_contract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3"],
            validation_rules={"field1": {"type": "string"}},
        )

        assert contract.name == "test_contract"
        assert contract.version == "1.0"
        assert contract.required_fields == ["field1", "field2"]
        assert contract.optional_fields == ["field3"]
        assert contract.validation_rules == {"field1": {"type": "string"}}

    def test_create_data_contract_minimal(self):
        """测试创建最小数据契约"""
        contract = create_data_contract(
            name="minimal_contract", version="1.0", required_fields=["field1"],
        )

        assert contract.name == "minimal_contract"
        assert contract.version == "1.0"
        assert contract.required_fields == ["field1"]
        assert contract.optional_fields == []
        assert contract.validation_rules == {}

    def test_get_validation_stats(self):
        """测试获取验证统计信息"""
        with patch.object(ValidationConfig, "is_enabled", return_value=True):
            with patch.object(ValidationConfig, "is_strict_mode", return_value=False):
                with patch.object(ValidationConfig, "get_timeout", return_value=2.0):
                    stats = get_validation_stats()

                    assert stats["enabled"] is True
                    assert stats["strict_mode"] is False
                    assert stats["timeout"] == 2.0
                    assert "total_validations" in stats
                    assert "failed_validations" in stats
                    assert "avg_validation_time" in stats


class TestIntegration:
    """集成测试"""

    def test_full_validation_flow(self):
        """测试完整的验证流程"""
        # 创建真实的契约
        contract = create_data_contract(
            name="user_contract",
            version="1.0",
            required_fields=["user_id", "name"],
            optional_fields=["email"],
        )

        with patch.object(ValidationConfig, "is_enabled", return_value=True):
            with patch.object(ValidationConfig, "is_strict_mode", return_value=False):

                @validate_input_contract(contract)
                @validate_output_contract(contract)
                def process_user(user_data: dict) -> dict:
                    return {
                        "user_id": user_data["user_id"],
                        "name": user_data["name"],
                        "processed": True,
                    }

                # 这个测试需要真实的契约验证逻辑
                # 这里只测试装饰器不会破坏函数执行
                result = process_user({"user_id": 123, "name": "test"})
                assert result["processed"] is True
