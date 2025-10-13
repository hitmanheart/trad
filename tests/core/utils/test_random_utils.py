"""RandomUtils 测试用例

测试覆盖:
1. 随机字符串生�?2. 随机ID生成
3. 全局种子设置
4. 可重现性验�?"""

import random
import string
import unittest
from unittest.mock import patch

from zcore.utils.random_utils import generate_random_id, generate_random_string, set_global_seed


class TestRandomUtils(unittest.TestCase):
    """RandomUtils 功能测试"""

    def setUp(self):
        """测试前准�?""
        # 保存原始随机状�?        self.original_state = random.getstate()

    def tearDown(self):
        """测试后恢�?""
        # 恢复原始随机状�?        random.setstate(self.original_state)

    def test_generate_random_string_default_length(self):
        """测试默认长度随机字符串生�?""
        result = generate_random_string()

        # 验证长度和字符集
        self.assertEqual(len(result), 8)  # 默认长度
        self.assertTrue(all(c in string.ascii_letters + string.digits for c in result))

    def test_generate_random_string_custom_length(self):
        """测试自定义长度随机字符串生成"""
        lengths = [1, 5, 10, 20, 50]

        for length in lengths:
            with self.subTest(length=length):
                result = generate_random_string(length)
                self.assertEqual(len(result), length)
                self.assertTrue(all(c in string.ascii_letters + string.digits for c in result))

    def test_generate_random_string_zero_length(self):
        """测试零长度字符串"""
        result = generate_random_string(0)
        self.assertEqual(result, "")

    def test_generate_random_string_uniqueness(self):
        """测试随机字符串的唯一�?""
        results = set()

        # 生成多个字符串，应该都不相同
        for _ in range(100):
            result = generate_random_string(10)
            self.assertNotIn(result, results)
            results.add(result)

    def test_generate_random_id_format(self):
        """测试随机ID格式"""
        result = generate_random_id()

        # 验证格式：应该是UUID格式或特定格�?        self.assertIsInstance(result, str)
        self.assertGreater(len(result), 0)

    def test_generate_random_id_uniqueness(self):
        """测试随机ID的唯一�?""
        results = set()

        # 生成多个ID，应该都不相�?        for _ in range(100):
            result = generate_random_id()
            self.assertNotIn(result, results)
            results.add(result)

    def test_set_global_seed_reproducibility(self):
        """测试全局种子设置的可重现�?""
        seed = 12345

        # 设置种子并生成随机数�?        set_global_seed(seed)
        first_string = generate_random_string(10)
        first_id = generate_random_id()

        # 重新设置相同种子并生成随机数�?        set_global_seed(seed)
        second_string = generate_random_string(10)
        second_id = generate_random_id()

        # 验证结果相同
        self.assertEqual(first_string, second_string)
        self.assertEqual(first_id, second_id)

    def test_set_global_seed_different_seeds(self):
        """测试不同种子产生不同结果"""
        seed1, seed2 = 12345, 67890

        # 使用第一个种�?        set_global_seed(seed1)
        result1 = generate_random_string(10)

        # 使用第二个种�?        set_global_seed(seed2)
        result2 = generate_random_string(10)

        # 验证结果不同
        self.assertNotEqual(result1, result2)

    @patch("os.environ")
    def test_set_global_seed_environment_variable(self, mock_environ):
        """测试设置环境变量"""
        seed = 12345

        set_global_seed(seed)

        # 验证PYTHONHASHSEED被设�?        mock_environ.__setitem__.assert_called_with("PYTHONHASHSEED", str(seed))

    def test_set_global_seed_calls_random_seed(self):
        """测试set_global_seed调用random.seed"""
        with patch("random.seed") as mock_random_seed, patch.dict("os.environ", {}, clear=True):
            set_global_seed(42)
            mock_random_seed.assert_called_once_with(42)

    def test_generate_random_string_character_distribution(self):
        """测试字符分布的合理�?""
        # 生成大量字符串并统计字符分布
        all_chars = ""
        for _ in range(1000):
            all_chars += generate_random_string(10)

        # 验证包含字母和数�?        has_letters = any(c.isalpha() for c in all_chars)
        has_digits = any(c.isdigit() for c in all_chars)

        self.assertTrue(has_letters)
        self.assertTrue(has_digits)

    def test_generate_random_string_negative_length(self):
        """测试负数长度处理"""
        # 负数长度应该返回空字符串或抛出异�?        try:
            result = generate_random_string(-1)
            self.assertEqual(result, "")
        except ValueError:
            # 如果抛出异常也是合理�?            pass
