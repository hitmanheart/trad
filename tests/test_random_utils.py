"""
测试随机种子工具的可选torch依赖功能
"""

import sys

from unittest.mock import patch

from core.utils.random_utils import set_global_seed


class TestRandomUtils:
    """测试随机种子工具"""

    def test_set_global_seed_with_torch_available(self):
        """测试torch可用时的种子设置"""
        with patch("core.utils.random_utils.config") as mock_config:
            mock_config.get.return_value = {"random_seed": 42}

            # 模拟torch可用
            with patch("core.utils.random_utils.torch") as mock_torch:
                mock_torch.cuda.is_available.return_value = True

                set_global_seed()

                # 验证torch相关方法被调用
                mock_torch.cuda.manual_seed_all.assert_called_once_with(42)
                mock_torch.manual_seed.assert_called_once_with(42)

    def test_set_global_seed_without_torch(self):
        """测试torch不可用时跳过torch相关设置"""
        with patch("core.utils.random_utils.config") as mock_config:
            mock_config.get.return_value = {"random_seed": 42}

            # 模拟torch为None
            with patch("core.utils.random_utils.torch", None):
                # 确保不会抛出异常
                set_global_seed()
                # 如果torch为None，函数应该正常执行而不报错

    def test_set_global_seed_no_seed_config(self):
        """测试没有配置种子时的行为"""
        with patch("core.utils.random_utils.config") as mock_config:
            mock_config.get.return_value = {}

            # 确保没有种子时不设置
            set_global_seed()
            # 没有断言，只要函数不报错即可

    def test_set_global_seed_torch_no_cuda(self):
        """测试torch可用但CUDA不可用的情况"""
        with patch("core.utils.random_utils.config") as mock_config:
            mock_config.get.return_value = {"random_seed": 42}

            with patch("core.utils.random_utils.torch") as mock_torch:
                mock_torch.cuda.is_available.return_value = False

                set_global_seed()

                # 验证CUDA相关方法未被调用
                mock_torch.cuda.manual_seed_all.assert_not_called()
                mock_torch.manual_seed.assert_called_once_with(42)

    @patch.dict(sys.modules, {"torch": None})
    def test_torch_import_error_handling(self):
        """测试torch导入失败的处理"""
        # 重新导入模块以测试导入错误处理
        if "core.utils.random_utils" in sys.modules:
            del sys.modules["core.utils.random_utils"]

        # 模拟torch导入失败
        with patch(
            "builtins.__import__",
            side_effect=lambda name, *args, **kwargs: None if name == "torch" else __import__(name, *args, **kwargs),
        ):
            from core.utils.random_utils import set_global_seed

            with patch("core.utils.random_utils.config") as mock_config:
                mock_config.get.return_value = {"random_seed": 42}

                # 确保函数在torch不可用时仍能正常执行
                set_global_seed()
                # 没有异常抛出即为成功
