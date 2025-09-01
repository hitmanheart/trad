import os
import sys
import unittest


class ImportPathTest(unittest.TestCase):
    def test_sys_path_and_imports(self):
        print("Current working directory:", os.getcwd())
        print("sys.path:", sys.path)

        try:
            # This is the import that fails in other tests
            from core.exceptions import handle_exception  # noqa: F401

            print("SUCCESS: from core.exceptions import handle_exception")
        except ImportError as e:
            self.fail(f"FAIL: from core.exceptions import handle_exception -> {e}")

        try:
            # This is another import that fails
            from core.logging.log_config import get_logger  # noqa: F401

            print("SUCCESS: from core.logging.log_config import get_logger")
        except ImportError as e:
            self.fail(f"FAIL: from core.logging.log_config import get_logger -> {e}")
