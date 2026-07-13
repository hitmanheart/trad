"""contracts模块测试

测试数据契约和服务契约的各种功能，包括：
- DataContract 的字段校验、约束校验、业务规则校验
- ServiceContract 的输入输出校验
- 契约的序列化与反序列化
- 复杂校验规则与约束条件"""

from collections.abc import Mapping
from datetime import timedelta
from typing import get_args, get_origin, get_type_hints

from share.utils.utc_time import utc_now
from zcore.kernel.contracts import (
    ContractStatus,
    DataContract,
    JsonDict,
    ServiceContract,
)
from zcore.kernel.contracts_validation.business_rule_validator import (
    BusinessRuleValidator,
    RuleValidator,
    validate_rule,
)
from zcore.kernel.contracts_validation.constraint_validator import ConstraintValidator
from zcore.kernel.contracts_validation.field_validators import FieldValidator


def _assert_mapping_str_object(annotation: object) -> None:
    assert get_origin(annotation) is Mapping
    assert get_args(annotation) == (str, object)


def test_contracts_validation_helpers_do_not_regress_to_dynamic_any() -> None:
    data_contract_hints = get_type_hints(DataContract)
    validate_hints = get_type_hints(DataContract.validate_data)
    field_hints_contract = get_type_hints(DataContract._validate_field)
    constraints_hints = get_type_hints(DataContract._validate_constraints)
    data_to_dict_hints = get_type_hints(DataContract.to_dict)
    service_validate_hints = get_type_hints(ServiceContract.validate_input)
    service_to_dict_hints = get_type_hints(ServiceContract.to_dict)
    field_hints = get_type_hints(FieldValidator.validate_field_comparison)
    sum_hints = get_type_hints(FieldValidator.validate_sum_validation)
    validate_rule_hints = get_type_hints(validate_rule)
    business_hints = get_type_hints(BusinessRuleValidator.validate_business_rules)
    register_hints = get_type_hints(ConstraintValidator.register_custom_validator)

    assert data_contract_hints["schema"] == JsonDict
    assert data_contract_hints["validation_rules"] == dict[str, JsonDict]
    assert data_contract_hints["constraints"] == JsonDict
    _assert_mapping_str_object(validate_hints["data"])
    _assert_mapping_str_object(field_hints_contract["rules"])
    _assert_mapping_str_object(constraints_hints["data"])
    assert data_to_dict_hints["return"] == JsonDict
    _assert_mapping_str_object(service_validate_hints["input_data"])
    assert service_to_dict_hints["return"] == JsonDict
    _assert_mapping_str_object(field_hints["data"])
    _assert_mapping_str_object(field_hints["rule"])
    _assert_mapping_str_object(sum_hints["data"])
    _assert_mapping_str_object(sum_hints["rule"])
    assert validate_rule_hints["rule"] == Mapping[str, object] | None
    assert validate_rule_hints["data"] == Mapping[str, object] | None
    _assert_mapping_str_object(business_hints["data"])
    assert register_hints["validator"] == RuleValidator


class TestDataContractValidation:
    """测试数据契约校验功能"""

    def test_validate_required_fields_missing(self) -> None:
        """测试缺少必填字段"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3"],
        )

        result = contract.validate_data({"field1": "value1"})

        assert not result.is_valid
        assert "缺少必填字段: field2" in result.errors

    def test_validate_required_fields_null(self) -> None:
        """测试必填字段为 None"""
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1", "field2"]
        )

        result = contract.validate_data({"field1": "value1", "field2": None})

        assert not result.is_valid
        assert "必填字段不能为 None: field2" in result.errors

    def test_validate_unknown_fields_warning(self) -> None:
        """测试未声明字段警告"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1"],
            optional_fields=["field2"],
        )

        result = contract.validate_data(
            {"field1": "value1", "field2": "value2", "unknown_field": "value3"}
        )

        assert result.is_valid
        assert "存在未声明字段: unknown_field" in result.warnings

    def test_validate_field_type_error(self) -> None:
        """测试字段类型校验错误"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1"],
            validation_rules={"field1": {"type": int}},
        )

        result = contract.validate_data({"field1": "not_an_int"})

        assert not result.is_valid
        assert "字段 field1 类型错误" in result.errors[0]

    def test_validate_field_tuple_type_rule_keeps_legacy_behavior(self) -> None:
        """测试 tuple 类型规则仍按历史 isinstance 语义工作"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1"],
            validation_rules={"field1": {"type": (str, int)}},
        )

        assert contract.validate_data({"field1": "value"}).is_valid
        assert contract.validate_data({"field1": 1}).is_valid
        result = contract.validate_data({"field1": 1.5})
        assert not result.is_valid
        assert "字段 field1 类型错误" in result.errors[0]

    def test_validate_field_length_constraints(self) -> None:
        """测试字段长度约束"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            validation_rules={"field1": {"min_length": 5}, "field2": {"max_length": 10}},
        )

        result = contract.validate_data(
            {
                "field1": "abc",  # 长度不足
                "field2": "this_is_too_long",  # 长度超限
            }
        )

        assert not result.is_valid
        assert any("长度不足" in error for error in result.errors)
        assert any("长度超出限制" in error for error in result.errors)

    def test_validate_field_value_range(self) -> None:
        """测试字段取值范围"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            validation_rules={"field1": {"min_value": 10}, "field2": {"max_value": 100}},
        )

        result = contract.validate_data(
            {
                "field1": 5,  # 值过小
                "field2": 150,  # 值过大
            }
        )

        assert not result.is_valid
        assert any("值过小" in error for error in result.errors)
        assert any("值过大" in error for error in result.errors)

    def test_validate_field_allowed_values(self) -> None:
        """测试字段允许值校验"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["status"],
            validation_rules={"status": {"allowed_values": ["active", "inactive", "pending"]}},
        )

        result = contract.validate_data({"status": "invalid_status"})

        assert not result.is_valid
        assert "字段值不在允许范围内" in result.errors[0]


class TestDataContractConstraints:
    """测试数据契约约束条件"""

    def test_conditional_required_constraint(self) -> None:
        """测试条件必填字段约束"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["type"],
            optional_fields=["email", "phone"],
            constraints={
                "conditional_required": {
                    "condition_field": "type",
                    "condition_value": "user",
                    "required_fields": ["email"],
                }
            },
        )

        # 当 type=user 时，email 为必填字段。
        result = contract.validate_data({"type": "user"})

        assert not result.is_valid
        assert "缺少必填字段: email" in result.errors[0]

        # 当 type 不是 user 时，email 不是必填字段。
        result = contract.validate_data({"type": "admin"})
        assert result.is_valid

    def test_cross_field_comparison_constraint(self) -> None:
        """测试字段间比较约束"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["start_date", "end_date"],
            constraints={
                "cross_field_validation": {
                    "rules": [
                        {
                            "type": "field_comparison",
                            "field1": "start_date",
                            "field2": "end_date",
                            "operator": "<",
                        }
                    ]
                }
            },
        )

        result = contract.validate_data(
            {
                "start_date": "2023-12-31",
                "end_date": "2023-01-01",  # end_date < start_date
            }
        )

        assert not result.is_valid
        assert "字段间校验失败" in result.errors[0]

    def test_sum_validation_constraint(self) -> None:
        """测试合计校验约束"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["part1", "part2", "part3"],
            constraints={
                "cross_field_validation": {
                    "rules": [
                        {
                            "type": "sum_validation",
                            "fields": ["part1", "part2", "part3"],
                            "expected_sum": 100,
                            "tolerance": 1,
                        }
                    ]
                }
            },
        )

        # 合计值与预期不一致。
        result = contract.validate_data(
            {
                "part1": 30,
                "part2": 40,
                "part3": 25,  # 总和 95，与 100 不一致
            }
        )

        assert not result.is_valid
        assert "合计校验失败" in result.errors[0]

        # 合计值在允许范围内
        result = contract.validate_data(
            {
                "part1": 30,
                "part2": 40,
                "part3": 30,  # 总和 100，等于预期
            }
        )

        assert result.is_valid


class TestDataContractBusinessRules:
    """测试数据契约业务规则"""

    def test_range_check_business_rule(self) -> None:
        """测试范围校验业务规则"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["score"],
            constraints={
                "business_rules": {
                    "rules": [
                        {"type": "range_check", "field": "score", "min_value": 0, "max_value": 100}
                    ]
                }
            },
        )

        result = contract.validate_data({"score": 150})

        assert not result.is_valid
        assert "超过最大值" in result.errors[0]

    def test_pattern_match_business_rule(self) -> None:
        """测试模式匹配业务规则"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["email"],
            constraints={
                "business_rules": {
                    "rules": [
                        {
                            "type": "pattern_match",
                            "field": "email",
                            "pattern": r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$",
                        }
                    ]
                }
            },
        )

        result = contract.validate_data({"email": "invalid-email"})

        assert not result.is_valid
        assert "模式不匹配" in result.errors[0]

        # 有效的邮箱格式
        result = contract.validate_data({"email": "test@example.com"})
        assert result.is_valid

    def test_custom_function_business_rule(self) -> None:
        """测试自定义函数业务规则"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1"],
            constraints={
                "business_rules": {
                    "rules": [{"type": "custom_function", "function": "validate_custom_logic"}]
                }
            },
        )

        result = contract.validate_data({"field1": "value"})

        assert not result.is_valid
        assert "自定义函数校验尚未实现" in result.errors[0]


class TestDataContractProperties:
    """测试数据契约属性与方法"""

    def test_is_expired_property(self) -> None:
        """测试契约是否过期"""
        # 未过期契约
        future_time = utc_now() + timedelta(hours=1)
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1"], expires_at=future_time
        )
        assert not contract.is_expired

        # 已过期契约
        past_time = utc_now() - timedelta(hours=1)
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1"], expires_at=past_time
        )
        assert contract.is_expired

        # 未设置过期时间的契约
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])
        assert not contract.is_expired

    def test_all_fields_property(self) -> None:
        """测试 all_fields 属性"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3", "field4"],
        )

        all_fields = contract.all_fields
        assert set(all_fields) == {"field1", "field2", "field3", "field4"}

    def test_to_dict_method(self) -> None:
        """测试 to_dict 方法"""
        expires_at = utc_now() + timedelta(hours=1)
        contract = DataContract(
            name="test_contract",
            version="1.0",
            description="Test contract",
            required_fields=["field1"],
            optional_fields=["field2"],
            validation_rules={"field1": {"type": str}},
            constraints={"test": "constraint"},
            created_by="test_user",
            tags=["test", "contract"],
            status=ContractStatus.VALID,
            expires_at=expires_at,
        )

        contract_dict = contract.to_dict()

        assert contract_dict["name"] == "test_contract"
        assert contract_dict["version"] == "1.0"
        assert contract_dict["description"] == "Test contract"
        assert contract_dict["required_fields"] == ["field1"]
        assert contract_dict["optional_fields"] == ["field2"]
        assert contract_dict["validation_rules"] == {"field1": {"type": str}}
        assert contract_dict["constraints"] == {"test": "constraint"}
        assert contract_dict["created_by"] == "test_user"
        assert contract_dict["tags"] == ["test", "contract"]
        assert contract_dict["status"] == "valid"
        assert contract_dict["expires_at"] == expires_at.isoformat()


class TestServiceContract:
    """测试服务契约功能"""

    def test_service_contract_creation(self) -> None:
        """测试服务契约创建"""
        input_contract = DataContract(
            name="input_contract", version="1.0", required_fields=["param1"]
        )

        output_contract = DataContract(
            name="output_contract", version="1.0", required_fields=["result"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            description="Test service contract",
            input_contract=input_contract,
            output_contract=output_contract,
            is_async=True,
            timeout_seconds=30,
            retry_count=3,
            tags=["test", "service"],
        )

        assert service_contract.service_name == "TestService"
        assert service_contract.method_name == "test_method"
        assert service_contract.full_name == "TestService.test_method"
        assert service_contract.is_async is True
        assert service_contract.timeout_seconds == 30
        assert service_contract.retry_count == 3
        assert service_contract.tags == ["test", "service"]

    def test_validate_input_with_contract(self) -> None:
        """测试带输入契约的校验"""
        input_contract = DataContract(
            name="input_contract", version="1.0", required_fields=["param1", "param2"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            input_contract=input_contract,
        )

        # 有效输入
        result = service_contract.validate_input({"param1": "value1", "param2": "value2"})
        assert result.is_valid

        # 无效输入（缺字段）
        result = service_contract.validate_input({"param1": "value1"})
        assert not result.is_valid
        assert "缺少必填字段: param2" in result.errors

    def test_validate_input_without_contract(self) -> None:
        """测试无输入契约时的校验"""
        service_contract = ServiceContract(
            service_name="TestService", method_name="test_method", version="1.0"
        )

        result = service_contract.validate_input({"any": "data"})
        assert result.is_valid
        assert result.validator_name == "ServiceContract:TestService.test_method:input"

    def test_validate_output_with_contract(self) -> None:
        """测试带输出契约的校验"""
        output_contract = DataContract(
            name="output_contract", version="1.0", required_fields=["result", "status"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            output_contract=output_contract,
        )

        # 有效输出
        result = service_contract.validate_output({"result": "success", "status": "ok"})
        assert result.is_valid

        # 无效输出（缺字段）
        result = service_contract.validate_output({"result": "success"})
        assert not result.is_valid
        assert "缺少必填字段: status" in result.errors

    def test_validate_error_with_contract(self) -> None:
        """测试带错误契约的校验"""
        error_contract = DataContract(
            name="error_contract", version="1.0", required_fields=["error_code", "error_message"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            error_contract=error_contract,
        )

        # 有效错误数据
        result = service_contract.validate_error(
            {"error_code": "E001", "error_message": "Test error"}
        )
        assert result.is_valid

        # 无效错误数据
        result = service_contract.validate_error({"error_code": "E001"})
        assert not result.is_valid
        assert "缺少必填字段: error_message" in result.errors

    def test_service_contract_to_dict(self) -> None:
        """测试服务契约转字典"""
        input_contract = DataContract(
            name="input_contract", version="1.0", required_fields=["param1"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            description="Test service",
            input_contract=input_contract,
            is_async=True,
            timeout_seconds=30,
            retry_count=2,
            tags=["test"],
        )

        contract_dict = service_contract.to_dict()

        assert contract_dict["service_name"] == "TestService"
        assert contract_dict["method_name"] == "test_method"
        assert contract_dict["version"] == "1.0"
        assert contract_dict["description"] == "Test service"
        assert contract_dict["input_contract"] is not None
        assert contract_dict["output_contract"] is None
        assert contract_dict["error_contract"] is None
        assert contract_dict["is_async"] is True
        assert contract_dict["timeout_seconds"] == 30
        assert contract_dict["retry_count"] == 2
        assert contract_dict["tags"] == ["test"]


class TestValidationHelpers:
    """测试校验辅助方法"""

    def test_evaluate_constraint(self) -> None:
        """测试约束条件求值"""
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])

        # 简化实现固定返回 True。
        result = contract._evaluate_constraint({"field1": "value"}, "any_constraint")
        assert result is True


class TestComplexValidationScenarios:
    """测试复杂校验场景"""

    def test_comprehensive_data_validation(self) -> None:
        """测试综合数据校验"""
        contract = DataContract(
            name="user_profile_contract",
            version="1.0",
            description="用户资料契约",
            required_fields=["user_id", "username", "email", "age"],
            optional_fields=["phone", "address"],
            validation_rules={
                "user_id": {"type": int, "min_value": 1},
                "username": {"type": str, "min_length": 3, "max_length": 20},
                "email": {"type": str},
                "age": {"type": int, "min_value": 0, "max_value": 150},
                "phone": {"type": str, "min_length": 10},
            },
            constraints={
                "conditional_required": {
                    "condition_field": "age",
                    "condition_value": 18,
                    "required_fields": ["phone"],
                },
                "business_rules": {
                    "rules": [
                        {
                            "type": "pattern_match",
                            "field": "email",
                            "pattern": r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$",
                        }
                    ]
                },
            },
        )

        # 完全有效的数据
        valid_data = {
            "user_id": 123,
            "username": "testuser",
            "email": "test@example.com",
            "age": 25,
            "phone": "1234567890",
            "address": "123 Test St",
        }

        result = contract.validate_data(valid_data)
        assert result.is_valid

        # 含多种错误的数据
        invalid_data = {
            "user_id": -1,  # 违反 min_value
            "username": "ab",  # 违反 min_length
            "email": "invalid-email",  # 违反 pattern
            "age": 200,  # 违反 max_value
            "unknown_field": "value",  # 未声明字段
        }

        result = contract.validate_data(invalid_data)
        assert not result.is_valid
        assert len(result.errors) >= 4  # 至少 4 个错误
        assert len(result.warnings) >= 1  # 至少 1 个警告（未声明字段）
