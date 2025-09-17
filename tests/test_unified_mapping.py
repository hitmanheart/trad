"""统一映射模块测试

测试新的统一映射架构的功能完整性和向后兼容性
"""

from datetime import time

import pandas as pd
import pytest

from core.mapping import get_unified_mapper
from core.mapping.adapters import (
    get_data_source_mapper,
    get_env_threshold_mapper,
    get_market_state_mapper,
    get_tushare_mapper,
)
from core.mapping.exceptions import MappingError, UnsupportedSourceError


class TestUnifiedMapper:
    """统一映射器测试"""

    def setup_method(self):
        """测试前准备"""
        self.mapper = get_unified_mapper()

    def test_data_field_mapping_akshare(self):
        """测试AKShare数据字段映射"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {
                "日期": ["2024-01-01", "2024-01-02"],
                "股票代码": ["000001.SZ", "000002.SZ"],
                "开盘": [10.0, 11.0],
                "最高": [10.5, 11.5],
                "最低": [9.8, 10.8],
                "收盘": [10.2, 11.2],
                "成交量": [1000000, 1100000],
            }
        )

        # 执行映射
        result = self.mapper.map_akshare_fields(test_data)

        # 验证结果
        assert "date" in result.columns
        assert "symbol" in result.columns
        assert "open" in result.columns
        assert "high" in result.columns
        assert "low" in result.columns
        assert "close" in result.columns
        assert "volume" in result.columns

        # 验证数据完整性
        assert len(result) == 2
        assert result["open"].iloc[0] == 10.0

    def test_data_field_mapping_tushare(self):
        """测试Tushare数据字段映射"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {
                "trade_date": ["20240101", "20240102"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "open": [10.0, 11.0],
                "high": [10.5, 11.5],
                "low": [9.8, 10.8],
                "close": [10.2, 11.2],
                "vol": [1000000, 1100000],
            }
        )

        # 执行映射
        result = self.mapper.map_tushare_fields(test_data)

        # 验证结果
        assert "date" in result.columns
        assert "symbol" in result.columns
        assert "volume" in result.columns
        assert len(result) == 2

    def test_data_field_mapping_baostock(self):
        """测试BaoStock数据字段映射"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02"],
                "code": ["sz.000001", "sz.000002"],
                "open": [10.0, 11.0],
                "high": [10.5, 11.5],
                "low": [9.8, 10.8],
                "close": [10.2, 11.2],
                "volume": [1000000, 1100000],
            }
        )

        # 执行映射
        result = self.mapper.map_baostock_fields(test_data)

        # 验证结果
        assert "symbol" in result.columns
        assert len(result) == 2

    def test_market_state_mapping(self):
        """测试市场状态映射"""
        # 测试A股市场状态映射
        assert self.mapper.map_market_state("开盘", "A股") == "OPEN"
        assert self.mapper.map_market_state("收盘", "A股") == "CLOSED"
        assert self.mapper.map_market_state("休市", "A股") == "CLOSED"

        # 测试港股市场状态映射
        assert self.mapper.map_market_state("OPEN", "港股") == "OPEN"
        assert self.mapper.map_market_state("CLOSED", "港股") == "CLOSED"

    def test_trading_session_mapping(self):
        """测试交易时段映射"""
        # 测试A股交易时段
        morning_time = time(10, 30)  # 上午10:30
        afternoon_time = time(14, 30)  # 下午2:30
        evening_time = time(18, 0)  # 晚上6:00

        assert self.mapper.map_trading_session(morning_time, "A股") == "MORNING"
        assert self.mapper.map_trading_session(afternoon_time, "A股") == "AFTERNOON"
        assert self.mapper.map_trading_session(evening_time, "A股") == "CLOSED"

    def test_threshold_mapping(self):
        """测试阈值映射"""
        # 创建环境指标
        env_indicators = {"volatility": 0.02, "volume_ratio": 1.5, "market_trend": 0.8}

        # 测试默认策略阈值映射
        thresholds = self.mapper.map_environment_to_threshold(env_indicators, "default")

        # 验证结果
        assert isinstance(thresholds, dict)
        assert len(thresholds) > 0

    def test_batch_processing(self):
        """测试批量处理"""
        # 创建元组列表格式的测试数据
        datasets = [
            (
                pd.DataFrame({"日期": ["2024-01-01"], "股票代码": ["000001.SZ"], "开盘": [10.0]}),
                "akshare",
            ),
            (
                pd.DataFrame(
                    {"trade_date": ["20240101"], "ts_code": ["000001.SZ"], "open": [10.0]}
                ),
                "tushare",
            ),
        ]

        # 执行批量映射
        results = self.mapper.batch_map_data_fields(datasets)

        # 验证结果
        assert len(results) == 2
        assert "date" in results[0].columns  # akshare结果
        assert "symbol" in results[0].columns
        assert "date" in results[1].columns  # tushare结果
        assert "symbol" in results[1].columns


class TestAdapters:
    """适配器测试 - 验证向后兼容性"""

    def setup_method(self):
        """测试前准备"""
        self.data_mapper = get_data_source_mapper()
        self.tushare_mapper = get_tushare_mapper()
        self.market_mapper = get_market_state_mapper()
        self.threshold_mapper = get_env_threshold_mapper()

    def test_data_source_mapper_compatibility(self):
        """测试数据源映射器向后兼容性"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {"日期": ["2024-01-01"], "股票代码": ["000001.SZ"], "开盘": [10.0]}
        )

        # 测试原有接口
        result = self.data_mapper.map_akshare_fields(test_data)
        assert "date" in result.columns

        # 测试映射字典属性
        mapping = self.data_mapper.akshare_mapping
        assert isinstance(mapping, dict)
        assert "日期" in mapping

    def test_tushare_mapper_compatibility(self):
        """测试Tushare映射器向后兼容性"""
        # 创建测试数据
        test_data = pd.DataFrame(
            {"trade_date": ["20240101"], "ts_code": ["000001.SZ"], "open": [10.0]}
        )

        # 测试静态方法
        result = self.tushare_mapper.map_price(test_data)
        assert "date" in result.columns

        # 测试映射字典属性
        mapping = self.tushare_mapper.price_mapping
        assert isinstance(mapping, dict)
        assert "trade_date" in mapping

    def test_market_state_mapper_compatibility(self):
        """测试市场状态映射器向后兼容性"""
        # 测试状态映射
        result = self.market_mapper.map_state("开盘", "A股")
        assert result == "OPEN"

        # 测试交易时段
        session = self.market_mapper.get_trading_session(time(10, 30), "A股")
        assert session == "MORNING"

        # 测试交易时间判断
        is_trading = self.market_mapper.is_trading_time(time(10, 30), "A股")
        assert isinstance(is_trading, bool)

    def test_threshold_mapper_compatibility(self):
        """测试阈值映射器向后兼容性"""
        # 创建环境指标
        env_indicators = {"volatility": 0.02, "volume_ratio": 1.5}

        # 测试阈值映射
        thresholds = self.threshold_mapper.map_environment_to_threshold(env_indicators)
        assert isinstance(thresholds, dict)

        # 测试阈值验证
        validation = self.threshold_mapper.validate_thresholds(thresholds, "default")
        assert isinstance(validation, dict)


class TestErrorHandling:
    """错误处理测试"""

    def setup_method(self):
        """测试前准备"""
        self.mapper = get_unified_mapper()

    def test_unsupported_source_error(self):
        """测试不支持的数据源错误"""
        test_data = pd.DataFrame({"col1": [1, 2, 3]})

        with pytest.raises(UnsupportedSourceError):
            self.mapper.map_data_fields(test_data, "unsupported_source")

    def test_invalid_market_error(self):
        """测试无效市场错误"""
        with pytest.raises(MappingError):
            self.mapper.map_market_state("开盘", "invalid_market")

    def test_configuration_error(self):
        """测试配置错误"""
        # 这里可以测试配置文件缺失或格式错误的情况
        # 具体实现取决于配置管理器的错误处理逻辑
        pass


class TestPerformance:
    """性能测试"""

    def setup_method(self):
        """测试前准备"""
        self.mapper = get_unified_mapper()

    def test_large_dataset_mapping(self):
        """测试大数据集映射性能"""
        # 创建大数据集
        large_data = pd.DataFrame(
            {
                "日期": ["2024-01-01"] * 10000,
                "股票代码": ["000001.SZ"] * 10000,
                "开盘": [10.0] * 10000,
                "收盘": [10.2] * 10000,
            }
        )

        # 测试映射性能
        import time

        start_time = time.time()
        result = self.mapper.map_akshare_fields(large_data)
        end_time = time.time()

        # 验证结果和性能
        assert len(result) == 10000
        assert (end_time - start_time) < 5.0  # 应该在5秒内完成

    def test_batch_processing_performance(self):
        """测试批量处理性能"""
        # 创建多个数据集
        datasets = {}
        for i in range(10):
            datasets[f"dataset_{i}"] = pd.DataFrame(
                {
                    "日期": ["2024-01-01"] * 1000,
                    "股票代码": [f"00000{i}.SZ"] * 1000,
                    "开盘": [10.0] * 1000,
                }
            )

        # 测试批量处理性能
        import time

        start_time = time.time()
        results = self.mapper.batch_map_data_fields(datasets, "akshare")
        end_time = time.time()

        # 验证结果和性能
        assert len(results) == 10
        assert (end_time - start_time) < 10.0  # 应该在10秒内完成


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
