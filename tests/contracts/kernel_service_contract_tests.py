"""服务契约测试模块
基于ServiceContract创建自动化测试，验证服务接口的输入输出契约一致性。
"""
# mypy: ignore-errors

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from unittest.mock import Mock, patch

from .contracts import ServiceContract
from .validation_decorators import ContractValidationResult

KERNEL_CONTRACT_TEST_EXECUTION_EXCEPTIONS = (
    AssertionError,
    AttributeError,
    KeyError,
    RuntimeError,
    TypeError,
    ValueError,
)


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
                ),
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
                    ),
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
                    ),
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
                ),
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

        # 缺少必填字段
        for field_name, field_spec in self.service_contract.input_contract.fields.items():
            if field_spec.get("required", False):
                invalid_data = self._generate_valid_input()
                if field_name in invalid_data:
                    del invalid_data[field_name]
                invalid_cases.append(invalid_data)

        # 类型错误
        for field_name, field_spec in self.service_contract.input_contract.fields.items():
            field_type = field_spec.get("type", "str")
            if field_type == "int":
                invalid_data = self._generate_valid_input()
                invalid_data[field_name] = "invalid_string"
                invalid_cases.append(invalid_data)
            elif field_type == "str":
                invalid_data = self._generate_valid_input()
                invalid_data[field_name] = 123  # 数字代替字符串
                invalid_cases.append(invalid_data)

        return invalid_cases

    async def run_tests(
        self,
        target_function: Callable,
        execution_mode: TestExecutionMode = TestExecutionMode.SYNC,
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
            except KERNEL_CONTRACT_TEST_EXECUTION_EXCEPTIONS as e:
                error_result = ContractTestResult(
                    test_case_name=test_case.name,
                    test_type=test_case.test_type,
                    passed=False,
                    execution_time_ms=0.0,
                    error_message=str(e),
                )
                self.test_results.append(error_result)

        return self.test_results

    async def _run_single_test(
        self,
        test_case: TestCase,
        target_function: Callable,
        execution_mode: TestExecutionMode,
    ) -> ContractTestResult:
        """运行单个测试用例"""
        start_time = time.time()

        try:
            # 应用mock依赖
            with patch.dict("sys.modules", self.mock_dependencies):
                if execution_mode == TestExecutionMode.ASYNC:
                    actual_output = await target_function(**test_case.input_data)
                else:
                    actual_output = target_function(**test_case.input_data)

            execution_time_ms = (time.time() - start_time) * 1000

            # 验证输出
            validation_result = None
            if self.service_contract.output_contract and actual_output:
                validation_result = self.service_contract.output_contract.validate_data(
                    actual_output,
                )

            # 检查性能要求
            performance_check = self._check_performance_requirements(test_case, execution_time_ms)

            # 检查错误
            error_check = self._check_expected_errors(test_case, actual_output)

            passed = True
            # 判断测试是否通过
            if validation_result and not validation_result.is_valid:
                passed = False
            if not performance_check:
                passed = False
            if not error_check:
                passed = False

            return ContractTestResult(
                test_case_name=test_case.name,
                test_type=test_case.test_type,
                passed=passed,
                execution_time_ms=execution_time_ms,
                validation_result=validation_result,
                actual_output=actual_output,
                performance_metrics={
                    "execution_time_ms": execution_time_ms,
                    "timeout_ms": test_case.timeout_ms,
                },
            )

        except KERNEL_CONTRACT_TEST_EXECUTION_EXCEPTIONS as e:
            execution_time_ms = (time.time() - start_time) * 1000

            # 如果预期有错误，检查是否匹配
            if test_case.expected_errors:
                error_message = str(e)
                expected_error_found = any(
                    expected_error in error_message for expected_error in test_case.expected_errors
                )
                return ContractTestResult(
                    test_case_name=test_case.name,
                    test_type=test_case.test_type,
                    passed=expected_error_found,
                    execution_time_ms=execution_time_ms,
                    error_message=error_message,
                )

            return ContractTestResult(
                test_case_name=test_case.name,
                test_type=test_case.test_type,
                passed=False,
                execution_time_ms=execution_time_ms,
                error_message=str(e),
            )

    def _check_performance_requirements(
        self,
        test_case: TestCase,
        execution_time_ms: float,
    ) -> bool:
        """检查性能要求"""
        if test_case.test_type == ContractTestType.PERFORMANCE_CONTRACT:
            return execution_time_ms <= test_case.timeout_ms
        return True

    def _check_expected_errors(
        self,
        test_case: TestCase,
        actual_output: dict[str, Any],
    ) -> bool:
        """检查错误"""
        if test_case.expected_errors:
            # 如果预期有错误但成功执行，则测试失败
            return False
        return True

    def get_test_summary(self) -> dict[str, Any]:
        """获取测试摘要"""
        if not self.test_results:
            return {"total": 0, "passed": 0, "failed": 0, "pass_rate": 0.0}

        total_tests = len(self.test_results)
        passed_tests = sum(1 for result in self.test_results if result.passed)
        failed_tests = total_tests - passed_tests

        return {
            "total": total_tests,
            "passed": passed_tests,
            "failed": failed_tests,
            "pass_rate": passed_tests / total_tests if total_tests > 0 else 0.0,
            "avg_execution_time_ms": (
                sum(result.execution_time_ms for result in self.test_results) / total_tests
                if total_tests > 0
                else 0.0
            ),
            "test_results": [
                {
                    "name": result.test_case_name,
                    "type": result.test_type.value,
                    "passed": result.passed,
                    "execution_time_ms": result.execution_time_ms,
                    "error_message": result.error_message,
                }
                for result in self.test_results
            ],
        }


def run_contract_tests(
    service_contract: ServiceContract,
    target_function: Callable,
    custom_test_cases: list[TestCase] | None = None,
    execution_mode: TestExecutionMode = TestExecutionMode.SYNC,
) -> dict[str, Any]:
    """运行契约测试的便捷函数"""
    tester = ServiceContractTester(service_contract)

    if custom_test_cases:
        for test_case in custom_test_cases:
            tester.add_test_case(test_case)

    # 运行测试
    if execution_mode == TestExecutionMode.ASYNC:
        asyncio.run(tester.run_tests(target_function, execution_mode))
    else:
        asyncio.run(tester.run_tests(target_function, execution_mode))

    return tester.get_test_summary()
