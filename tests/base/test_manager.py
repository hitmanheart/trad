"""测试管理器模块
提供测试环境的统一管理功能，包括测试环境设置、清理、结果记录等。
"""

import logging
from typing import Any

from .base_test_case import BaseTestCase
from .test_mixins import TestSetupMixin


class TestManager(TestSetupMixin):
    """测试管理器

    负责管理整个测试会话的生命周期，提供统一的测试环境管理功能
    """

    def setup_method(self):
        """初始化测试管理器 - 使用setup_method替代__init__"""
        self.logger = logging.getLogger(self.__class__.__name__)
        self.test_results: dict[str, Any] = {}
        self.failed_tests: list = []
        self.setup_complete = False

    def setup_test_environment(self) -> None:
        """设置测试环境"""
        if self.setup_complete:
            return

        try:
            # 调用父类的环境设置
            super().setup_test_environment()

            # 初始化测试结果记录
            self.test_results.clear()
            self.failed_tests.clear()

            self.setup_complete = True
            self.logger.info("测试环境设置完成")

        except Exception as e:
            self.logger.error(f"测试环境设置失败: {e}")
            raise

    def cleanup_test_environment(self) -> None:
        """清理测试环境"""
        try:
            # 调用父类的环境清理
            super().cleanup_test_environment()

            # 清理测试结果
            self.test_results.clear()
            self.failed_tests.clear()

            self.setup_complete = False
            self.logger.info("测试环境清理完成")

        except Exception as e:
            self.logger.error(f"测试环境清理失败: {e}")

    def record_test_result(
        self, test_name: str, result: str, duration: float = 0.0, **kwargs
    ) -> None:
        """记录测试结果

        Args:
            test_name: 测试名称
            result: 测试结果 (passed/failed/skipped)
            duration: 测试执行时间
            **kwargs: 其他测试信息

        """
        self.test_results[test_name] = {
            "result": result,
            "duration": duration,
            "timestamp": kwargs.get("timestamp"),
            "error": kwargs.get("error"),
            "traceback": kwargs.get("traceback"),
        }

        if result == "failed":
            self.failed_tests.append(test_name)

        self.logger.debug(f"记录测试结果: {test_name} - {result}")

    def handle_test_failure(self, test_name: str, error: Exception, traceback_info: str) -> None:
        """处理测试失败

        Args:
            test_name: 失败的测试名称
            error: 异常对象
            traceback_info: 异常堆栈信息

        """
        self.logger.error(f"测试失败: {test_name}")
        self.logger.error(f"错误信息: {error}")
        self.logger.debug(f"堆栈信息: {traceback_info}")

        # 记录失败信息
        self.record_test_result(
            test_name,
            "failed",
            error=str(error),
            traceback=traceback_info,
        )

    def get_test_summary(self) -> dict[str, Any]:
        """获取测试摘要

        Returns:
            Dict: 包含测试统计信息的字典

        """
        total_tests = len(self.test_results)
        passed_tests = sum(
            1 for result in self.test_results.values() if result["result"] == "passed"
        )
        failed_tests = len(self.failed_tests)
        skipped_tests = sum(
            1 for result in self.test_results.values() if result["result"] == "skipped"
        )

        return {
            "total": total_tests,
            "passed": passed_tests,
            "failed": failed_tests,
            "skipped": skipped_tests,
            "success_rate": (passed_tests / total_tests * 100) if total_tests > 0 else 0,
        }

    def create_test_instance(self, test_class_name: str) -> BaseTestCase | None:
        """创建测试实例

        Args:
            test_class_name: 测试类名称

        Returns:
            BaseTestCase: 测试实例，如果创建失败返回None

        """
        try:
            # 这里可以根据需要动态创建测试实例
            # 目前返回基础测试实例
            return BaseTestCase()
        except Exception as e:
            self.logger.error(f"创建测试实例失败: {test_class_name}, 错误: {e}")
            return None

    def is_setup_complete(self) -> bool:
        """检查测试环境是否已设置完成

        Returns:
            bool: 如果环境已设置完成返回True, 否则返回False

        """
        return self.setup_complete
