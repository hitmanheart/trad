"""测试随机工具模块"""

import os
import random
import string
from unittest.mock import MagicMock, patch

from core.utils.random_utils import (
    generate_random_id,
    generate_random_string,
    set_global_seed,
)


class TestGenerateRandomString:
    """测试generate_random_string函数"""

    def test_default_length(self):
        """测试默认长度"""
        result = generate_random_string()
        assert len(result) == 8
        assert all(c in string.ascii_letters + string.digits for c in result)

    def test_custom_length(self):
        """测试自定义长度"""
        for length in [1, 5, 10, 20, 100]:
            result = generate_random_string(length)
            assert len(result) == length
            assert all(c in string.ascii_letters + string.digits for c in result)

    def test_zero_length(self):
        """测试零长度"""
        result = generate_random_string(0)
        assert result == ""

    def test_randomness(self):
        """测试随机性 - 多次调用应产生不同结果"""
        results = [generate_random_string(10) for _ in range(10)]
        # 10次调用应该至少有8次不同的结果（允许极小概率重复）
        unique_results = set(results)
        assert len(unique_results) >= 8

    def test_character_set(self):
        """测试字符集合正确性"""
        # 生成足够长的字符串以覆盖大部分字符
        result = generate_random_string(1000)
        result_chars = set(result)
        expected_chars = set(string.ascii_letters + string.digits)
        # 结果字符应该是期望字符集的子集
        assert result_chars.issubset(expected_chars)


class TestGenerateRandomId:
    """测试generate_random_id函数"""

    def test_no_prefix(self):
        """测试无前缀"""
        result = generate_random_id()
        assert len(result) == 12  # 默认12位随机字符串
        assert all(c in string.ascii_letters + string.digits for c in result)

    def test_with_prefix(self):
        """测试带前缀"""
        prefix = "test_"
        result = generate_random_id(prefix)
        assert result.startswith(prefix)
        assert len(result) == len(prefix) + 12
        # 检查前缀后的部分是随机字符串
        random_part = result[len(prefix) :]
        assert all(c in string.ascii_letters + string.digits for c in random_part)

    def test_empty_prefix(self):
        """测试空前缀"""
        result = generate_random_id("")
        assert len(result) == 12
        assert all(c in string.ascii_letters + string.digits for c in result)

    def test_various_prefixes(self):
        """测试各种前缀"""
        prefixes = ["user_", "order_", "session_", "123_", "_test_"]
        for prefix in prefixes:
            result = generate_random_id(prefix)
            assert result.startswith(prefix)
            assert len(result) == len(prefix) + 12

    def test_uniqueness(self):
        """测试唯一性"""
        prefix = "test_"
        results = [generate_random_id(prefix) for _ in range(100)]
        unique_results = set(results)
        # 100次调用应该产生100个不同的ID
        assert len(unique_results) == 100


class TestSetGlobalSeed:
    """测试set_global_seed函数"""

    def test_with_specific_seed(self):
        """测试指定种子"""
        seed = 12345
        result = set_global_seed(seed)
        assert result == seed

        # 验证random模块的种子设置
        random.seed(seed)  # 重新设置相同种子
        expected_value = random.random()

        set_global_seed(seed)  # 再次设置相同种子
        actual_value = random.random()
        assert actual_value == expected_value

    def test_with_none_seed(self):
        """测试None种子（自动生成）"""
        with patch("time.time") as mock_time, patch("os.getpid") as mock_getpid:
            mock_time.return_value = 1234567890.123
            mock_getpid.return_value = 9999

            result = set_global_seed(None)
            expected_seed = 1234567890123 ^ 9999
            expected_seed = expected_seed % (2**32)
            assert result == expected_seed

    def test_seed_modulo_operation(self):
        """测试种子的模运算"""
        large_seed = 2**35  # 超过32位的种子
        result = set_global_seed(large_seed)
        expected = large_seed % (2**32)
        assert result == expected

    def test_negative_seed(self):
        """测试负数种子"""
        negative_seed = -12345
        result = set_global_seed(negative_seed)
        expected = negative_seed % (2**32)
        assert result == expected

    def test_environment_variable_set(self):
        """测试环境变量设置"""
        seed = 54321
        original_hash_seed = os.environ.get("PYTHONHASHSEED")

        try:
            result = set_global_seed(seed)
            assert os.environ["PYTHONHASHSEED"] == str(seed)
            assert result == seed
        finally:
            # 恢复原始环境变量
            if original_hash_seed is not None:
                os.environ["PYTHONHASHSEED"] = original_hash_seed
            elif "PYTHONHASHSEED" in os.environ:
                del os.environ["PYTHONHASHSEED"]

    @patch("core.utils.random_utils.random")
    def test_random_seed_called(self, mock_random_module):
        """测试random.seed被调用"""
        seed = 11111
        set_global_seed(seed)
        mock_random_module.seed.assert_called_once_with(seed)

    def test_numpy_seed_when_available(self):
        """测试numpy可用时设置种子"""
        mock_numpy = MagicMock()

        with patch.dict("sys.modules", {"numpy": mock_numpy}):
            seed = 22222
            set_global_seed(seed)
            mock_numpy.random.seed.assert_called_once_with(seed)

    def test_numpy_seed_when_not_available(self):
        """测试numpy不可用时不报错"""
        with patch.dict("sys.modules", {"numpy": None}):
            seed = 33333
            # 应该不抛出异常
            result = set_global_seed(seed)
            assert result == seed

    def test_torch_seed_when_available(self):
        """测试torch可用时设置种子"""
        mock_torch = MagicMock()

        with patch.dict("sys.modules", {"torch": mock_torch}):
            seed = 44444
            set_global_seed(seed)
            mock_torch.manual_seed.assert_called_once_with(seed)
            mock_torch.cuda.manual_seed_all.assert_called_once_with(seed)

    def test_torch_deterministic_algorithms(self):
        """测试torch确定性算法设置"""
        mock_torch = MagicMock()

        with patch.dict("sys.modules", {"torch": mock_torch}):
            seed = 55555
            set_global_seed(seed)
            mock_torch.use_deterministic_algorithms.assert_called_once_with(True)

    def test_torch_deterministic_algorithms_attribute_error(self):
        """测试torch确定性算法AttributeError处理"""
        mock_torch = MagicMock()
        mock_torch.use_deterministic_algorithms.side_effect = AttributeError()

        with patch.dict("sys.modules", {"torch": mock_torch}):
            seed = 66666
            # 应该不抛出异常
            result = set_global_seed(seed)
            assert result == seed

    def test_torch_seed_when_not_available(self):
        """测试torch不可用时不报错"""
        with patch.dict("sys.modules", {"torch": None}):
            seed = 77777
            # 应该不抛出异常
            result = set_global_seed(seed)
            assert result == seed

    def test_reproducibility(self):
        """测试可重现性"""
        seed = 88888

        # 第一次设置种子并生成随机数
        set_global_seed(seed)
        first_random = random.random()
        first_string = generate_random_string(10)

        # 第二次设置相同种子并生成随机数
        set_global_seed(seed)
        second_random = random.random()
        second_string = generate_random_string(10)

        # 应该产生相同的结果
        assert first_random == second_random
        assert first_string == second_string

    def test_different_seeds_produce_different_results(self):
        """测试不同种子产生不同结果"""
        seed1 = 99999
        seed2 = 11111

        set_global_seed(seed1)
        result1 = [random.random() for _ in range(5)]

        set_global_seed(seed2)
        result2 = [random.random() for _ in range(5)]

        # 不同种子应该产生不同的随机序列
        assert result1 != result2
