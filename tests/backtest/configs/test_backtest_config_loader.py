#!/usr/bin/env python3
"""
BacktestConfigLoader测试模块

测试回测配置加载器的核心功能，包括配置加载、验证、保存等。
"""

import json
import unittest
from unittest.mock import mock_open, patch

from backtest.configs.backtest_config_loader import BacktestConfigLoader


class TestBacktestConfigLoader(unittest.TestCase):
    """测试BacktestConfigLoader类"""

    def setUp(self):
        """设置测试环境"""
        self.loader = BacktestConfigLoader()

        # 创建测试配置
        self.valid_config = {
            "backtest": {
                "start_date": "2023-01-01",
                "end_date": "2023-12-31",
                "initial_capital": 100000,
            },
            "reporting": {"output_dir": "/tmp/test_output"},
        }

        self.invalid_config = {
            "backtest": {
                "start_date": "2023-01-01"
                # 缺少必需字段
            }
        }

    def test_init(self):
        """测试初始化"""
        loader = BacktestConfigLoader()
        self.assertIsNotNone(loader.logger)
        self.assertIsNotNone(loader.config_validator)
        self.assertTrue(loader.default_config_path.endswith("backtest_config_template.json"))

        # 测试自定义配置目录
        custom_dir = "/custom/path"
        loader_custom = BacktestConfigLoader(config_dir=custom_dir)
        self.assertEqual(loader_custom.config_dir, custom_dir)

    @patch("builtins.open", new_callable=mock_open)
    @patch("os.path.exists")
    def test_load_config_success(self, mock_exists, mock_file):
        """测试成功加载配置"""
        mock_exists.return_value = True
        mock_file.return_value.read.return_value = json.dumps(self.valid_config)

        with patch.object(self.loader, "_validate_config", return_value=True):
            config = self.loader.load_config("/test/config.json")

        self.assertEqual(config, self.valid_config)
        # 注意：可能会有多次exists调用（日志文件等），只检查是否调用过目标文件
        mock_exists.assert_any_call("/test/config.json")

    @patch("os.path.exists")
    def test_load_config_file_not_exists(self, mock_exists):
        """测试配置文件不存在"""
        mock_exists.return_value = False

        config = self.loader.load_config("/nonexistent/config.json")

        self.assertIsNone(config)

    @patch("builtins.open", new_callable=mock_open)
    @patch("os.path.exists")
    def test_load_config_invalid_json(self, mock_exists, mock_file):
        """测试无效JSON格式"""
        mock_exists.return_value = True
        mock_file.side_effect = json.JSONDecodeError("Invalid JSON", "", 0)

        config = self.loader.load_config("/test/config.json")

        self.assertIsNone(config)

    @patch("builtins.open", new_callable=mock_open)
    @patch("os.path.exists")
    def test_load_config_validation_failed(self, mock_exists, mock_file):
        """测试配置验证失败"""
        mock_exists.return_value = True
        mock_file.return_value.read.return_value = json.dumps(self.invalid_config)

        with patch.object(self.loader, "_validate_config", return_value=False):
            config = self.loader.load_config("/test/config.json")

        self.assertIsNone(config)

    @patch("os.makedirs")
    @patch("builtins.open", new_callable=mock_open)
    @patch("os.path.exists")
    def test_load_config_creates_output_dir(self, mock_exists, mock_file, mock_makedirs):
        """测试创建输出目录"""
        mock_exists.return_value = True
        mock_file.return_value.read.return_value = json.dumps(self.valid_config)

        with patch.object(self.loader, "_validate_config", return_value=True):
            _ = self.loader.load_config("/test/config.json")

        mock_makedirs.assert_called_once_with("/tmp/test_output", exist_ok=True)

    def test_validate_config_valid(self):
        """测试有效配置验证"""
        result = self.loader._validate_config(self.valid_config)
        self.assertTrue(result)

    def test_validate_config_not_dict(self):
        """测试非字典类型配置"""
        result = self.loader._validate_config("not a dict")
        self.assertFalse(result)

    def test_validate_config_missing_backtest(self):
        """测试缺少backtest配置"""
        config = {"other": "value"}
        result = self.loader._validate_config(config)
        self.assertFalse(result)

    def test_validate_config_missing_required_fields(self):
        """测试缺少必需字段"""
        result = self.loader._validate_config(self.invalid_config)
        self.assertFalse(result)

    @patch("builtins.open", new_callable=mock_open)
    def test_save_config(self, mock_file):
        """测试保存配置"""
        output_path = "/test/output.json"

        result = self.loader.save_config(self.valid_config, output_path)

        # 验证返回成功
        self.assertTrue(result)

        # 验证文件写入
        mock_file.assert_called_once_with(output_path, "w")
        written_content = "".join(call.args[0] for call in mock_file().write.call_args_list)
        self.assertIn('"backtest"', written_content)

    def test_create_custom_config(self):
        """测试创建自定义配置"""
        base_config = {"base": "value"}

        with patch.object(self.loader, "load_config", return_value=base_config):
            custom_config = self.loader.create_custom_config(
                base_config_path="/base/config.json",
                custom_field="custom_value",
                nested={"key": "value"},
            )

        expected = {"base": "value", "custom_field": "custom_value", "nested": {"key": "value"}}
        self.assertEqual(custom_config, expected)

    def test_create_custom_config_no_base(self):
        """测试创建自定义配置（无基础配置）"""
        custom_params = {"custom_field": "custom_value"}

        # 当base_config_path为None且load_config返回None时，create_custom_config返回None
        with patch.object(self.loader, "load_config", return_value=None):
            result = self.loader.create_custom_config(base_config_path=None, **custom_params)

        self.assertIsNone(result)

    def test_update_config(self):
        """测试更新配置"""
        config = {"existing": "value", "nested": {"old": "data"}}
        updates = {"new": "field", "nested": {"new": "data"}}

        # _update_config直接修改config字典，没有返回值
        self.loader._update_config(config, updates)

        expected = {"existing": "value", "new": "field", "nested": {"old": "data", "new": "data"}}
        self.assertEqual(config, expected)

    def test_update_config_overwrite(self):
        """测试配置覆盖更新"""
        config = {"field": "old_value"}
        updates = {"field": "new_value"}

        # _update_config直接修改config字典，没有返回值
        self.loader._update_config(config, updates)

        expected = {"field": "new_value"}
        self.assertEqual(config, expected)


if __name__ == "__main__":
    unittest.main()
