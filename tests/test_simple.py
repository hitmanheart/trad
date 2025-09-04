import unittest


class TestSimple(unittest.TestCase):
    def test_example(self):
        """简单的测试示例"""
        self.assertEqual(1 + 1, 2)

    def test_another_example(self):
        """另一个测试示例"""
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
