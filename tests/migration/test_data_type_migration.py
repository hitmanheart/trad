#!/usr/bin/env python3
"""
数据类型键名迁移测试套件

测试策略：
1. 单元测试 - 兼容性层功能测试
2. 集成测试 - 服务间协作测试
3. 端到端测试 - 完整业务流程测试
4. 回归测试 - 确保现有功能不受影响
"""

import warnings
from unittest.mock import patch

import pytest

from core.config.data_type_compatibility import (
    DataTypeCompatibilityManager,
    compatible_data_access,
    get_compatibility_manager,
    normalize_data_type_config,
    set_migration_mode,
    validate_data_type_usage,
)
from services.gap_analysis_service import GapAnalysisService
from trad_data.data_type_definitions import DataType
from trad_data.metadata import SUPPORTED_DATA_TYPES, get_meta_manager


class TestDataTypeCompatibilityManager:
    """兼容性管理器单元测试"""

    def test_key_normalization_compatible_mode(self):
        """测试兼容模式下的键名标准化"""
        manager = DataTypeCompatibilityManager("compatible")

        # 测试旧键名转换
        assert manager.normalize_key("fund") == "fund_data"

        # 测试新键名保持不变
        assert manager.normalize_key("fund_data") == "fund_data"
        assert manager.normalize_key("stock") == "stock"

    def test_key_normalization_strict_new_mode(self):
        """测试严格新键名模式"""
        manager = DataTypeCompatibilityManager("strict_new")

        # 新键名模式下，旧键名也转换为新键名
        assert manager.normalize_key("fund") == "fund_data"
        assert manager.normalize_key("fund_data") == "fund_data"

    def test_key_normalization_strict_old_mode(self):
        """测试严格旧键名模式"""
        manager = DataTypeCompatibilityManager("strict_old")

        # 旧键名模式下，保持旧键名
        assert manager.normalize_key("fund") == "fund"
        assert manager.normalize_key("fund_data") == "fund_data"

    def test_dict_key_normalization(self):
        """测试字典键名标准化"""
        manager = DataTypeCompatibilityManager("compatible")

        input_dict = {"fund": "some_value", "stock": "another_value", "other_key": "unchanged"}

        result = manager.normalize_dict_keys(input_dict)
        expected = {"fund_data": "some_value", "stock": "another_value", "other_key": "unchanged"}

        assert result == expected

    def test_compatible_key_retrieval(self):
        """测试兼容键名获取"""
        manager = DataTypeCompatibilityManager("compatible")

        # 兼容模式下优先使用新键名
        assert manager.get_compatible_key("fund") == "fund_data"
        assert manager.get_compatible_key("fund_data") == "fund_data"

    def test_key_support_validation(self):
        """测试键名支持验证"""
        compatible_manager = DataTypeCompatibilityManager("compatible")
        strict_new_manager = DataTypeCompatibilityManager("strict_new")
        strict_old_manager = DataTypeCompatibilityManager("strict_old")

        # 兼容模式支持所有键名
        assert compatible_manager.supports_key("fund")
        assert compatible_manager.supports_key("fund_data")

        # 严格新键名模式不支持旧键名
        assert not strict_new_manager.supports_key("fund")
        assert strict_new_manager.supports_key("fund_data")

        # 严格旧键名模式不支持新键名
        assert strict_old_manager.supports_key("fund")
        assert not strict_old_manager.supports_key("fund_data")

    def test_deprecation_warnings(self):
        """测试弃用警告"""
        manager = DataTypeCompatibilityManager("compatible")

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")

            # 第一次使用旧键名应该产生警告
            manager.normalize_key("fund")
            assert len(w) == 1
            assert issubclass(w[0].category, DeprecationWarning)
            assert "fund" in str(w[0].message)
            assert "fund_data" in str(w[0].message)

            # 再次使用相同旧键名不应该重复警告
            manager.normalize_key("fund")
            assert len(w) == 1


class TestCompatibleDataAccessDecorator:
    """兼容数据访问装饰器测试"""

    def test_decorator_with_string_args(self):
        """测试装饰器处理字符串参数"""

        @compatible_data_access
        def mock_function(data_type: str):
            return data_type

        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.normalize_key.return_value = "fund_data"

            result = mock_function("fund")
            assert result == "fund_data"
            mock_manager.return_value.normalize_key.assert_called_with("fund")

    def test_decorator_with_dict_args(self):
        """测试装饰器处理字典参数"""

        @compatible_data_access
        def mock_function(config: dict):
            return config

        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.normalize_dict_keys.return_value = {"fund_data": "value"}

            result = mock_function({"fund": "value"})
            assert result == {"fund_data": "value"}

    def test_decorator_with_kwargs(self):
        """测试装饰器处理关键字参数"""

        @compatible_data_access
        def mock_function(data_type=None, data_types=None):
            return {"data_type": data_type, "data_types": data_types}

        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.normalize_key.return_value = "fund_data"

            result = mock_function(data_type="fund", data_types=["fund", "stock"])

            assert result["data_type"] == "fund_data"
            assert result["data_types"] == ["fund_data", "stock"]


class TestDataTypeValidation:
    """数据类型验证测试"""

    def test_validate_single_data_type(self):
        """测试单个数据类型验证"""
        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.supports_key.return_value = True
            mock_manager.return_value.normalize_key.return_value = "fund_data"

            result = validate_data_type_usage("fund")
            assert result == ["fund_data"]

    def test_validate_multiple_data_types(self):
        """测试多个数据类型验证"""
        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.supports_key.return_value = True
            mock_manager.return_value.normalize_key.side_effect = (
                lambda x: "fund_data" if x == "fund" else x
            )

            result = validate_data_type_usage(["fund", "stock"])
            assert result == ["fund_data", "stock"]

    def test_validate_unsupported_data_type(self):
        """测试不支持的数据类型验证"""
        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.supports_key.return_value = False
            mock_manager.return_value.migration_mode = "strict_new"

            with pytest.raises(ValueError, match="不支持的数据类型键名"):
                validate_data_type_usage("fund")


class TestIntegrationWithServices:
    """服务集成测试"""

    def setup_method(self):
        """测试前设置"""
        # 设置为兼容模式
        set_migration_mode("compatible")

    def test_meta_manager_compatibility(self):
        """测试元数据管理器兼容性"""
        # 测试旧键名仍能获取管理器
        with patch("trad_data.metadata.get_compatibility_manager") as mock_compat:
            mock_compat.return_value.normalize_key.return_value = "fund_data"

            # 这应该不会抛出异常
            try:
                manager = get_meta_manager("fund")
                # 验证返回的是正确的管理器类型
                assert manager is not None
            except Exception as e:
                pytest.fail(f"获取元数据管理器失败: {e}")

    def test_catalog_service_compatibility(self):
        """测试目录服务兼容性"""
        with patch("core.data.catalog_service.get_compatibility_manager") as mock_compat:
            mock_compat.return_value.normalize_key.return_value = "fund_data"

            from core.di.bootstrap import get_initialized_container
            from core.interfaces.data_catalog_service import IDataCatalogService

            container = get_initialized_container()
            catalog_service = container.get(IDataCatalogService)

            # 测试使用旧键名构建快照
            with patch.object(catalog_service, "scan_data_directory") as mock_scan:
                mock_scan.return_value = []

                try:
                    snapshot = catalog_service.build_snapshot(["fund"])
                    assert snapshot is not None
                except Exception as e:
                    pytest.fail(f"构建快照失败: {e}")

    def test_gap_analysis_service_compatibility(self):
        """测试缺口分析服务兼容性"""
        with patch("services.gap_analysis_service.get_compatibility_manager") as mock_compat:
            mock_compat.return_value.normalize_key.return_value = "fund_data"

            # 测试使用旧枚举值进行分析
            gap_service = GapAnalysisService()

            with patch.object(gap_service, "_get_symbols_for_analysis") as mock_symbols:
                mock_symbols.return_value = []
                with patch.object(gap_service, "_analyze_symbol_gaps") as mock_analyze:
                    mock_analyze.return_value = []

                    try:
                        # 使用FUND_DATA枚举（应该被兼容性层处理）
                        result = gap_service.analyze_gaps(data_type=DataType.FUND_DATA)
                        assert result is not None
                    except Exception as e:
                        pytest.fail(f"缺口分析失败: {e}")


class TestEndToEndMigration:
    """端到端迁移测试"""

    def test_migration_mode_switching(self):
        """测试迁移模式切换"""
        # 测试从兼容模式切换到严格新键名模式
        set_migration_mode("compatible")
        manager = get_compatibility_manager()
        assert manager.migration_mode == "compatible"

        set_migration_mode("strict_new")
        manager = get_compatibility_manager()
        assert manager.migration_mode == "strict_new"

    def test_config_normalization(self):
        """测试配置标准化"""
        config = {"fund": {"enabled": True}, "stock": {"enabled": False}, "other": {"value": 123}}

        with patch("core.config.data_type_compatibility.get_compatibility_manager") as mock_manager:
            mock_manager.return_value.normalize_dict_keys.return_value = {
                "fund_data": {"enabled": True},
                "stock": {"enabled": False},
                "other": {"value": 123},
            }

            result = normalize_data_type_config(config)
            expected = {
                "fund_data": {"enabled": True},
                "stock": {"enabled": False},
                "other": {"value": 123},
            }

            assert result == expected


class TestRegressionSuite:
    """回归测试套件"""

    def test_existing_functionality_preserved(self):
        """测试现有功能保持不变"""
        # 确保新键名的使用不受影响
        set_migration_mode("compatible")

        # 测试SUPPORTED_DATA_TYPES仍然包含所有必要的键
        assert "fund_data" in SUPPORTED_DATA_TYPES
        assert "fund" in SUPPORTED_DATA_TYPES  # 兼容性支持
        assert "stock" in SUPPORTED_DATA_TYPES

        # 测试新键名直接使用
        try:
            manager = get_meta_manager("fund_data")
            assert manager is not None
        except Exception as e:
            pytest.fail(f"新键名使用失败: {e}")

    def test_performance_impact(self):
        """测试性能影响"""
        import time

        set_migration_mode("compatible")

        # 测试兼容性层的性能开销
        start_time = time.time()

        for _ in range(1000):
            manager = get_compatibility_manager()
            manager.normalize_key("fund")

        end_time = time.time()
        duration = end_time - start_time

        # 确保性能开销在可接受范围内（1000次调用应在1秒内完成）
        assert duration < 1.0, f"兼容性层性能开销过大: {duration}秒"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
