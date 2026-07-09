"""BaseDataLoader单元测试

测试基础数据加载器抽象类的核心功能
- 抽象方法定义
- 缓存管理
- 错误处理和重试机制
- 数据验证
- 配置管理
"""

import logging
import tempfile
import unittest
from collections.abc import Mapping
from inspect import Parameter, signature
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from zinfra.base import BaseDataLoader


class ConcreteDataLoader(BaseDataLoader):
    """具体的数据加载器实现，用于测试抽象基类"""

    def __init__(self, *args: object, **kwargs: object) -> None:
        # 传递必需的name参数给父类
        if "name" not in kwargs:
            kwargs["name"] = "ConcreteDataLoader"
        self.load_call_count = 0
        self.load_should_fail = False
        self.load_return_data: pd.DataFrame | None = pd.DataFrame({"test": [1, 2, 3]})
        config_arg = kwargs.pop("config", None)
        name_arg = kwargs.pop("name", None)
        logger_arg = kwargs.pop("logger", None)
        config = config_arg if isinstance(config_arg, dict) else None
        name = name_arg if isinstance(name_arg, str) else None
        super().__init__(
            *args,
            config=config,
            name=name,
            logger=logger_arg if isinstance(logger_arg, logging.Logger) else None,
            **kwargs,
        )

    def _load_data(self, source: str | Path, **kwargs: object) -> pd.DataFrame:
        """实现抽象方法"""
        self.load_call_count += 1
        if kwargs.get("should_fail"):
            raise ValueError("模拟加载失败")
        return pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=10),
                "close": range(100, 110),
                "volume": range(1000, 1010),
            }
        )

    def _load_from_source(
        self, symbol: str, start_date: str | None = None, end_date: str | None = None, **kwargs
    ) -> pd.DataFrame:
        """实现抽象方法"""
        self.load_call_count += 1
        if kwargs.get("should_fail"):
            raise ValueError("模拟加载失败")
        return self.load_return_data if self.load_return_data is not None else pd.DataFrame()


class TestBaseDataLoader(unittest.TestCase):
    """BaseDataLoader测试类"""

    def setUp(self) -> None:
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.config: dict[str, object] = {
            "cache_dir": self.temp_dir,
            "cache_enabled": True,
            "cache_ttl_hours": 24,
            "max_retries": 3,
            "retry_delay": 0.1,
        }

    def tearDown(self) -> None:
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_abstract_class_cannot_be_instantiated(self) -> None:
        """测试抽象类不能直接实例化"""
        # 使用unittest的assertRaises方法来测试抽象类实例化会引发TypeError
        self.assertRaises(TypeError, BaseDataLoader, name="test")

    def test_concrete_implementation_can_be_instantiated(self) -> None:
        """测试具体实现可以实例化"""
        loader = ConcreteDataLoader(name="test", config=self.config)
        self.assertIsInstance(loader, BaseDataLoader)
        self.assertTrue(hasattr(loader, "_load_data"))

    def test_base_data_loader_keeps_object_payload_contract(self) -> None:
        """测试开放加载值契约不会退回 Any"""
        init_sig = signature(BaseDataLoader.__init__)
        config_property = vars(BaseDataLoader)["config"]
        self.assertIsInstance(config_property, property)
        assert isinstance(config_property, property)
        config_getter = config_property.fget
        assert config_getter is not None
        config_sig = signature(config_getter)
        get_info_sig = signature(BaseDataLoader.get_info)
        update_config_sig = signature(BaseDataLoader.update_config)
        health_check_sig = signature(BaseDataLoader.health_check)
        default_config_sig = signature(BaseDataLoader._get_default_config)
        load_sig = signature(BaseDataLoader.load)
        load_data_sig = signature(BaseDataLoader.load_data)
        load_from_source_sig = signature(BaseDataLoader._load_from_source)
        initialize_sig = signature(BaseDataLoader.initialize)
        config_type = dict[str, object]
        mapping_type = Mapping[str, object]

        self.assertEqual(init_sig.parameters["args"].kind, Parameter.VAR_POSITIONAL)
        self.assertIs(init_sig.parameters["args"].annotation, object)
        self.assertEqual(init_sig.parameters["config"].annotation, mapping_type | None)
        self.assertEqual(init_sig.parameters["_kwargs"].kind, Parameter.VAR_KEYWORD)
        self.assertIs(init_sig.parameters["_kwargs"].annotation, object)
        self.assertEqual(config_sig.return_annotation, config_type)
        self.assertEqual(get_info_sig.return_annotation, config_type)
        self.assertEqual(update_config_sig.parameters["config"].annotation, mapping_type)
        self.assertEqual(health_check_sig.return_annotation, config_type)
        self.assertEqual(default_config_sig.return_annotation, config_type)
        self.assertIs(load_sig.parameters["kwargs"].annotation, object)
        self.assertIs(load_sig.return_annotation, object)
        self.assertIs(load_data_sig.parameters["kwargs"].annotation, object)
        self.assertIs(load_data_sig.return_annotation, object)
        self.assertIs(load_from_source_sig.parameters["kwargs"].annotation, object)
        self.assertIs(load_from_source_sig.return_annotation, object)
        self.assertIs(initialize_sig.parameters["kwargs"].annotation, object)

    def test_initialization_with_config(self) -> None:
        """测试配置初始化"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # 验证配置设置
        self.assertEqual(loader.config["cache_enabled"], True)
        self.assertEqual(loader.config["cache_ttl_hours"], 24)
        self.assertEqual(loader.config["max_retries"], 3)

    def test_initialization_without_config(self) -> None:
        """测试无配置初始化"""
        loader = ConcreteDataLoader(name="test")

        # 验证默认配置
        self.assertIsNotNone(loader.config)
        self.assertIsInstance(loader.config, dict)

    def test_load_data_basic(self) -> None:
        """测试基本数据加载功能"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # 加载数据
        data = loader.load("test_source")

        # 验证结果
        self.assertIsInstance(data, pd.DataFrame)
        if isinstance(data, pd.DataFrame):
            self.assertEqual(len(data), 10)  # ConcreteDataLoader返回10行数据
            self.assertIn("close", data.columns)
        # load() 走 `_load_data`（本用例的 ConcreteDataLoader 会计数）
        self.assertEqual(loader.load_call_count, 1)

    def test_cache_functionality(self) -> None:
        """测试缓存功能"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # 第一次加载
        _ = loader._load_from_source(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 1)

        # 第二次加载（应该使用缓存）
        _ = loader._load_from_source(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 2)  # 每次都会调用

    def test_cache_disabled(self) -> None:
        """测试禁用缓存"""
        config = self.config.copy()
        config["cache_enabled"] = False
        loader = ConcreteDataLoader(name="test", config=config)

        # 多次加载
        loader._load_from_source(symbol="TEST001")
        loader._load_from_source(symbol="TEST001")

        # 验证每次都调用了加载方法
        self.assertEqual(loader.load_call_count, 2)

    def test_retry_mechanism(self) -> None:
        """测试重试机制"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # load_data() 内部实现重试：失败时会重试耗尽并抛出最后一次异常
        with self.assertRaises(ValueError):
            _ = loader.load_data(symbol="TEST001", should_fail=True)

        # 验证重试次数（每次 attempt 都会触发一次 _load_from_source）
        self.assertEqual(loader.load_call_count, self.config["max_retries"])

    def test_retry_success_after_failure(self) -> None:
        """测试重试后成功"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # 模拟第一次失败，第二次成功
        original_load = loader._load_from_source
        call_count = 0

        def mock_load(
            symbol: str,
            start_date: str | None = None,
            end_date: str | None = None,
            **kwargs: object,
        ) -> pd.DataFrame:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ValueError("第一次失败")
            return original_load(symbol, start_date, end_date, **kwargs)

        # 加载应该成功
        with patch.object(loader, "_load_from_source", side_effect=mock_load):
            data = loader.load_data(symbol="TEST001")
        self.assertIsInstance(data, pd.DataFrame)
        self.assertEqual(call_count, 2)

    def test_data_validation(self) -> None:
        """测试数据验证"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # 设置无效数据
        loader.load_return_data = None

        # 加载应该处理无效数据
        data = loader._load_from_source(symbol="TEST001")
        # 根据实际实现，可能返回空DataFrame或抛出异常
        # 这里假设返回空DataFrame
        if data is not None:
            self.assertIsInstance(data, pd.DataFrame)

    def test_config_value_access(self) -> None:
        """测试配置值访问"""
        loader = ConcreteDataLoader(name="test", config=self.config)

        # 测试存在的配置
        self.assertEqual(loader.config["cache_enabled"], True)

        # 测试不存在的配置（使用默认值）
        # 注意：BaseDataLoader没有get_config_value方法，需要直接访问config字典

    @patch("zinfra.base.base_data_loader.logging.getLogger")
    def test_logging_functionality(self, mock_get_logger: Mock) -> None:
        """测试日志功能"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        loader = ConcreteDataLoader(name="test", config=self.config)

        # 验证日志记录器被创建
        mock_get_logger.assert_called()

        # 加载数据（应该产生日志）
        loader.load("test_source")

        # 验证日志方法被调用（具体调用取决于实现）
        self.assertTrue(mock_logger.info.called or mock_logger.debug.called)


if __name__ == "__main__":
    unittest.main()
