#!/usr/bin/env python3
"""
数据类型配置化集成测试

测试unified_data_type_manager.py的配置驱动重构：
1. 配置文件加载和验证
2. 类型注册中心功能
3. 动态类型映射
4. 配置热更新机制
5. 类型转换性能优化
"""

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from core.exceptions import ConfigurationException, DataTypeException, ValidationException
from core.unified_data_type_manager import (
    DataTypeRegistry,
    UnifiedDataTypeManager,
)


class TestDataTypeConfigurationLoading:
    """数据类型配置加载测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = Path(self.temp_dir) / "data_types.yaml"

        # 创建测试配置
        self.test_config = {
            "data_types": {
                "stock_daily": {
                    "name": "股票日线数据",
                    "description": "股票每日交易数据",
                    "fields": {
                        "ts_code": {"type": "string", "required": True, "description": "股票代码"},
                        "trade_date": {"type": "date", "required": True, "description": "交易日期"},
                        "open": {"type": "float", "required": True, "description": "开盘价"},
                        "high": {"type": "float", "required": True, "description": "最高价"},
                        "low": {"type": "float", "required": True, "description": "最低价"},
                        "close": {"type": "float", "required": True, "description": "收盘价"},
                        "volume": {"type": "integer", "required": False, "description": "成交量"},
                    },
                    "indexes": ["ts_code", "trade_date"],
                    "source_mappings": {
                        "tushare": {
                            "api_name": "daily",
                            "field_mappings": {
                                "ts_code": "ts_code",
                                "trade_date": "trade_date",
                                "open": "open",
                                "high": "high",
                                "low": "low",
                                "close": "close",
                                "volume": "vol",
                            },
                        },
                        "akshare": {
                            "api_name": "stock_zh_a_hist",
                            "field_mappings": {
                                "ts_code": "symbol",
                                "trade_date": "日期",
                                "open": "开盘",
                                "high": "最高",
                                "low": "最低",
                                "close": "收盘",
                                "volume": "成交量",
                            },
                        },
                    },
                },
                "stock_basic": {
                    "name": "股票基本信息",
                    "description": "股票基础信息数据",
                    "fields": {
                        "ts_code": {"type": "string", "required": True, "description": "股票代码"},
                        "symbol": {"type": "string", "required": True, "description": "股票简称"},
                        "name": {"type": "string", "required": True, "description": "股票名称"},
                        "area": {"type": "string", "required": False, "description": "地域"},
                        "industry": {"type": "string", "required": False, "description": "行业"},
                        "list_date": {"type": "date", "required": False, "description": "上市日期"},
                    },
                    "indexes": ["ts_code"],
                    "source_mappings": {
                        "tushare": {
                            "api_name": "stock_basic",
                            "field_mappings": {
                                "ts_code": "ts_code",
                                "symbol": "symbol",
                                "name": "name",
                                "area": "area",
                                "industry": "industry",
                                "list_date": "list_date",
                            },
                        }
                    },
                },
            },
            "type_converters": {
                "string": {"python_type": "str", "validation_pattern": None, "default_value": ""},
                "integer": {
                    "python_type": "int",
                    "validation_pattern": "^-?\\d+$",
                    "default_value": 0,
                },
                "float": {
                    "python_type": "float",
                    "validation_pattern": "^-?\\d*\\.?\\d+$",
                    "default_value": 0.0,
                },
                "date": {
                    "python_type": "datetime.date",
                    "validation_pattern": "^\\d{4}-\\d{2}-\\d{2}$",
                    "default_value": None,
                },
            },
            "global_settings": {
                "strict_validation": True,
                "auto_type_conversion": True,
                "cache_mappings": True,
                "max_cache_size": 1000,
            },
        }

    def teardown_method(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_yaml_config_loading(self):
        """测试YAML配置文件加载"""
        # 写入配置文件
        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(self.test_config, f, default_flow_style=False, allow_unicode=True)

        # 加载配置
        manager = UnifiedDataTypeManager(config_file=str(self.config_file))

        # 验证配置加载
        assert manager.is_configured(), "管理器应该已配置"

        # 验证数据类型注册
        registered_types = manager.get_registered_types()
        assert "stock_daily" in registered_types, "stock_daily类型应该被注册"
        assert "stock_basic" in registered_types, "stock_basic类型应该被注册"

        # 验证类型详情
        stock_daily_info = manager.get_type_info("stock_daily")
        assert stock_daily_info["name"] == "股票日线数据"
        assert len(stock_daily_info["fields"]) == 7
        assert "ts_code" in stock_daily_info["fields"]

    def test_json_config_loading(self):
        """测试JSON配置文件加载"""
        json_config_file = Path(self.temp_dir) / "data_types.json"

        # 写入JSON配置文件
        with open(json_config_file, "w", encoding="utf-8") as f:
            json.dump(self.test_config, f, ensure_ascii=False, indent=2)

        # 加载配置
        manager = UnifiedDataTypeManager(config_file=str(json_config_file))

        # 验证配置加载
        assert manager.is_configured(), "管理器应该已配置"
        registered_types = manager.get_registered_types()
        assert len(registered_types) == 2, "应该注册2个数据类型"

    def test_invalid_config_handling(self):
        """测试无效配置处理"""
        # 测试格式错误的配置
        invalid_configs = [
            # 缺少必需字段
            {"data_types": {"test": {"name": "测试"}}},  # 缺少fields
            # 字段类型错误
            {
                "data_types": {
                    "test": {
                        "name": "测试",
                        "fields": {"field1": {"type": "invalid_type", "required": True}},
                    }
                }
            },
            # 源映射配置错误
            {
                "data_types": {
                    "test": {
                        "name": "测试",
                        "fields": {"field1": {"type": "string", "required": True}},
                        "source_mappings": {
                            "source1": {"field_mappings": {}}  # 缺少api_name
                        },
                    }
                }
            },
        ]

        for i, invalid_config in enumerate(invalid_configs):
            config_file = Path(self.temp_dir) / f"invalid_config_{i}.yaml"
            with open(config_file, "w", encoding="utf-8") as f:
                yaml.dump(invalid_config, f)

            # 应该抛出配置异常
            with pytest.raises(ConfigurationException):
                UnifiedDataTypeManager(config_file=str(config_file))

    def test_config_validation(self):
        """测试配置验证"""
        # 写入有效配置
        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(self.test_config, f)

        manager = UnifiedDataTypeManager(config_file=str(self.config_file))

        # 验证配置完整性
        validation_result = manager.validate_configuration()
        assert validation_result["valid"] == True, "配置应该有效"
        assert len(validation_result["errors"]) == 0, "不应该有验证错误"

        # 验证特定类型配置
        type_validation = manager.validate_type_configuration("stock_daily")
        assert type_validation["valid"] == True, "stock_daily配置应该有效"

        # 验证不存在的类型
        with pytest.raises(DataTypeException):
            manager.validate_type_configuration("non_existent_type")


class TestDataTypeRegistry:
    """数据类型注册中心测试"""

    def setup_method(self):
        """测试前设置"""
        self.registry = DataTypeRegistry()

    def test_type_registration(self):
        """测试类型注册"""
        # 注册数据类型
        type_config = {
            "name": "测试类型",
            "description": "用于测试的数据类型",
            "fields": {
                "id": {"type": "integer", "required": True},
                "name": {"type": "string", "required": True},
                "value": {"type": "float", "required": False},
            },
            "indexes": ["id"],
        }

        self.registry.register_type("test_type", type_config)

        # 验证注册
        assert self.registry.is_registered("test_type"), "类型应该被注册"

        # 获取类型信息
        retrieved_config = self.registry.get_type_config("test_type")
        assert retrieved_config["name"] == "测试类型"
        assert len(retrieved_config["fields"]) == 3

    def test_type_override(self):
        """测试类型覆盖"""
        # 首次注册
        original_config = {
            "name": "原始类型",
            "fields": {"field1": {"type": "string", "required": True}},
        }
        self.registry.register_type("test_type", original_config)

        # 覆盖注册
        new_config = {
            "name": "新类型",
            "fields": {
                "field1": {"type": "string", "required": True},
                "field2": {"type": "integer", "required": False},
            },
        }
        self.registry.register_type("test_type", new_config, allow_override=True)

        # 验证覆盖
        retrieved_config = self.registry.get_type_config("test_type")
        assert retrieved_config["name"] == "新类型"
        assert len(retrieved_config["fields"]) == 2

    def test_type_inheritance(self):
        """测试类型继承"""
        # 注册基础类型
        base_config = {
            "name": "基础类型",
            "fields": {
                "id": {"type": "integer", "required": True},
                "created_at": {"type": "date", "required": True},
            },
        }
        self.registry.register_type("base_type", base_config)

        # 注册继承类型
        derived_config = {
            "name": "派生类型",
            "inherits_from": "base_type",
            "fields": {
                "name": {"type": "string", "required": True},
                "value": {"type": "float", "required": False},
            },
        }
        self.registry.register_type("derived_type", derived_config)

        # 验证继承
        derived_full_config = self.registry.get_type_config("derived_type")
        assert "id" in derived_full_config["fields"], "应该继承基础类型的字段"
        assert "created_at" in derived_full_config["fields"], "应该继承基础类型的字段"
        assert "name" in derived_full_config["fields"], "应该包含自己的字段"
        assert "value" in derived_full_config["fields"], "应该包含自己的字段"

    def test_circular_inheritance_detection(self):
        """测试循环继承检测"""
        # 注册类型A
        config_a = {
            "name": "类型A",
            "inherits_from": "type_b",
            "fields": {"field_a": {"type": "string", "required": True}},
        }

        # 注册类型B
        config_b = {
            "name": "类型B",
            "inherits_from": "type_a",
            "fields": {"field_b": {"type": "string", "required": True}},
        }

        # 注册第一个类型
        self.registry.register_type("type_a", config_a)

        # 注册第二个类型应该检测到循环继承
        with pytest.raises(ConfigurationException) as exc_info:
            self.registry.register_type("type_b", config_b)

        assert (
            "循环继承" in str(exc_info.value)
            or "circular inheritance" in str(exc_info.value).lower()
        )


class TestTypeMappingAndConversion:
    """类型映射和转换测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = Path(self.temp_dir) / "data_types.yaml"

        # 写入测试配置
        test_config = {
            "data_types": {
                "stock_daily": {
                    "name": "股票日线数据",
                    "fields": {
                        "ts_code": {"type": "string", "required": True},
                        "trade_date": {"type": "date", "required": True},
                        "close": {"type": "float", "required": True},
                        "volume": {"type": "integer", "required": False},
                    },
                    "source_mappings": {
                        "tushare": {
                            "api_name": "daily",
                            "field_mappings": {
                                "ts_code": "ts_code",
                                "trade_date": "trade_date",
                                "close": "close",
                                "volume": "vol",
                            },
                        },
                        "akshare": {
                            "api_name": "stock_zh_a_hist",
                            "field_mappings": {
                                "ts_code": "symbol",
                                "trade_date": "日期",
                                "close": "收盘",
                                "volume": "成交量",
                            },
                        },
                    },
                }
            },
            "type_converters": {
                "string": {"python_type": "str", "default_value": ""},
                "integer": {"python_type": "int", "default_value": 0},
                "float": {"python_type": "float", "default_value": 0.0},
                "date": {"python_type": "datetime.date", "default_value": None},
            },
        }

        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(test_config, f)

        self.manager = UnifiedDataTypeManager(config_file=str(self.config_file))

    def teardown_method(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_source_field_mapping(self):
        """测试数据源字段映射"""
        # 测试tushare映射
        tushare_mapping = self.manager.get_source_mapping("stock_daily", "tushare")
        expected_tushare = {
            "ts_code": "ts_code",
            "trade_date": "trade_date",
            "close": "close",
            "volume": "vol",
        }
        assert tushare_mapping == expected_tushare, "tushare字段映射不正确"

        # 测试akshare映射
        akshare_mapping = self.manager.get_source_mapping("stock_daily", "akshare")
        expected_akshare = {
            "ts_code": "symbol",
            "trade_date": "日期",
            "close": "收盘",
            "volume": "成交量",
        }
        assert akshare_mapping == expected_akshare, "akshare字段映射不正确"

    def test_reverse_field_mapping(self):
        """测试反向字段映射"""
        # 获取反向映射（从源字段到标准字段）
        reverse_tushare = self.manager.get_reverse_mapping("stock_daily", "tushare")
        expected_reverse = {
            "ts_code": "ts_code",
            "trade_date": "trade_date",
            "close": "close",
            "vol": "volume",
        }
        assert reverse_tushare == expected_reverse, "tushare反向映射不正确"

    def test_data_transformation(self):
        """测试数据转换"""
        # 模拟tushare原始数据
        tushare_data = {
            "ts_code": "000001.SZ",
            "trade_date": "20240101",
            "close": "10.50",
            "vol": "1000000",
        }

        # 转换为标准格式
        standard_data = self.manager.transform_data(
            data=tushare_data, data_type="stock_daily", source="tushare"
        )

        # 验证转换结果
        assert standard_data["ts_code"] == "000001.SZ"
        assert standard_data["trade_date"] == "20240101"  # 日期格式转换
        assert standard_data["close"] == 10.50  # 字符串转浮点数
        assert standard_data["volume"] == 1000000  # 字符串转整数

    def test_data_validation_during_transformation(self):
        """测试转换过程中的数据验证"""
        # 测试必需字段缺失
        incomplete_data = {
            "ts_code": "000001.SZ",
            # 缺少必需的trade_date和close
        }

        with pytest.raises(ValidationException) as exc_info:
            self.manager.transform_data(
                data=incomplete_data,
                data_type="stock_daily",
                source="tushare",
                strict_validation=True,
            )

        assert "必需字段" in str(exc_info.value) or "required field" in str(exc_info.value).lower()

        # 测试类型转换错误
        invalid_data = {
            "ts_code": "000001.SZ",
            "trade_date": "20240101",
            "close": "invalid_number",  # 无效的数字格式
            "vol": "1000000",
        }

        with pytest.raises(ValidationException):
            self.manager.transform_data(
                data=invalid_data, data_type="stock_daily", source="tushare", strict_validation=True
            )

    def test_batch_data_transformation(self):
        """测试批量数据转换"""
        # 模拟批量数据
        batch_data = [
            {"ts_code": "000001.SZ", "trade_date": "20240101", "close": "10.50", "vol": "1000000"},
            {"ts_code": "000002.SZ", "trade_date": "20240101", "close": "20.30", "vol": "2000000"},
            {"ts_code": "000003.SZ", "trade_date": "20240101", "close": "15.80", "vol": "1500000"},
        ]

        # 批量转换
        transformed_batch = self.manager.transform_batch_data(
            data_list=batch_data, data_type="stock_daily", source="tushare"
        )

        # 验证批量转换结果
        assert len(transformed_batch) == 3, "应该转换3条记录"

        for i, record in enumerate(transformed_batch):
            assert record["ts_code"] == batch_data[i]["ts_code"]
            assert isinstance(record["close"], float), "close应该被转换为浮点数"
            assert isinstance(record["volume"], int), "volume应该被转换为整数"


class TestConfigurationHotReload:
    """配置热更新测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = Path(self.temp_dir) / "data_types.yaml"

        # 初始配置
        self.initial_config = {
            "data_types": {
                "test_type": {
                    "name": "测试类型",
                    "fields": {"field1": {"type": "string", "required": True}},
                }
            },
            "type_converters": {"string": {"python_type": "str", "default_value": ""}},
        }

        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(self.initial_config, f)

        self.manager = UnifiedDataTypeManager(
            config_file=str(self.config_file), enable_hot_reload=True
        )

    def teardown_method(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_configuration_file_change_detection(self):
        """测试配置文件变更检测"""
        # 验证初始状态
        assert self.manager.is_registered("test_type"), "初始类型应该被注册"

        # 修改配置文件
        updated_config = {
            "data_types": {
                "test_type": {
                    "name": "更新的测试类型",
                    "fields": {
                        "field1": {"type": "string", "required": True},
                        "field2": {"type": "integer", "required": False},
                    },
                },
                "new_type": {
                    "name": "新类型",
                    "fields": {"id": {"type": "integer", "required": True}},
                },
            },
            "type_converters": {
                "string": {"python_type": "str", "default_value": ""},
                "integer": {"python_type": "int", "default_value": 0},
            },
        }

        # 写入更新的配置
        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(updated_config, f)

        # 触发热更新
        self.manager.reload_configuration()

        # 验证更新生效
        assert self.manager.is_registered("new_type"), "新类型应该被注册"

        updated_type_info = self.manager.get_type_info("test_type")
        assert updated_type_info["name"] == "更新的测试类型", "类型名称应该被更新"
        assert len(updated_type_info["fields"]) == 2, "字段数量应该被更新"

    def test_configuration_rollback_on_error(self):
        """测试配置错误时的回滚"""
        # 记录初始状态
        initial_types = self.manager.get_registered_types()

        # 写入无效配置
        invalid_config = {
            "data_types": {
                "invalid_type": {
                    "name": "无效类型",
                    # 缺少必需的fields字段
                }
            }
        }

        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(invalid_config, f)

        # 尝试重新加载（应该失败并回滚）
        with pytest.raises(ConfigurationException):
            self.manager.reload_configuration()

        # 验证配置回滚到之前的状态
        current_types = self.manager.get_registered_types()
        assert current_types == initial_types, "配置应该回滚到之前的状态"

    def test_configuration_change_callbacks(self):
        """测试配置变更回调"""
        callback_calls = []

        def config_change_callback(event_type: str, data: dict[str, Any]):
            callback_calls.append((event_type, data))

        # 注册回调
        self.manager.register_change_callback(config_change_callback)

        # 修改配置
        updated_config = self.initial_config.copy()
        updated_config["data_types"]["new_callback_type"] = {
            "name": "回调测试类型",
            "fields": {"id": {"type": "string", "required": True}},
        }

        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(updated_config, f)

        # 触发重新加载
        self.manager.reload_configuration()

        # 验证回调被调用
        assert len(callback_calls) > 0, "配置变更回调应该被调用"

        # 验证回调参数
        event_types = [call[0] for call in callback_calls]
        assert "type_added" in event_types, "应该有类型添加事件"


class TestPerformanceOptimization:
    """性能优化测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = Path(self.temp_dir) / "data_types.yaml"

        # 创建包含多个类型的配置
        config = {
            "data_types": {},
            "type_converters": {
                "string": {"python_type": "str", "default_value": ""},
                "integer": {"python_type": "int", "default_value": 0},
                "float": {"python_type": "float", "default_value": 0.0},
            },
            "global_settings": {"cache_mappings": True, "max_cache_size": 1000},
        }

        # 生成多个测试类型
        for i in range(50):
            type_name = f"test_type_{i}"
            config["data_types"][type_name] = {
                "name": f"测试类型{i}",
                "fields": {
                    "id": {"type": "integer", "required": True},
                    "name": {"type": "string", "required": True},
                    "value": {"type": "float", "required": False},
                },
                "source_mappings": {
                    "source1": {
                        "api_name": f"api_{i}",
                        "field_mappings": {"id": "id", "name": "name", "value": "value"},
                    }
                },
            }

        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(config, f)

        self.manager = UnifiedDataTypeManager(config_file=str(self.config_file))

    def teardown_method(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_mapping_cache_performance(self):
        """测试映射缓存性能"""
        import time

        # 预热缓存
        for i in range(10):
            self.manager.get_source_mapping(f"test_type_{i}", "source1")

        # 测试缓存命中性能
        start_time = time.time()

        for _ in range(1000):
            for i in range(10):
                mapping = self.manager.get_source_mapping(f"test_type_{i}", "source1")

        cached_duration = time.time() - start_time

        # 清除缓存
        self.manager.clear_cache()

        # 测试无缓存性能
        start_time = time.time()

        for _ in range(100):  # 减少次数，因为无缓存会更慢
            for i in range(10):
                mapping = self.manager.get_source_mapping(f"test_type_{i}", "source1")

        uncached_duration = time.time() - start_time

        # 验证缓存提升性能
        # 缓存版本应该明显更快（至少快5倍）
        performance_improvement = (uncached_duration * 10) / cached_duration
        assert performance_improvement > 5, f"缓存性能提升不足: {performance_improvement:.2f}x"

    def test_batch_transformation_performance(self):
        """测试批量转换性能"""
        import time

        # 生成大量测试数据
        test_data = []
        for i in range(1000):
            test_data.append({"id": str(i), "name": f"test_name_{i}", "value": str(i * 1.5)})

        # 测试批量转换性能
        start_time = time.time()

        transformed_data = self.manager.transform_batch_data(
            data_list=test_data, data_type="test_type_0", source="source1"
        )

        batch_duration = time.time() - start_time

        # 测试逐个转换性能
        start_time = time.time()

        individual_results = []
        for data in test_data:
            result = self.manager.transform_data(
                data=data, data_type="test_type_0", source="source1"
            )
            individual_results.append(result)

        individual_duration = time.time() - start_time

        # 验证批量转换更高效
        assert batch_duration < individual_duration, "批量转换应该更高效"

        # 验证结果一致性
        assert len(transformed_data) == len(individual_results), "结果数量应该一致"

        for i in range(len(transformed_data)):
            assert transformed_data[i] == individual_results[i], f"第{i}条记录转换结果不一致"

    def test_memory_usage_optimization(self):
        """测试内存使用优化"""
        import gc

        # 强制垃圾回收
        gc.collect()
        initial_objects = len(gc.get_objects())

        # 大量数据转换操作
        for batch in range(10):
            test_data = []
            for i in range(100):
                test_data.append(
                    {
                        "id": str(batch * 100 + i),
                        "name": f"test_{batch}_{i}",
                        "value": str((batch * 100 + i) * 1.5),
                    }
                )

            # 转换数据
            transformed = self.manager.transform_batch_data(
                data_list=test_data, data_type="test_type_0", source="source1"
            )

            # 清理引用
            del test_data
            del transformed

        # 强制垃圾回收
        gc.collect()
        final_objects = len(gc.get_objects())

        # 验证内存使用稳定
        object_growth = final_objects - initial_objects
        assert object_growth < 1000, f"内存使用增长过多: {object_growth} 个对象"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
