import os
import tempfile
import unittest
from unittest.mock import patch

import yaml

from core.utils.strategy_config_manager import StrategyConfigManager


class TestStrategyConfigManager(unittest.TestCase):
    """测试StrategyConfigManager类"""

    def setUp(self):
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_path = os.path.join(self.temp_dir, "test_strategies.yml")
        self.manager = StrategyConfigManager(self.config_path)

    def tearDown(self):
        """测试后清理"""
        if os.path.exists(self.config_path):
            os.remove(self.config_path)
        os.rmdir(self.temp_dir)

    def test_init_default_path(self):
        """测试默认配置路径初始化"""
        manager = StrategyConfigManager()
        self.assertEqual(manager.config_path, "config/strategies.yml")

    def test_init_custom_path(self):
        """测试自定义配置路径初始化"""
        custom_path = "/custom/path/config.yml"
        manager = StrategyConfigManager(custom_path)
        self.assertEqual(manager.config_path, custom_path)

    def test_load_strategy_config_file_exists(self):
        """测试加载存在的配置文件"""
        # 创建测试配置文件
        test_config = {
            "strategy1": {"name": "Test Strategy", "parameters": {"param1": 10, "param2": "value"}},
            "strategy2": {"name": "Another Strategy", "enabled": True},
        }

        with open(self.config_path, "w", encoding="utf-8") as f:
            yaml.dump(test_config, f, allow_unicode=True)

        loaded_config = self.manager.load_strategy_config()
        self.assertEqual(loaded_config, test_config)

    def test_load_strategy_config_file_not_found(self):
        """测试加载不存在的配置文件"""
        # 确保文件不存在
        if os.path.exists(self.config_path):
            os.remove(self.config_path)

        loaded_config = self.manager.load_strategy_config()
        self.assertEqual(loaded_config, {})

    def test_load_strategy_config_empty_file(self):
        """测试加载空配置文件"""
        # 创建空文件
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write("")

        loaded_config = self.manager.load_strategy_config()
        self.assertIsNone(loaded_config)

    def test_load_strategy_config_invalid_yaml(self):
        """测试加载无效YAML文件"""
        # 创建无效YAML文件
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write("invalid: yaml: content: [")

        with self.assertRaises(yaml.YAMLError):
            self.manager.load_strategy_config()

    def test_update_strategy_config_new_file(self):
        """测试更新配置到新文件"""
        test_config = {"new_strategy": {"name": "New Strategy", "parameters": {"threshold": 0.5}}}

        self.manager.update_strategy_config(test_config)

        # 验证文件被创建并包含正确内容
        self.assertTrue(os.path.exists(self.config_path))

        with open(self.config_path, encoding="utf-8") as f:
            saved_config = yaml.safe_load(f)

        self.assertEqual(saved_config, test_config)

    def test_update_strategy_config_existing_file(self):
        """测试更新现有配置文件"""
        # 先创建一个配置文件
        initial_config = {"old_strategy": {"name": "Old"}}
        with open(self.config_path, "w", encoding="utf-8") as f:
            yaml.dump(initial_config, f)

        # 更新配置
        new_config = {"updated_strategy": {"name": "Updated Strategy", "version": "2.0"}}

        self.manager.update_strategy_config(new_config)

        # 验证文件被更新
        with open(self.config_path, encoding="utf-8") as f:
            saved_config = yaml.safe_load(f)

        self.assertEqual(saved_config, new_config)
        self.assertNotEqual(saved_config, initial_config)

    def test_update_strategy_config_complex_data(self):
        """测试更新复杂数据结构"""
        complex_config = {
            "strategy_group": {
                "strategies": [
                    {"name": "Strategy A", "weight": 0.6},
                    {"name": "Strategy B", "weight": 0.4},
                ],
                "metadata": {"created_by": "test", "version": 1.0, "tags": ["momentum", "trend"]},
                "nested": {"deep": {"value": "nested_value"}},
            }
        }

        self.manager.update_strategy_config(complex_config)

        # 验证复杂数据结构被正确保存和加载
        loaded_config = self.manager.load_strategy_config()
        self.assertEqual(loaded_config, complex_config)

    def test_update_strategy_config_unicode_support(self):
        """测试Unicode字符支持"""
        unicode_config = {
            "策略名称": {"描述": "这是一个中文策略", "参数": {"阈值": 0.8, "符号": "€£¥"}}
        }

        self.manager.update_strategy_config(unicode_config)
        loaded_config = self.manager.load_strategy_config()

        self.assertEqual(loaded_config, unicode_config)

    @patch("builtins.open", side_effect=PermissionError("Permission denied"))
    def test_update_strategy_config_permission_error(self, mock_open):
        """测试更新配置时权限错误"""
        test_config = {"test": "value"}

        with self.assertRaises(PermissionError):
            self.manager.update_strategy_config(test_config)

    @patch("builtins.open", side_effect=OSError("Disk full"))
    def test_update_strategy_config_os_error(self, mock_open):
        """测试更新配置时系统错误"""
        test_config = {"test": "value"}

        with self.assertRaises(OSError):
            self.manager.update_strategy_config(test_config)

    def test_load_and_update_roundtrip(self):
        """测试加载和更新的往返一致性"""
        original_config = {
            "roundtrip_test": {
                "float_value": 3.14159,
                "int_value": 42,
                "string_value": "test string",
                "bool_value": True,
                "list_value": [1, 2, 3, "four"],
                "dict_value": {"nested": "value"},
            }
        }

        # 保存配置
        self.manager.update_strategy_config(original_config)

        # 加载配置
        loaded_config = self.manager.load_strategy_config()

        # 验证一致性
        self.assertEqual(loaded_config, original_config)

        # 修改并再次保存
        loaded_config["roundtrip_test"]["new_field"] = "added"
        self.manager.update_strategy_config(loaded_config)

        # 再次加载验证
        final_config = self.manager.load_strategy_config()
        self.assertEqual(final_config["roundtrip_test"]["new_field"], "added")

    def test_empty_config_update(self):
        """测试更新空配置"""
        empty_config = {}
        self.manager.update_strategy_config(empty_config)

        loaded_config = self.manager.load_strategy_config()
        self.assertEqual(loaded_config, empty_config)

    def test_none_values_handling(self):
        """测试None值处理"""
        config_with_none = {
            "strategy": {"name": "Test", "optional_param": None, "required_param": "value"}
        }

        self.manager.update_strategy_config(config_with_none)
        loaded_config = self.manager.load_strategy_config()

        self.assertEqual(loaded_config, config_with_none)
        self.assertIsNone(loaded_config["strategy"]["optional_param"])


if __name__ == "__main__":
    unittest.main()
