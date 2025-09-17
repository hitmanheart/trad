"""测试文件工具模块"""

import os
import shutil
import tempfile
from unittest.mock import patch

from core.utils.file_utils import create_directory


class TestCreateDirectory:
    """测试create_directory函数"""

    def test_create_new_directory(self):
        """测试创建新目录"""
        with tempfile.TemporaryDirectory() as temp_dir:
            new_dir = os.path.join(temp_dir, "new_directory")

            # 确保目录不存在
            assert not os.path.exists(new_dir)

            # 创建目录
            result = create_directory(new_dir)

            # 验证结果
            assert result is True
            assert os.path.exists(new_dir)
            assert os.path.isdir(new_dir)

    def test_create_existing_directory(self):
        """测试创建已存在的目录"""
        with tempfile.TemporaryDirectory() as temp_dir:
            # temp_dir已经存在
            result = create_directory(temp_dir)

            # 应该返回True，不抛出异常
            assert result is True
            assert os.path.exists(temp_dir)
            assert os.path.isdir(temp_dir)

    def test_create_nested_directory(self):
        """测试创建嵌套目录"""
        with tempfile.TemporaryDirectory() as temp_dir:
            nested_dir = os.path.join(temp_dir, "level1", "level2", "level3")

            # 确保嵌套目录不存在
            assert not os.path.exists(nested_dir)

            # 创建嵌套目录
            result = create_directory(nested_dir)

            # 验证结果
            assert result is True
            assert os.path.exists(nested_dir)
            assert os.path.isdir(nested_dir)

            # 验证中间目录也被创建
            assert os.path.exists(os.path.join(temp_dir, "level1"))
            assert os.path.exists(os.path.join(temp_dir, "level1", "level2"))

    def test_create_directory_with_spaces(self):
        """测试创建包含空格的目录名"""
        with tempfile.TemporaryDirectory() as temp_dir:
            spaced_dir = os.path.join(temp_dir, "directory with spaces")

            result = create_directory(spaced_dir)

            assert result is True
            assert os.path.exists(spaced_dir)
            assert os.path.isdir(spaced_dir)

    def test_create_directory_with_unicode(self):
        """测试创建包含Unicode字符的目录名"""
        with tempfile.TemporaryDirectory() as temp_dir:
            unicode_dir = os.path.join(temp_dir, "目录_测试_🚀")

            result = create_directory(unicode_dir)

            assert result is True
            assert os.path.exists(unicode_dir)
            assert os.path.isdir(unicode_dir)

    def test_create_directory_empty_string(self):
        """测试空字符串路径"""
        result = create_directory("")

        # 空字符串会导致错误，应该返回False
        assert result is False

    def test_create_directory_current_directory(self):
        """测试当前目录路径"""
        result = create_directory(".")

        # 当前目录应该已存在
        assert result is True

    def test_create_directory_parent_directory(self):
        """测试父目录路径"""
        result = create_directory("..")

        # 父目录应该已存在
        assert result is True

    @patch("core.utils.file_utils.os.makedirs")
    def test_create_directory_os_error(self, mock_makedirs):
        """测试OSError异常处理"""
        mock_makedirs.side_effect = OSError("Permission denied")

        with patch("core.utils.file_utils.logger") as mock_logger:
            result = create_directory("/invalid/path")

            assert result is False
            mock_logger.error.assert_called_once()
            error_call_args = mock_logger.error.call_args[0][0]
            assert "创建目录失败" in error_call_args
            assert "Permission denied" in error_call_args

    @patch("core.utils.file_utils.os.makedirs")
    def test_create_directory_general_exception(self, mock_makedirs):
        """测试一般异常处理"""
        mock_makedirs.side_effect = ValueError("Unexpected error")

        with patch("core.utils.file_utils.logger") as mock_logger:
            result = create_directory("/some/path")

            assert result is False
            mock_logger.error.assert_called_once()
            error_call_args = mock_logger.error.call_args[0][0]
            assert "创建目录时发生未知错误" in error_call_args
            assert "Unexpected error" in error_call_args

    @patch("core.utils.file_utils.logger")
    def test_create_directory_success_logging(self, mock_logger):
        """测试成功创建目录时的日志记录"""
        with tempfile.TemporaryDirectory() as temp_dir:
            new_dir = os.path.join(temp_dir, "test_logging")

            result = create_directory(new_dir)

            assert result is True
            mock_logger.info.assert_called_once()
            info_call_args = mock_logger.info.call_args[0][0]
            assert "目录已成功创建或已存在" in info_call_args
            assert new_dir in info_call_args

    @patch("core.utils.file_utils.logger")
    def test_create_existing_directory_logging(self, mock_logger):
        """测试已存在目录的日志记录"""
        with tempfile.TemporaryDirectory() as temp_dir:
            result = create_directory(temp_dir)

            assert result is True
            mock_logger.info.assert_called_once()
            info_call_args = mock_logger.info.call_args[0][0]
            assert "目录已成功创建或已存在" in info_call_args
            assert temp_dir in info_call_args

    def test_create_directory_absolute_path(self):
        """测试绝对路径"""
        with tempfile.TemporaryDirectory() as temp_dir:
            abs_dir = os.path.abspath(os.path.join(temp_dir, "absolute_test"))

            result = create_directory(abs_dir)

            assert result is True
            assert os.path.exists(abs_dir)
            assert os.path.isdir(abs_dir)

    def test_create_directory_relative_path(self):
        """测试相对路径"""
        # 使用相对路径创建目录
        rel_dir = "./test_relative_dir"

        try:
            result = create_directory(rel_dir)

            assert result is True
            assert os.path.exists(rel_dir)
            assert os.path.isdir(rel_dir)
        finally:
            # 清理测试目录
            if os.path.exists(rel_dir):
                shutil.rmtree(rel_dir)

    def test_create_directory_with_file_extension(self):
        """测试带文件扩展名的路径（应该被当作目录处理）"""
        with tempfile.TemporaryDirectory() as temp_dir:
            dir_with_ext = os.path.join(temp_dir, "directory.txt")

            result = create_directory(dir_with_ext)

            assert result is True
            assert os.path.exists(dir_with_ext)
            assert os.path.isdir(dir_with_ext)  # 应该是目录，不是文件

    @patch("core.utils.file_utils.os.makedirs")
    def test_create_directory_permission_error(self, mock_makedirs):
        """测试权限错误"""
        mock_makedirs.side_effect = PermissionError("Access denied")

        with patch("core.utils.file_utils.logger") as mock_logger:
            result = create_directory("/root/restricted")

            assert result is False
            mock_logger.error.assert_called_once()
            error_call_args = mock_logger.error.call_args[0][0]
            assert "创建目录失败" in error_call_args

    @patch("core.utils.file_utils.os.makedirs")
    def test_create_directory_file_exists_error(self, mock_makedirs):
        """测试文件已存在错误"""
        mock_makedirs.side_effect = FileExistsError("File exists")

        with patch("core.utils.file_utils.logger") as mock_logger:
            result = create_directory("/some/path")

            assert result is False
            mock_logger.error.assert_called_once()

    def test_create_directory_very_long_path(self):
        """测试非常长的路径"""
        with tempfile.TemporaryDirectory() as temp_dir:
            # 创建一个相对较长的路径（但在系统限制内）
            long_path_parts = ["very"] * 10 + ["long"] * 10 + ["path"]
            long_dir = os.path.join(temp_dir, *long_path_parts)

            result = create_directory(long_dir)

            # 根据系统限制，这可能成功或失败
            if result:
                assert os.path.exists(long_dir)
                assert os.path.isdir(long_dir)
            # 如果失败，至少不应该抛出未处理的异常

    def test_create_directory_concurrent_access(self):
        """测试并发访问场景"""
        import threading
        import time

        with tempfile.TemporaryDirectory() as temp_dir:
            target_dir = os.path.join(temp_dir, "concurrent_test")
            results = []

            def create_dir():
                time.sleep(0.01)  # 小延迟增加竞争条件概率
                result = create_directory(target_dir)
                results.append(result)

            # 创建多个线程同时创建同一个目录
            threads = [threading.Thread(target=create_dir) for _ in range(5)]

            for thread in threads:
                thread.start()

            for thread in threads:
                thread.join()

            # 所有线程都应该成功（因为exist_ok=True）
            assert all(results)
            assert os.path.exists(target_dir)
            assert os.path.isdir(target_dir)

    def test_create_directory_type_validation(self):
        """测试输入类型验证"""
        # 测试非字符串输入 - 函数会捕获异常并返回False
        result = create_directory(None)
        assert result is False

        result = create_directory(123)
        assert result is False

        result = create_directory([])
        assert result is False
