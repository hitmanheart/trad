"""
服务契约测试模块
基于ServiceContract创建自动化测试，验证服务接口的输入输出契约一致性
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from unittest.mock import Mock, patch

from .contracts import ServiceContract, ValidationLevel
from .validation_decorators import ContractValidationResult


class TestExecutionMode(Enum):
    """测试执行模式"""

    SYNC = "sync"
    ASYNC = "async"
    BOTH = "both"


class ContractTestType(Enum):
    """契约测试类型"""

    INPUT_VALIDATION = "input_validation"
    OUTPUT_VALIDATION = "output_validation"
    BEHAVIOR_CONSISTENCY = "behavior_consistency"
    PERFORMANCE_CONTRACT = "performance_contract"
    ERROR_HANDLING = "error_handling"


@dataclass
class TestCase:
    """测试用例"""

    name: str
    input_data: dict[str, Any]
    expected_output: dict[str, Any] | None = None
    expected_errors: list[str] | None = None
    test_type: ContractTestType = ContractTestType.INPUT_VALIDATION
    timeout_ms: int = 5000
    description: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass
class ContractTestResult:
    """契约测试结果"""

    test_case_name: str
    test_type: ContractTestType
    passed: bool
    execution_time_ms: float
    validation_result: ContractValidationResult | None = None
    error_message: str | None = None
    actual_output: dict[str, Any] | None = None
    performance_metrics: dict[str, Any] = field(default_factory=dict)


class ServiceContractTester:
    """服务契约测试器"""

    def __init__(self, service_contract: ServiceContract):
        self.service_contract = service_contract
        self.test_cases: list[TestCase] = []
        self.test_results: list[ContractTestResult] = []
        self.mock_dependencies: dict[str, Mock] = {}

    def add_test_case(self, test_case: TestCase) -> None:
        """添加测试用例"""
        self.test_cases.append(test_case)

    def add_mock_dependency(self, dependency_name: str, mock_obj: Mock) -> None:
        """添加模拟依赖"""
        self.mock_dependencies[dependency_name] = mock_obj

    def generate_test_cases_from_contract(self) -> list[TestCase]:
        """从契约自动生成测试用例"""
        generated_cases = []

        # 生成输入验证测试用例
        if self.service_contract.input_contract:
            # 正常输入测试
            valid_input = self._generate_valid_input()
            generated_cases.append(
                TestCase(
                    name=f"{self.service_contract.service_name}_valid_input",
                    input_data=valid_input,
                    test_type=ContractTestType.INPUT_VALIDATION,
                    description="验证正常输入数据",
                )
            )

            # 边界值测试
            boundary_inputs = self._generate_boundary_inputs()
            for i, boundary_input in enumerate(boundary_inputs):
                generated_cases.append(
                    TestCase(
                        name=f"{self.service_contract.service_name}_boundary_{i}",
                        input_data=boundary_input,
                        test_type=ContractTestType.INPUT_VALIDATION,
                        description=f"边界值测试 {i + 1}",
                    )
                )

            # 异常输入测试
            invalid_inputs = self._generate_invalid_inputs()
            for i, invalid_input in enumerate(invalid_inputs):
                generated_cases.append(
                    TestCase(
                        name=f"{self.service_contract.service_name}_invalid_{i}",
                        input_data=invalid_input,
                        expected_errors=["输入验证失败"],
                        test_type=ContractTestType.INPUT_VALIDATION,
                        description=f"异常输入测试 {i + 1}",
                    )
                )

        # 生成性能契约测试用例
        if hasattr(self.service_contract, "performance_requirements"):
            perf_requirements = getattr(self.service_contract, "performance_requirements", {})
            max_response_time = perf_requirements.get("max_response_time_ms", 1000)

            generated_cases.append(
                TestCase(
                    name=f"{self.service_contract.service_name}_performance",
                    input_data=self._generate_valid_input(),
                    test_type=ContractTestType.PERFORMANCE_CONTRACT,
                    timeout_ms=max_response_time,
                    description="性能契约测试",
                )
            )

        return generated_cases

    def _generate_valid_input(self) -> dict[str, Any]:
        """生成有效输入数据"""
        if not self.service_contract.input_contract:
            return {}

        valid_data = {}
        for field_name, field_spec in self.service_contract.input_contract.fields.items():
            field_type = field_spec.get("type", "str")
            required = field_spec.get("required", False)

            if required:
                if field_type == "str":
                    valid_data[field_name] = "test_value"
                elif field_type == "int":
                    valid_data[field_name] = 42
                elif field_type == "float":
                    valid_data[field_name] = 3.14
                elif field_type == "bool":
                    valid_data[field_name] = True
                elif field_type == "list":
                    valid_data[field_name] = ["item1", "item2"]
                elif field_type == "dict":
                    valid_data[field_name] = {"key": "value"}

        return valid_data

    def _generate_boundary_inputs(self) -> list[dict[str, Any]]:
        """生成边界值输入"""
        boundary_cases = []

        if not self.service_contract.input_contract:
            return boundary_cases

        for field_name, field_spec in self.service_contract.input_contract.fields.items():
            field_type = field_spec.get("type", "str")
            constraints = field_spec.get("constraints", {})

            if field_type in ["int", "float"]:
                min_val = constraints.get("min_value")
                max_val = constraints.get("max_value")

                if min_val is not None:
                    boundary_data = self._generate_valid_input()
                    boundary_data[field_name] = min_val
                    boundary_cases.append(boundary_data)

                if max_val is not None:
                    boundary_data = self._generate_valid_input()
                    boundary_data[field_name] = max_val
                    boundary_cases.append(boundary_data)

            elif field_type == "str":
                min_length = constraints.get("min_length")
                max_length = constraints.get("max_length")

                if min_length is not None:
                    boundary_data = self._generate_valid_input()
                    boundary_data[field_name] = "x" * min_length
                    boundary_cases.append(boundary_data)

                if max_length is not None:
                    boundary_data = self._generate_valid_input()
                    boundary_data[field_name] = "x" * max_length
                    boundary_cases.append(boundary_data)

        return boundary_cases

    def _generate_invalid_inputs(self) -> list[dict[str, Any]]:
        """生成无效输入数据"""
        invalid_cases = []

        if not self.service_contract.input_contract:
            return invalid_cases

        # 缺少必需字段
        required_fields = [
            name
            for name, spec in self.service_contract.input_contract.fields.items()
            if spec.get("required", False)
        ]

        if required_fields:
            for field_name in required_fields:
                invalid_data = self._generate_valid_input()
                if field_name in invalid_data:
                    del invalid_data[field_name]
                invalid_cases.append(invalid_data)

        # 类型错误
        for field_name, field_spec in self.service_contract.input_contract.fields.items():
            field_type = field_spec.get("type", "str")
            invalid_data = self._generate_valid_input()

            if field_type == "int":
                invalid_data[field_name] = "not_an_integer"
            elif field_type == "float":
                invalid_data[field_name] = "not_a_float"
            elif field_type == "bool":
                invalid_data[field_name] = "not_a_boolean"
            elif field_type == "list":
                invalid_data[field_name] = "not_a_list"
            elif field_type == "dict":
                invalid_data[field_name] = "not_a_dict"

            invalid_cases.append(invalid_data)

        return invalid_cases

    async def run_tests(
        self, target_function: Callable, execution_mode: TestExecutionMode = TestExecutionMode.SYNC
    ) -> list[ContractTestResult]:
        """运行契约测试"""
        self.test_results.clear()

        # 如果没有测试用例，自动生成
        if not self.test_cases:
            self.test_cases = self.generate_test_cases_from_contract()

        for test_case in self.test_cases:
            try:
                result = await self._run_single_test(test_case, target_function, execution_mode)
                self.test_results.append(result)
            except Exception as e:
                error_result = ContractTestResult(
                    test_case_name=test_case.name,
                    test_type=test_case.test_type,
                    passed=False,
                    execution_time_ms=0,
                    error_message=f"测试执行异常: {e}",
                )
                self.test_results.append(error_result)

        return self.test_results

    async def _run_single_test(
        self, test_case: TestCase, target_function: Callable, execution_mode: TestExecutionMode
    ) -> ContractTestResult:
        """运行单个测试用例"""
        start_time = time.time()

        try:
            # 应用模拟依赖
            with patch.dict("sys.modules", self.mock_dependencies):
                # 根据执行模式调用函数
                async_mode = TestExecutionMode.ASYNC
                if execution_mode == async_mode and asyncio.iscoroutinefunction(target_function):
                    actual_output = await asyncio.wait_for(
                        target_function(**test_case.input_data), timeout=test_case.timeout_ms / 1000
                    )
                else:
                    actual_output = target_function(**test_case.input_data)

            execution_time = (time.time() - start_time) * 1000

            # 验证结果
            validation_result = self._validate_test_result(test_case, actual_output, execution_time)

            return ContractTestResult(
                test_case_name=test_case.name,
                test_type=test_case.test_type,
                passed=validation_result.is_valid,
                execution_time_ms=execution_time,
                validation_result=validation_result,
                actual_output=actual_output,
                performance_metrics={
                    "execution_time_ms": execution_time,
                    "timeout_ms": test_case.timeout_ms,
                    "performance_ratio": execution_time / test_case.timeout_ms,
                },
            )

        except asyncio.TimeoutError:
            execution_time = (time.time() - start_time) * 1000
            return ContractTestResult(
                test_case_name=test_case.name,
                test_type=test_case.test_type,
                passed=False,
                execution_time_ms=execution_time,
                error_message=f"测试超时: {test_case.timeout_ms}ms",
            )
        except Exception as e:
            execution_time = (time.time() - start_time) * 1000
            return ContractTestResult(
                test_case_name=test_case.name,
                test_type=test_case.test_type,
                passed=False,
                execution_time_ms=execution_time,
                error_message=f"测试执行失败: {e}",
            )

    def _validate_test_result(
        self, test_case: TestCase, actual_output: Any, execution_time: float
    ) -> ContractValidationResult:
        """验证测试结果"""
        errors = []
        warnings = []

        # 输出契约验证
        if (
            test_case.test_type == ContractTestType.OUTPUT_VALIDATION
            and self.service_contract.output_contract
        ):
            output_validation = self.service_contract.output_contract.validate_data(actual_output)
            if not output_validation.is_valid:
                errors.extend(output_validation.errors)
            warnings.extend(output_validation.warnings)

        # 性能契约验证
        if test_case.test_type == ContractTestType.PERFORMANCE_CONTRACT:
            if execution_time > test_case.timeout_ms:
                timeout_limit = test_case.timeout_ms
                error_msg = (
                    f"性能契约违反: 执行时间 {execution_time:.2f}ms 超过限制 {timeout_limit}ms"
                )
                errors.append(error_msg)
            elif execution_time > test_case.timeout_ms * 0.8:
                timeout_limit = test_case.timeout_ms
                warning_msg = (
                    f"性能警告: 执行时间 {execution_time:.2f}ms 接近限制 {timeout_limit}ms"
                )
                warnings.append(warning_msg)

        # 预期输出验证
        if test_case.expected_output is not None:
            if actual_output != test_case.expected_output:
                errors.append(f"输出不匹配: 期望 {test_case.expected_output}, 实际 {actual_output}")

        # 预期错误验证
        if test_case.expected_errors:
            # 这里需要根据实际的错误处理机制来验证
            pass

        return ContractValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            validation_level=ValidationLevel.STRICT if errors else ValidationLevel.BASIC,
            execution_time_ms=execution_time,
        )

    def get_test_summary(self) -> dict[str, Any]:
        """获取测试摘要"""
        if not self.test_results:
            return {"message": "尚未运行测试"}

        total_tests = len(self.test_results)
        passed_tests = sum(1 for result in self.test_results if result.passed)
        failed_tests = total_tests - passed_tests

        total_execution_time = sum(result.execution_time_ms for result in self.test_results)
        avg_execution_time = total_execution_time / total_tests

        test_types_summary = {}
        for test_type in ContractTestType:
            type_results = [r for r in self.test_results if r.test_type == test_type]
            if type_results:
                type_passed = sum(1 for r in type_results if r.passed)
                test_types_summary[test_type.value] = {
                    "total": len(type_results),
                    "passed": type_passed,
                    "failed": len(type_results) - type_passed,
                    "pass_rate": type_passed / len(type_results) * 100,
                }

        return {
            "service_name": self.service_contract.service_name,
            "total_tests": total_tests,
            "passed_tests": passed_tests,
            "failed_tests": failed_tests,
            "pass_rate": passed_tests / total_tests * 100,
            "average_execution_time_ms": avg_execution_time,
            "test_types_summary": test_types_summary,
            "failed_test_details": [
                {
                    "name": result.test_case_name,
                    "type": result.test_type.value,
                    "error": result.error_message,
                }
                for result in self.test_results
                if not result.passed
            ],
        }


# 便捷函数
def create_service_contract_test(service_contract: ServiceContract) -> ServiceContractTester:
    """创建服务契约测试器"""
    return ServiceContractTester(service_contract)


def run_contract_tests_for_service(
    service_contract: ServiceContract,
    target_function: Callable,
    custom_test_cases: list[TestCase] | None = None,
) -> dict[str, Any]:
    """为服务运行契约测试的便捷函数"""
    tester = ServiceContractTester(service_contract)

    if custom_test_cases:
        for test_case in custom_test_cases:
            tester.add_test_case(test_case)

    # 同步运行测试
    import asyncio

    asyncio.run(tester.run_tests(target_function))

    return tester.get_test_summary()
