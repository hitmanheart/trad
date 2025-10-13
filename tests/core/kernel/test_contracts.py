"""contracts模块测试

测试数据契约和服务契约的各种功能，包括：
- DataContract的字段验证、约束验证、业务规则验�?- ServiceContract的输入输出验�?- 契约的序列化和反序列�?- 复杂验证规则和约束条�?"""

from datetime import datetime, timedelta

from zcore.kernel.contracts import (
    ContractStatus,
    DataContract,
    ServiceContract,
)


class TestDataContractValidation:
    """测试数据契约验证功能"""

    def test_validate_required_fields_missing(self):
        """测试缺少必需字段的验�?""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3"],
        )

        result = contract.validate_data({"field1": "value1"})

        assert not result.is_valid
        assert "缺少必需字段: field2" in result.errors

    def test_validate_required_fields_null(self):
        """测试必需字段为空的验�?""
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1", "field2"]
        )

        result = contract.validate_data({"field1": "value1", "field2": None})

        assert not result.is_valid
        assert "必需字段不能为空: field2" in result.errors

    def test_validate_unknown_fields_warning(self):
        """测试未知字段产生警告"""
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
        assert "发现未知字段: unknown_field" in result.warnings

    def test_validate_field_type_error(self):
        """测试字段类型验证错误"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1"],
            validation_rules={"field1": {"type": int}},
        )

        result = contract.validate_data({"field1": "not_an_int"})

        assert not result.is_valid
        assert "字段 field1 类型错误" in result.errors[0]

    def test_validate_field_length_constraints(self):
        """测试字段长度约束验证"""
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
        assert any("长度超限" in error for error in result.errors)

    def test_validate_field_value_range(self):
        """测试字段数值范围验�?""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            validation_rules={"field1": {"min_value": 10}, "field2": {"max_value": 100}},
        )

        result = contract.validate_data(
            {
                "field1": 5,  # 值过�?                "field2": 150,  # 值过�?            }
        )

        assert not result.is_valid
        assert any("值过�? in error for error in result.errors)
        assert any("值过�? in error for error in result.errors)

    def test_validate_field_allowed_values(self):
        """测试字段枚举值验�?""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["status"],
            validation_rules={"status": {"allowed_values": ["active", "inactive", "pending"]}},
        )

        result = contract.validate_data({"status": "invalid_status"})

        assert not result.is_valid
        assert "值不在允许范围内" in result.errors[0]


class TestDataContractConstraints:
    """测试数据契约约束条件"""

    def test_conditional_required_constraint(self):
        """测试条件必需字段约束"""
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

        # 当type=user时，email是必需�?        result = contract.validate_data({"type": "user"})

        assert not result.is_valid
        assert "条件必需字段缺失: email" in result.errors[0]

        # 当type不是user时，email不是必需�?        result = contract.validate_data({"type": "admin"})
        assert result.is_valid

    def test_cross_field_comparison_constraint(self):
        """测试跨字段比较约�?""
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
        assert "跨字段验证失�? in result.errors[0]

    def test_sum_validation_constraint(self):
        """测试求和验证约束"""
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

        # 求和不等于期望�?        result = contract.validate_data(
            {
                "part1": 30,
                "part2": 40,
                "part3": 25,  # 总和95，不等于100
            }
        )

        assert not result.is_valid
        assert "求和验证失败" in result.errors[0]

        # 求和在容差范围内
        result = contract.validate_data(
            {
                "part1": 30,
                "part2": 40,
                "part3": 30,  # 总和100，等于期望�?            }
        )

        assert result.is_valid


class TestDataContractBusinessRules:
    """测试数据契约业务规则"""

    def test_range_check_business_rule(self):
        """测试范围检查业务规�?""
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
        assert "大于最大�? in result.errors[0]

    def test_pattern_match_business_rule(self):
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
        assert "不匹配模�? in result.errors[0]

        # 有效邮箱格式
        result = contract.validate_data({"email": "test@example.com"})
        assert result.is_valid

    def test_custom_function_business_rule(self):
        """测试自定义函数业务规�?""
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
        assert "自定义函数验证暂未实�? in result.errors[0]


class TestDataContractProperties:
    """测试数据契约属性和方法"""

    def test_is_expired_property(self):
        """测试契约过期检�?""
        # 未过期的契约
        future_time = datetime.utcnow() + timedelta(hours=1)
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1"], expires_at=future_time
        )
        assert not contract.is_expired

        # 已过期的契约
        past_time = datetime.utcnow() - timedelta(hours=1)
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1"], expires_at=past_time
        )
        assert contract.is_expired

        # 无过期时间的契约
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])
        assert not contract.is_expired

    def test_all_fields_property(self):
        """测试所有字段属�?""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3", "field4"],
        )

        all_fields = contract.all_fields
        assert set(all_fields) == {"field1", "field2", "field3", "field4"}

    def test_to_dict_method(self):
        """测试转换为字典方�?""
        expires_at = datetime.utcnow() + timedelta(hours=1)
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

    def test_service_contract_creation(self):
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

    def test_validate_input_with_contract(self):
        """测试带契约的输入验证"""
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

        # 无效输入（缺少字段）
        result = service_contract.validate_input({"param1": "value1"})
        assert not result.is_valid
        assert "缺少必需字段: param2" in result.errors

    def test_validate_input_without_contract(self):
        """测试无契约的输入验证"""
        service_contract = ServiceContract(
            service_name="TestService", method_name="test_method", version="1.0"
        )

        result = service_contract.validate_input({"any": "data"})
        assert result.is_valid
        assert result.validator_name == "ServiceContract:TestService.test_method:input"

    def test_validate_output_with_contract(self):
        """测试带契约的输出验证"""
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

        # 无效输出（缺少字段）
        result = service_contract.validate_output({"result": "success"})
        assert not result.is_valid
        assert "缺少必需字段: status" in result.errors

    def test_validate_error_with_contract(self):
        """测试带契约的错误验证"""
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
        assert "缺少必需字段: error_message" in result.errors

    def test_service_contract_to_dict(self):
        """测试服务契约转换为字�?""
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
    """测试验证辅助方法"""

    def test_compare_values_operators(self):
        """测试值比较操作符"""
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])

        # 测试各种比较操作�?        assert contract._compare_values(5, 3, ">") is True
        assert contract._compare_values(5, 3, "<") is False
        assert contract._compare_values(5, 5, "==") is True
        assert contract._compare_values(5, 3, "!=") is True
        assert contract._compare_values(5, 5, ">=") is True
        assert contract._compare_values(3, 5, "<=") is True

        # 测试无效操作�?        assert contract._compare_values(5, 3, "invalid") is False

        # 测试类型错误
        assert contract._compare_values("string", 5, ">") is False

    def test_evaluate_constraint(self):
        """测试约束条件评估"""
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])

        # 简化实现总是返回True
        result = contract._evaluate_constraint({"field1": "value"}, "any_constraint")
        assert result is True


class TestComplexValidationScenarios:
    """测试复杂验证场景"""

    def test_comprehensive_data_validation(self):
        """测试综合数据验证"""
        contract = DataContract(
            name="user_profile_contract",
            version="1.0",
            description="用户档案契约",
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

        # 完全有效的数�?        valid_data = {
            "user_id": 123,
            "username": "testuser",
            "email": "test@example.com",
            "age": 25,
            "phone": "1234567890",
            "address": "123 Test St",
        }

        result = contract.validate_data(valid_data)
        assert result.is_valid

        # 包含多种错误的数�?        invalid_data = {
            "user_id": -1,  # 违反min_value
            "username": "ab",  # 违反min_length
            "email": "invalid-email",  # 违反pattern
            "age": 200,  # 违反max_value
            "unknown_field": "value",  # 未知字段
        }

        result = contract.validate_data(invalid_data)
        assert not result.is_valid
        assert len(result.errors) >= 4  # 至少4个错�?        assert len(result.warnings) >= 1  # 至少1个警告（未知字段�?
