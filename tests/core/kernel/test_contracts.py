"""contracts模块测试

测试 데이터契约和服务契约的各种功能，包括：
- DataContract의 필드 검증, 제약 검증, 비즈니스 규칙 검증
- ServiceContract의 입력 출력 검증
- 계약의 직렬화 및 역직렬화
- 복잡한 검증 규칙과 제약 조건"""

from datetime import datetime, timedelta

from zcore.kernel.contracts import (
    ContractStatus,
    DataContract,
    ServiceContract,
)


class TestDataContractValidation:
    """테스트 데이터 계약 검증 기능"""

    def test_validate_required_fields_missing(self):
        """테스트 필수 필드 누락 검증"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3"],
        )

        result = contract.validate_data({"field1": "value1"})

        assert not result.is_valid
        assert "필수 필드 누락: field2" in result.errors

    def test_validate_required_fields_null(self):
        """테스트 필수 필드가 None인 검증"""
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1", "field2"]
        )

        result = contract.validate_data({"field1": "value1", "field2": None})

        assert not result.is_valid
        assert "필수 필드가 None인 경우: field2" in result.errors

    def test_validate_unknown_fields_warning(self):
        """테스트 알 수 없는 필드 경고"""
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
        assert "알 수 없는 필드: unknown_field" in result.warnings

    def test_validate_field_type_error(self):
        """테스트 필드 타입 검증 오류"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1"],
            validation_rules={"field1": {"type": int}},
        )

        result = contract.validate_data({"field1": "not_an_int"})

        assert not result.is_valid
        assert "필드 field1 타입 오류" in result.errors[0]

    def test_validate_field_length_constraints(self):
        """테스트 필드 길이 제약 검증"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            validation_rules={"field1": {"min_length": 5}, "field2": {"max_length": 10}},
        )

        result = contract.validate_data(
            {
                "field1": "abc",  # 길이 부족
                "field2": "this_is_too_long",  # 길이 초과
            }
        )

        assert not result.is_valid
        assert any("길이 부족" in error for error in result.errors)
        assert any("길이 초과" in error for error in result.errors)

    def test_validate_field_value_range(self):
        """테스트 필드 값 범위 검증"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            validation_rules={"field1": {"min_value": 10}, "field2": {"max_value": 100}},
        )

        result = contract.validate_data(
            {
                "field1": 5,  # 값이 작음
                "field2": 150,  # 값이 큼
            }
        )

        assert not result.is_valid
        assert any("값이 작음" in error for error in result.errors)
        assert any("값이 큼" in error for error in result.errors)

    def test_validate_field_allowed_values(self):
        """테스트 필드 허용 값 검증"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["status"],
            validation_rules={"status": {"allowed_values": ["active", "inactive", "pending"]}},
        )

        result = contract.validate_data({"status": "invalid_status"})

        assert not result.is_valid
        assert "값이 허용 값에 포함되지 않음" in result.errors[0]


class TestDataContractConstraints:
    """테스트 데이터 계약 제약 조건"""

    def test_conditional_required_constraint(self):
        """테스트 조건 필드 필수 제약"""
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

        # type=user일 때, email은 필수입니다.
        result = contract.validate_data({"type": "user"})

        assert not result.is_valid
        assert "필수 필드 누락: email" in result.errors[0]

        # type이 user가 아닐 때, email은 필수 아닙니다.
        result = contract.validate_data({"type": "admin"})
        assert result.is_valid

    def test_cross_field_comparison_constraint(self):
        """테스트 필드 간 비교 제약"""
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
        assert "필드 간 검증 실패" in result.errors[0]

    def test_sum_validation_constraint(self):
        """테스트 합계 검증 제약"""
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

        # 합계가 예상 값과 다릅니다.
        result = contract.validate_data(
            {
                "part1": 30,
                "part2": 40,
                "part3": 25,  # 총합 95, 100과 다름
            }
        )

        assert not result.is_valid
        assert "합계 검증 실패" in result.errors[0]

        # 허용 범위 내 합계
        result = contract.validate_data(
            {
                "part1": 30,
                "part2": 40,
                "part3": 30,  # 총합 100, 예상 값과 같음
            }
        )

        assert result.is_valid


class TestDataContractBusinessRules:
    """테스트 데이터 계약 비즈니스 규칙"""

    def test_range_check_business_rule(self):
        """테스트 범위 검사 비즈니스 규칙"""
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
        assert "최대값 초과" in result.errors[0]

    def test_pattern_match_business_rule(self):
        """테스트 패턴 매칭 비즈니스 규칙"""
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
        assert "패턴 미일치" in result.errors[0]

        # 유효한 이메일 형식
        result = contract.validate_data({"email": "test@example.com"})
        assert result.is_valid

    def test_custom_function_business_rule(self):
        """테스트 사용자 정의 함수 비즈니스 규칙"""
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
        assert "사용자 정의 함수 검증 미구현" in result.errors[0]


class TestDataContractProperties:
    """테스트 데이터 계약 속성 및 메서드"""

    def test_is_expired_property(self):
        """테스트 계약 만료 검사"""
        # 만료되지 않은 계약
        future_time = datetime.utcnow() + timedelta(hours=1)
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1"], expires_at=future_time
        )
        assert not contract.is_expired

        # 만료된 계약
        past_time = datetime.utcnow() - timedelta(hours=1)
        contract = DataContract(
            name="test_contract", version="1.0", required_fields=["field1"], expires_at=past_time
        )
        assert contract.is_expired

        # 만료 시간이 없는 계약
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])
        assert not contract.is_expired

    def test_all_fields_property(self):
        """테스트 모든 필드 속성"""
        contract = DataContract(
            name="test_contract",
            version="1.0",
            required_fields=["field1", "field2"],
            optional_fields=["field3", "field4"],
        )

        all_fields = contract.all_fields
        assert set(all_fields) == {"field1", "field2", "field3", "field4"}

    def test_to_dict_method(self):
        """테스트 딕셔너리로 변환 메서드"""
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
    """테스트 서비스 계약 기능"""

    def test_service_contract_creation(self):
        """테스트 서비스 계약 생성"""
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
        """테스트 계약이 있는 입력 검증"""
        input_contract = DataContract(
            name="input_contract", version="1.0", required_fields=["param1", "param2"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            input_contract=input_contract,
        )

        # 유효한 입력
        result = service_contract.validate_input({"param1": "value1", "param2": "value2"})
        assert result.is_valid

        # 유효하지 않은 입력(필드 누락)
        result = service_contract.validate_input({"param1": "value1"})
        assert not result.is_valid
        assert "필수 필드 누락: param2" in result.errors

    def test_validate_input_without_contract(self):
        """테스트 계약이 없는 입력 검증"""
        service_contract = ServiceContract(
            service_name="TestService", method_name="test_method", version="1.0"
        )

        result = service_contract.validate_input({"any": "data"})
        assert result.is_valid
        assert result.validator_name == "ServiceContract:TestService.test_method:input"

    def test_validate_output_with_contract(self):
        """테스트 계약이 있는 출력 검증"""
        output_contract = DataContract(
            name="output_contract", version="1.0", required_fields=["result", "status"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            output_contract=output_contract,
        )

        # 유효한 출력
        result = service_contract.validate_output({"result": "success", "status": "ok"})
        assert result.is_valid

        # 유효하지 않은 출력(필드 누락)
        result = service_contract.validate_output({"result": "success"})
        assert not result.is_valid
        assert "필수 필드 누락: status" in result.errors

    def test_validate_error_with_contract(self):
        """테스트 계약이 있는 오류 검증"""
        error_contract = DataContract(
            name="error_contract", version="1.0", required_fields=["error_code", "error_message"]
        )

        service_contract = ServiceContract(
            service_name="TestService",
            method_name="test_method",
            version="1.0",
            error_contract=error_contract,
        )

        # 유효한 오류 데이터
        result = service_contract.validate_error(
            {"error_code": "E001", "error_message": "Test error"}
        )
        assert result.is_valid

        # 유효하지 않은 오류 데이터
        result = service_contract.validate_error({"error_code": "E001"})
        assert not result.is_valid
        assert "필수 필드 누락: error_message" in result.errors

    def test_service_contract_to_dict(self):
        """테스트 서비스 계약을 딕셔너리로 변환"""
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
    """테스트 검증 도우미 메서드"""

    def test_evaluate_constraint(self):
        """테스트 제약 조건 평가"""
        contract = DataContract(name="test_contract", version="1.0", required_fields=["field1"])

        # 단순화된 구현은 항상 True를 반환합니다.
        result = contract._evaluate_constraint({"field1": "value"}, "any_constraint")
        assert result is True


class TestComplexValidationScenarios:
    """테스트 복잡한 검증 시나리오"""

    def test_comprehensive_data_validation(self):
        """테스트 종합 데이터 검증"""
        contract = DataContract(
            name="user_profile_contract",
            version="1.0",
            description="사용자 프로필 계약",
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

        # 완전히 유효한 데이터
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

        # 다양한 오류가 포함된 데이터
        invalid_data = {
            "user_id": -1,  # min_value 위반
            "username": "ab",  # min_length 위반
            "email": "invalid-email",  # pattern 위반
            "age": 200,  # max_value 위반
            "unknown_field": "value",  # 알 수 없는 필드
        }

        result = contract.validate_data(invalid_data)
        assert not result.is_valid
        assert len(result.errors) >= 4  # 최소 4개의 오류
        assert len(result.warnings) >= 1  # 최소 1개의 경고(알 수 없는 필드)
