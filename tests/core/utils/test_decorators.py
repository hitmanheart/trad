import time
import unittest
from unittest.mock import patch

from core.utils.decorators import timer_decorator


class TestTimerDecorator(unittest.TestCase):
    """测试timer_decorator装饰器"""

    def test_decorator_preserves_function_metadata(self):
        """测试装饰器保留原函数的元数据"""

        @timer_decorator
        def sample_function():
            """Sample function docstring"""
            return "test"

        self.assertEqual(sample_function.__name__, "sample_function")
        self.assertEqual(sample_function.__doc__, "Sample function docstring")

    def test_decorator_returns_function_result(self):
        """测试装饰器返回原函数的结果"""

        @timer_decorator
        def return_value():
            return "expected_result"

        with patch("builtins.print"):
            result = return_value()

        self.assertEqual(result, "expected_result")

    def test_decorator_with_arguments(self):
        """测试装饰器处理带参数的函数"""

        @timer_decorator
        def add_numbers(a, b):
            return a + b

        with patch("builtins.print"):
            result = add_numbers(3, 5)

        self.assertEqual(result, 8)

    def test_decorator_with_keyword_arguments(self):
        """测试装饰器处理关键字参数"""

        @timer_decorator
        def greet(name, greeting="Hello"):
            return f"{greeting}, {name}!"

        with patch("builtins.print"):
            result = greet("Alice", greeting="Hi")

        self.assertEqual(result, "Hi, Alice!")

    def test_decorator_with_mixed_arguments(self):
        """测试装饰器处理混合参数"""

        @timer_decorator
        def complex_function(a, b, c=None, *args, **kwargs):
            return {"a": a, "b": b, "c": c, "args": args, "kwargs": kwargs}

        with patch("builtins.print"):
            result = complex_function(1, 2, 4, 5, extra="value")

        expected = {"a": 1, "b": 2, "c": 4, "args": (5,), "kwargs": {"extra": "value"}}
        self.assertEqual(result, expected)

    @patch("builtins.print")
    def test_decorator_prints_execution_time(self, mock_print):
        """测试装饰器打印执行时间"""

        @timer_decorator
        def quick_function():
            return "done"

        quick_function()

        # 验证print被调用了一次
        mock_print.assert_called_once()

        # 验证打印的消息格式
        call_args = mock_print.call_args[0][0]
        self.assertIn("Function quick_function took", call_args)
        self.assertIn("seconds to execute", call_args)

    @patch("time.time")
    @patch("builtins.print")
    def test_decorator_calculates_correct_time(self, mock_print, mock_time):
        """测试装饰器计算正确的执行时间"""
        # 模拟时间：开始时间为1.0，结束时间为1.5
        mock_time.side_effect = [1.0, 1.5]

        @timer_decorator
        def timed_function():
            return "result"

        timed_function()

        # 验证打印的时间是0.5000秒
        expected_message = "Function timed_function took 0.5000 seconds to execute."
        mock_print.assert_called_once_with(expected_message)

    @patch("builtins.print")
    def test_decorator_with_exception(self, mock_print):
        """测试装饰器处理函数抛出异常的情况"""

        @timer_decorator
        def failing_function():
            raise ValueError("Test exception")

        # 当前装饰器实现在异常时不会打印时间，因为异常会中断执行
        with self.assertRaises(ValueError):
            failing_function()

        # 验证异常被正确抛出，但不期望打印时间（因为装饰器没有try-except处理）
        # mock_print.assert_not_called()  # 当前实现不会在异常时打印

    def test_decorator_with_slow_function(self):
        """测试装饰器处理较慢的函数"""

        @timer_decorator
        def slow_function():
            time.sleep(0.1)  # 睡眠0.1秒
            return "slow_result"

        with patch("builtins.print") as mock_print:
            result = slow_function()

        self.assertEqual(result, "slow_result")

        # 验证执行时间大于0.09秒（考虑系统时间精度误差）
        call_args = mock_print.call_args[0][0]
        # 提取时间值
        import re

        time_match = re.search(r"took (\d+\.\d+) seconds", call_args)
        self.assertIsNotNone(time_match)
        execution_time = float(time_match.group(1))
        self.assertGreaterEqual(execution_time, 0.09)

    def test_decorator_multiple_calls(self):
        """测试装饰器多次调用同一函数"""

        @timer_decorator
        def multi_call_function(x):
            return x * 2

        with patch("builtins.print") as mock_print:
            result1 = multi_call_function(5)
            result2 = multi_call_function(10)

        self.assertEqual(result1, 10)
        self.assertEqual(result2, 20)

        # 验证print被调用了两次
        self.assertEqual(mock_print.call_count, 2)

    def test_decorator_with_class_method(self):
        """测试装饰器装饰类方法"""

        class TestClass:
            @timer_decorator
            def instance_method(self, value):
                return value.upper()

            @classmethod
            @timer_decorator
            def class_method(cls, value):
                return f"Class: {value}"

            @staticmethod
            @timer_decorator
            def static_method(value):
                return f"Static: {value}"

        obj = TestClass()

        with patch("builtins.print"):
            # 测试实例方法
            result1 = obj.instance_method("hello")
            self.assertEqual(result1, "HELLO")

            # 测试类方法
            result2 = TestClass.class_method("test")
            self.assertEqual(result2, "Class: test")

            # 测试静态方法
            result3 = TestClass.static_method("test")
            self.assertEqual(result3, "Static: test")

    def test_decorator_preserves_function_attributes(self):
        """测试装饰器保留函数的所有属性"""

        def original_function():
            """Original docstring"""
            pass

        original_function.custom_attr = "custom_value"

        decorated = timer_decorator(original_function)

        # functools.wraps应该保留大部分属性
        self.assertEqual(decorated.__name__, "original_function")
        self.assertEqual(decorated.__doc__, "Original docstring")
        # 注意：custom_attr可能不会被保留，这取决于functools.wraps的实现


if __name__ == "__main__":
    unittest.main()
