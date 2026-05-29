"""
Decorators test cases

Test coverage:
1. Timer decorator functionality
2. Performance monitoring
3. Logging
4. Error handling
"""

import time
import unittest
from io import StringIO
from unittest.mock import patch

from zinfra.utils.decorators import timeit as timer_decorator


class TestDecorators(unittest.TestCase):
    """Decorator functionality test"""

    def test_timer_decorator_basic(self) -> None:
        """Test basic timer functionality"""

        @timer_decorator
        def test_function() -> str:
            time.sleep(0.01)  # Simulate time-consuming operation
            return "test_result"

        # Capture output
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            test_function()

        # Verify output contains timing info
        output = captured_output.getvalue()
        self.assertIn("test_function", output)

    def test_timer_decorator_with_args(self) -> None:
        """Test timer for function with parameters"""

        @timer_decorator
        def add_numbers(a: int, b: int) -> int:
            time.sleep(0.005)  # Simulate calculation
            return a + b

        # Capture output
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            add_numbers(3, 5)

        # Verify output contains timing info
        output = captured_output.getvalue()
        self.assertIn("add_numbers", output)

    def test_timer_decorator_exception_handling(self) -> None:
        """Test timer when exception occurs"""

        @timer_decorator
        def failing_function() -> None:
            time.sleep(0.005)
            raise ValueError("Test exception")

        # Capture output
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            try:
                failing_function()
            except ValueError:
                pass  # Expected exception

        # Verify output contains timing info (even when function throws exception)
        output = captured_output.getvalue()
        self.assertIn("failing_function", output)

    def test_timer_decorator_return_none(self) -> None:
        """Test timer for function returning None"""

        @timer_decorator
        def void_function() -> None:
            time.sleep(0.005)
            # Return nothing

        # Capture output
        captured_output = StringIO()
        with patch("sys.stdout", captured_output):
            void_function()

        # Verify output contains timing info
        output = captured_output.getvalue()
        self.assertIn("void_function", output)
