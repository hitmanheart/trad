"""
Decorators 测试用例

测试覆盖:
1. 计时器装饰器功能
2. 性能监控
3. 日志记录
4. 错误处理
"""

import time
import unittest
from io import StringIO
from unittest.mock import patch

from zinfra.utils.decorators import timer_decorator


class TestDecorators(unittest.TestCase):
    """装饰器功能测�?""

    def test_timer_decorator_basic(self):
        """测试基本计时器功�?""

        @timer_decorator
        def test_function():
            time.sleep(0.01)  # 模拟耗时操作
            return "test_result"

        # 捕获输出
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            result = test_function()

        # 验证返回�?        self.assertEqual(result, "test_result")

        # 验证输出包含计时信息
        output = captured_output.getvalue()
        self.assertIn("test_function", output)

    def test_timer_decorator_with_args(self):
        """测试带参数函数的计时�?""

        @timer_decorator
        def add_numbers(a, b):
            time.sleep(0.005)  # 模拟计算
            return a + b

        # 捕获输出
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            result = add_numbers(3, 5)

        # 验证返回�?        self.assertEqual(result, 8)

        # 验证输出包含计时信息
        output = captured_output.getvalue()
        self.assertIn("add_numbers", output)

    def test_timer_decorator_exception_handling(self):
        """测试异常处理时的计时�?""

        @timer_decorator
        def failing_function():
            time.sleep(0.005)
            raise ValueError("测试异常")

        # 捕获输出
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            try:
                failing_function()
            except ValueError:
                pass  # 预期的异�?
        # 验证输出包含计时信息（即使函数抛出异常）
        output = captured_output.getvalue()
        self.assertIn("failing_function", output)

    def test_timer_decorator_return_none(self):
        """测试返回None的函数计时器"""

        @timer_decorator
        def void_function():
            time.sleep(0.005)
            # 不返回任何�?
        # 捕获输出
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            result = void_function()

        # 验证返回值为None
        self.assertIsNone(result)

        # 验证输出包含计时信息
        output = captured_output.getvalue()
        self.assertIn("void_function", output)
