"""FileUtils 测试用例

测试覆盖:
1. 目录创建功能
2. 文件路径处理
3. 文件存在性检�?4. 错误处理
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from zinfra.utils.file_utils import create_directory


class TestFileUtils(unittest.TestCase):
    """FileUtils 功能测试"""

    def setUp(self):
        """测试前准�?""
        self.temp_dir = tempfile.mkdtemp()
        self.test_dir = os.path.join(self.temp_dir, "test_dir")

    def tearDown(self):
        """测试后清�?""
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_create_directory_new_directory(self):
        """测试创建新目�?""
        # 确保目录不存�?        self.assertFalse(os.path.exists(self.test_dir))

        # 调用函数
        result = create_directory(self.test_dir)

        # 验证目录已创�?        self.assertTrue(result)
        self.assertTrue(os.path.exists(self.test_dir))
        self.assertTrue(os.path.isdir(self.test_dir))

    def test_create_directory_existing_directory(self):
        """测试已存在目�?""
        # 先创建目�?        os.makedirs(self.test_dir)
        self.assertTrue(os.path.exists(self.test_dir))

        # 调用函数（应该不报错�?        result = create_directory(self.test_dir)

        # 验证目录仍然存在且返回True
        self.assertTrue(result)
        self.assertTrue(os.path.exists(self.test_dir))
        self.assertTrue(os.path.isdir(self.test_dir))

    def test_create_directory_nested_directory(self):
        """测试创建嵌套目录"""
        nested_dir = os.path.join(self.test_dir, "sub1", "sub2", "sub3")

        # 确保目录不存�?        self.assertFalse(os.path.exists(nested_dir))

        # 调用函数
        result = create_directory(nested_dir)

        # 验证嵌套目录已创�?        self.assertTrue(result)
        self.assertTrue(os.path.exists(nested_dir))
        self.assertTrue(os.path.isdir(nested_dir))

    def test_create_directory_unicode_path(self):
        """测试Unicode路径"""
        unicode_dir = os.path.join(self.temp_dir, "测试目录", "子目�?)

        # 调用函数
        result = create_directory(unicode_dir)

        # 验证目录已创�?        self.assertTrue(result)
        self.assertTrue(os.path.exists(unicode_dir))
        self.assertTrue(os.path.isdir(unicode_dir))

    @patch("os.makedirs")
    def test_create_directory_permission_error(self, mock_makedirs):
        """测试权限错误处理"""
        # 模拟权限错误
        mock_makedirs.side_effect = PermissionError("Permission denied")

        result = create_directory(self.test_dir)

        # 应该返回False而不是抛出异�?        self.assertFalse(result)

    @patch("os.makedirs")
    def test_create_directory_os_error(self, mock_makedirs):
        """测试其他OS错误处理"""
        # 模拟其他OS错误
        mock_makedirs.side_effect = OSError("Disk full")

        result = create_directory(self.test_dir)

        # 应该返回False而不是抛出异�?        self.assertFalse(result)
