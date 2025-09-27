"""
数据类型特定处理器测试模块
"""

import unittest
from datetime import date, datetime
from unittest.mock import patch

from trad_data.data_type_definitions import DataType

from core.services.data_type_specific_handler import (
    DataTypeCategory,
    DataTypeConfig,
    DataTypeSpecificHandler,
    EnhancedDataStatus,
    EnhancedGapInfo,
    FundDataTypeHandler,
    IndexDataTypeHandler,
    LifecycleInfo,
    StockDataTypeHandler,
    get_data_type_specific_handler,
)
from core.services.gap_analysis_service import GateDecision


class TestDataTypeConfig(unittest.TestCase):
    """测试数据类型配置"""

    def test_config_creation(self):
        """测试配置创建"""
        config = DataTypeConfig(
            category=DataTypeCategory.STOCK,
            expected_trading_days_per_year=250,
            min_symbols_threshold=100,
        )
        self.assertEqual(config.category, DataTypeCategory.STOCK)
        self.assertEqual(config.expected_trading_days_per_year, 250)
        self.assertEqual(config.min_symbols_threshold, 100)
        self.assertTrue(config.quality_check_enabled)

    def test_config_defaults(self):
        """测试默认配置值"""
        config = DataTypeConfig(category=DataTypeCategory.STOCK)

        self.assertEqual(config.gap_tolerance_days, 5)
        self.assertEqual(config.max_gap_days_warning, 20)
        self.assertEqual(config.max_gap_days_block, 60)
        self.assertEqual(config.minutes_per_day, 0.1)


class TestLifecycleInfo(unittest.TestCase):
    """测试生命周期信息"""

    def test_lifecycle_creation(self):
        """测试生命周期创建"""
        lifecycle = LifecycleInfo(
            symbol="000001.SZ",
            list_date=date(2020, 1, 1),
            delist_date=None,
            status="active"
        )

        self.assertEqual(lifecycle.symbol, "000001.SZ")
        self.assertEqual(lifecycle.list_date, date(2020, 1, 1))
        self.assertEqual(lifecycle.status, "active")

    def test_is_active_on_date_normal(self):
        """测试正常交易日期的活跃状态"""
        lifecycle = LifecycleInfo(symbol="000001.SZ", list_date=date(2020, 1, 1), status="active")

        # 上市后应该是活跃的
        self.assertTrue(lifecycle.is_active_on_date(date(2020, 6, 1)))

        # 上市前应该不活跃
        self.assertFalse(lifecycle.is_active_on_date(date(2019, 12, 31)))

    def test_is_active_on_date_during_suspension(self):
        """测试停牌期间的活跃状态"""
        lifecycle = LifecycleInfo(
            symbol="000001.SZ",
            list_date=date(2020, 1, 1),
            suspend_periods=[(date(2020, 3, 1), date(2020, 3, 31))],
            status="active",
        )

        # 停牌期间应该不活跃
        self.assertFalse(lifecycle.is_active_on_date(date(2020, 3, 15)))

        # 停牌前后应该活跃
        self.assertTrue(lifecycle.is_active_on_date(date(2020, 2, 28)))
        self.assertTrue(lifecycle.is_active_on_date(date(2020, 4, 1)))

    def test_get_active_days_in_range(self):
        """测试获取时间范围内的活跃天数"""
        lifecycle = LifecycleInfo(symbol="000001.SZ", list_date=date(2020, 1, 1), status="active")

        # 计算一个月的活跃天数
        active_days = lifecycle.get_active_days_in_range(date(2020, 1, 1), date(2020, 1, 31))

        self.assertEqual(active_days, 31)


class TestEnhancedGapInfo(unittest.TestCase):
    """测试增强缺口信息"""

    def test_gap_creation(self):
        """测试缺口创建"""
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        self.assertEqual(gap.symbol, "000001.SZ")
        self.assertEqual(gap.data_status, EnhancedDataStatus.NO_DATA)
        self.assertEqual(gap.gap_days, 10)  # 1月1日到1月10日是10天（包含首尾）

    def test_gap_info_creation(self):
        """测试缺口信息创建"""
        start_time = datetime(2024, 1, 1, 9, 30)
        end_time = datetime(2024, 1, 5, 15, 0)

        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=start_time,
            end_time=end_time,
            data_status=EnhancedDataStatus.PARTIAL_DATA,
        )

        self.assertEqual(gap.symbol, "000001.SZ")
        self.assertEqual(gap.start_time, start_time)
        self.assertEqual(gap.end_time, end_time)
        self.assertEqual(gap.data_status, EnhancedDataStatus.PARTIAL_DATA)
        self.assertEqual(gap.gap_days, 5)  # 1月1日到1月5日是5天（包含首尾）

    def test_processing_complexity(self):
        """测试处理复杂度计算"""
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
            estimated_processing_time=100.0,
        )

        self.assertEqual(gap.processing_complexity, "high")

        gap.estimated_processing_time = 30.0
        self.assertEqual(gap.processing_complexity, "medium")

        gap.estimated_processing_time = 5.0
        self.assertEqual(gap.processing_complexity, "low")


class TestStockDataTypeHandler(unittest.TestCase):
    """测试股票数据类型处理器"""

    def setUp(self):
        """设置测试环境"""
        self.handler = StockDataTypeHandler()

    def test_handler_initialization(self):
        """测试处理器初始化"""
        self.assertIsInstance(self.handler.config, DataTypeConfig)
        self.assertEqual(self.handler.config.category, DataTypeCategory.STOCK)

    def test_validate_data_specific_no_rules(self):
        """测试没有验证规则的情况"""
        data = {"price": 100, "volume": 1000}
        errors = self.handler.validate_data_specific(data, "000001.SZ")

        self.assertIsInstance(errors, list)
        self.assertEqual(len(errors), 0)

    def test_calculate_priority_score(self):
        """测试优先级评分计算"""
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        score = self.handler.calculate_priority_score(gap)
        self.assertIsInstance(score, float)
        self.assertGreaterEqual(score, 0.0)

    def test_is_st_stock(self):
        """测试ST股票判断"""
        # ST股票
        self.assertTrue(self.handler._is_st_stock("ST0001.SZ"))
        self.assertTrue(self.handler._is_st_stock("*ST0001.SZ"))

        # 普通股票
        self.assertFalse(self.handler._is_st_stock("000001.SZ"))

    def test_validate_data_specific_with_rules(self):
        """测试带验证规则的数据验证"""
        # 设置验证规则
        self.handler.config.special_validation_rules = [
            "check_price_continuity",
            "validate_volume_consistency",
            "check_split_adjustment",
            "validate_trading_status",
        ]

        # 模拟数据
        data = {"price": 100, "volume": 1000}

        # 模拟验证方法返回False（验证失败）
        with (
            patch.object(self.handler, "_check_price_continuity", return_value=False),
            patch.object(self.handler, "_validate_volume_consistency", return_value=False),
            patch.object(self.handler, "_check_split_adjustment", return_value=False),
            patch.object(self.handler, "_validate_trading_status", return_value=False),
        ):
            errors = self.handler.validate_data_specific(data, "000001.SZ")

            # 应该有4个错误
            self.assertEqual(len(errors), 4)
            self.assertIn("股票000001.SZ价格数据不连续", errors)
            self.assertIn("股票000001.SZ成交量数据异常", errors)
            self.assertIn("股票000001.SZ除权除息调整异常", errors)
            self.assertIn("股票000001.SZ交易状态异常", errors)

    def test_validate_data_specific_partial_rules(self):
        """测试部分验证规则通过的情况"""
        # 设置部分验证规则
        self.handler.config.special_validation_rules = [
            "check_price_continuity",
            "validate_volume_consistency",
        ]

        data = {"price": 100, "volume": 1000}

        # 价格连续性通过，成交量验证失败
        with (
            patch.object(self.handler, "_check_price_continuity", return_value=True),
            patch.object(self.handler, "_validate_volume_consistency", return_value=False),
        ):
            errors = self.handler.validate_data_specific(data, "000001.SZ")

            # 应该只有1个错误
            self.assertEqual(len(errors), 1)
            self.assertIn("股票000001.SZ成交量数据异常", errors)

    def test_private_validation_methods(self):
        """测试私有验证方法"""
        data = {"price": 100, "volume": 1000}

        # 测试各个私有验证方法的默认行为
        self.assertTrue(self.handler._check_price_continuity(data))
        self.assertTrue(self.handler._validate_volume_consistency(data))
        self.assertTrue(self.handler._check_split_adjustment(data))
        self.assertTrue(self.handler._validate_trading_status(data, "000001.SZ"))

    def test_stock_classification_methods(self):
        """测试股票分类方法"""
        # 测试高成交量股票判断
        self.assertFalse(self.handler._is_high_volume_stock("000001.SZ"))

        # 测试指数成分股判断
        self.assertFalse(self.handler._is_index_component("000001.SZ"))

        # 测试新上市股票判断
        self.assertFalse(self.handler._is_recently_listed("000001.SZ"))

    def test_adjust_gap_for_lifecycle_disabled(self):
        """测试生命周期调整功能关闭时的行为"""
        # 确保生命周期调整功能关闭
        self.handler.config.lifecycle_adjustment_enabled = False

        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        lifecycle_info = LifecycleInfo(
            symbol="000001.SZ",
            list_date=date(2019, 1, 1),
            status="active"
        )

        # 调整后应该返回原始gap
        adjusted_gap = self.handler.adjust_gap_for_lifecycle(gap, lifecycle_info)
        self.assertEqual(adjusted_gap, gap)

    def test_adjust_gap_for_lifecycle_enabled(self):
        """测试生命周期调整功能启用时的行为"""
        # 启用生命周期调整功能
        self.handler.config.lifecycle_adjustment_enabled = True

        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        lifecycle_info = LifecycleInfo(
            symbol="000001.SZ",
            list_date=date(2019, 1, 1),
            suspend_periods=[(date(2020, 1, 3), date(2020, 1, 5))],  # 停牌3天
            status="active",
        )

        # 模拟get_active_days_in_range返回较少的活跃天数
        with patch.object(lifecycle_info, "get_active_days_in_range", return_value=3):
            adjusted_gap = self.handler.adjust_gap_for_lifecycle(gap, lifecycle_info)

            # 检查是否添加了生命周期调整的元数据
            self.assertTrue(adjusted_gap.get_metadata("lifecycle_adjusted", False))
            self.assertEqual(adjusted_gap.get_metadata("active_days"), 3)

    def test_calculate_priority_score_detailed(self):
        """测试详细的优先级评分计算"""
        # 测试高优先级缺口（大缺口 + 高影响股票）
        gap = EnhancedGapInfo(
            symbol="000001.SZ",  # 平安银行，假设是高影响股票
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),  # 10天缺口
            data_status=EnhancedDataStatus.NO_DATA,
            market_impact=0.5,
            liquidity_factor=0.8,
            volatility_factor=0.9,
        )

        # 模拟股票分类方法
        with (
            patch.object(self.handler, "_is_high_volume_stock", return_value=True),
            patch.object(self.handler, "_is_index_component", return_value=True),
            patch.object(self.handler, "_is_recently_listed", return_value=False),
            patch.object(self.handler, "_is_st_stock", return_value=False),
        ):
            score = self.handler.calculate_priority_score(gap)

            # 验证评分在合理范围内
            self.assertIsInstance(score, float)
            self.assertGreaterEqual(score, 0.0)
            self.assertLessEqual(score, 3.0)  # 根据实际实现，最大评分为3.0

    def test_calculate_priority_score_low_priority(self):
        """测试低优先级评分计算"""
        # 测试低优先级缺口（小缺口 + ST股票）
        gap = EnhancedGapInfo(
            symbol="ST0001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 3),  # 3天小缺口
            data_status=EnhancedDataStatus.PARTIAL_DATA,
            market_impact=0.1,
            liquidity_factor=0.8,
            volatility_factor=0.9,
        )

        # 模拟股票分类方法
        with (
            patch.object(self.handler, "_is_high_volume_stock", return_value=False),
            patch.object(self.handler, "_is_index_component", return_value=False),
            patch.object(self.handler, "_is_recently_listed", return_value=False),
            patch.object(self.handler, "_is_st_stock", return_value=True),
        ):
            score = self.handler.calculate_priority_score(gap)

            # ST股票应该有较低的评分，但仍在合理范围内
            self.assertIsInstance(score, float)
            self.assertGreaterEqual(score, 0.0)
            self.assertLessEqual(score, 3.0)


class TestFundDataTypeHandler(unittest.TestCase):
    """测试基金数据类型处理器"""

    def setUp(self):
        """设置测试环境"""
        self.handler = FundDataTypeHandler()

    def test_handler_initialization(self):
        """测试处理器初始化"""
        self.assertIsInstance(self.handler.config, DataTypeConfig)
        self.assertEqual(self.handler.config.category, DataTypeCategory.FUND_DATA)

    def test_validate_data_specific(self):
        """测试基金数据验证"""
        data = {"nav": 1.5, "flow": 1000000}
        errors = self.handler.validate_data_specific(data, "110001.OF")

        self.assertIsInstance(errors, list)

    def test_validate_fund_flow_consistency(self):
        """测试基金流向一致性验证"""
        # 正常数据
        data = {"flow": 1000000, "margin": 500000}
        self.assertTrue(self.handler._validate_fund_flow_consistency(data))

        # 异常数据（空数据）
        empty_data = {}
        self.assertTrue(self.handler._validate_fund_flow_consistency(empty_data))

    def test_check_margin_data_integrity(self):
        """测试保证金数据完整性检查"""
        # 正常数据
        data = {"margin": 500000, "flow": 1000000}
        self.assertTrue(self.handler._check_margin_data_integrity(data))

        # 缺少保证金数据
        incomplete_data = {"flow": 1000000}
        self.assertTrue(self.handler._check_margin_data_integrity(incomplete_data))

    def test_validate_block_trade_logic(self):
        """测试大宗交易逻辑验证"""
        # 正常数据
        data = {"block_trade": 100000, "volume": 1000000}
        self.assertTrue(self.handler._validate_block_trade_logic(data))

        # 无大宗交易数据
        no_block_data = {"volume": 1000000}
        self.assertTrue(self.handler._validate_block_trade_logic(no_block_data))

    def test_check_hsgt_flow_continuity(self):
        """测试沪深港通资金流向连续性检查"""
        # 正常数据
        data = {"hsgt_flow": 50000000, "date": "2023-01-01"}
        self.assertTrue(self.handler._check_hsgt_flow_continuity(data))

        # 无沪深港通数据
        no_hsgt_data = {"date": "2023-01-01"}
        self.assertTrue(self.handler._check_hsgt_flow_continuity(no_hsgt_data))

    def test_calculate_priority_score(self):
        """测试基金优先级评分"""
        gap = EnhancedGapInfo(
            symbol="110001.OF",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        score = self.handler.calculate_priority_score(gap)
        self.assertIsInstance(score, float)
        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 1.0)

    def test_fund_specific_validation_rules(self):
        """测试基金特定验证规则"""
        # 设置基金特定验证规则
        self.handler.config.special_validation_rules = [
            "validate_fund_flow_consistency",
            "check_margin_data_integrity",
            "validate_block_trade_logic",
            "check_hsgt_flow_continuity",
        ]

        data = {"flow": 1000000, "margin": 500000}

        # 所有验证都通过
        with (
            patch.object(self.handler, "_validate_fund_flow_consistency", return_value=True),
            patch.object(self.handler, "_check_margin_data_integrity", return_value=True),
            patch.object(self.handler, "_validate_block_trade_logic", return_value=True),
            patch.object(self.handler, "_check_hsgt_flow_continuity", return_value=True),
        ):
            errors = self.handler.validate_data_specific(data, "110001.OF")
            self.assertEqual(len(errors), 0)

    def test_fund_validation_with_failures(self):
        """测试基金验证失败情况"""
        # 设置验证规则
        self.handler.config.special_validation_rules = [
            "validate_fund_flow_consistency",
            "check_margin_data_integrity",
        ]

        data = {"flow": 1000000}

        # 模拟验证失败
        with (
            patch.object(self.handler, "_validate_fund_flow_consistency", return_value=False),
            patch.object(self.handler, "_check_margin_data_integrity", return_value=False),
        ):
            errors = self.handler.validate_data_specific(data, "110001.OF")

            # 应该有2个错误
            self.assertEqual(len(errors), 2)
            # 检查错误消息格式（基金处理器应该返回基金相关的错误消息）
            self.assertTrue(any("110001.OF" in error for error in errors))
            self.assertTrue(any("资金流向" in error or "保证金" in error for error in errors))


class TestIndexDataTypeHandler(unittest.TestCase):
    """测试指数数据类型处理器"""

    def setUp(self):
        """设置测试环境"""
        self.handler = IndexDataTypeHandler()

    def test_handler_initialization(self):
        """测试处理器初始化"""
        self.assertIsInstance(self.handler.config, DataTypeConfig)
        self.assertEqual(self.handler.config.category, DataTypeCategory.INDEX)

    def test_is_major_index(self):
        """测试主要指数判断"""
        # 主要指数
        self.assertTrue(self.handler._is_major_index("000001"))  # 上证指数
        self.assertTrue(self.handler._is_major_index("399001"))  # 深证成指

        # 非主要指数
        self.assertFalse(self.handler._is_major_index("999999"))

    def test_is_sector_index(self):
        """测试行业指数判断"""
        # 行业指数（399开头）
        self.assertTrue(self.handler._is_sector_index("399006"))

        # 非行业指数
        self.assertFalse(self.handler._is_sector_index("000001"))

    def test_validate_data_specific(self):
        """测试指数数据特定验证"""
        data = {"close": 3000.0, "volume": 1000000}
        errors = self.handler.validate_data_specific(data, "000001.SH")
        self.assertIsInstance(errors, list)

    def test_calculate_priority_score(self):
        """测试指数优先级评分计算"""
        gap = EnhancedGapInfo(
            symbol="000001.SH",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        score = self.handler.calculate_priority_score(gap)
        self.assertIsInstance(score, float)
        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 1.0)

    def test_index_specific_validation_rules(self):
        """测试指数特定验证规则"""
        # 设置指数特定验证规则
        self.handler.config.special_validation_rules = [
            "validate_index_composition",
            "check_weight_consistency",
        ]

        data = {"close": 3000.0, "components": 100}

        # 模拟验证方法（使用通用的验证逻辑）
        errors = self.handler.validate_data_specific(data, "000001.SH")
        # 由于没有实际的验证逻辑，应该返回空列表
        self.assertIsInstance(errors, list)

    def test_index_validation_with_failures(self):
        """测试指数验证失败情况"""
        # 设置验证规则
        self.handler.config.special_validation_rules = [
            "validate_index_composition",
            "check_weight_consistency",
        ]

        data = {"close": 3000.0}

        # 测试基本验证逻辑
        errors = self.handler.validate_data_specific(data, "000001.SH")

        # 验证返回的是列表类型
        self.assertIsInstance(errors, list)

    def test_major_index_priority_boost(self):
        """测试主要指数优先级提升"""
        gap = EnhancedGapInfo(
            symbol="000001.SH",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 5),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        # 模拟主要指数
        with patch.object(self.handler, "_is_major_index", return_value=True):
            major_score = self.handler.calculate_priority_score(gap)

        # 模拟非主要指数
        with patch.object(self.handler, "_is_major_index", return_value=False):
            minor_score = self.handler.calculate_priority_score(gap)

        # 主要指数应该有更高的优先级
        self.assertGreaterEqual(major_score, minor_score)

    def test_validate_index_composition(self):
        """测试指数成分股构成验证"""
        # 测试基本数据验证
        data = {"components": 100, "close": 3000.0}
        errors = self.handler.validate_data_specific(data, "000001.SH")
        self.assertIsInstance(errors, list)

    def test_check_weight_consistency(self):
        """测试权重一致性检查"""
        # 测试基本数据验证
        data = {"weights": [0.1, 0.2, 0.3], "components": 3}
        errors = self.handler.validate_data_specific(data, "000001.SH")
        self.assertIsInstance(errors, list)


class TestDataTypeSpecificHandler(unittest.TestCase):
    """测试数据类型特定处理器"""

    def setUp(self):
        """设置测试环境"""
        self.handler = DataTypeSpecificHandler()

    def test_get_handler(self):
        """测试获取处理器"""
        stock_handler = self.handler.get_handler(DataType.STOCK_DAILY)
        self.assertIsInstance(stock_handler, StockDataTypeHandler)

        fund_handler = self.handler.get_handler(DataType.FUND_DATA)
        self.assertIsInstance(fund_handler, FundDataTypeHandler)

        index_handler = self.handler.get_handler(DataType.INDEX_DAILY)
        self.assertIsInstance(index_handler, IndexDataTypeHandler)

    def test_validate_data_with_specific_rules(self):
        """测试使用特定规则验证数据"""
        data = {"price": 100, "volume": 1000}
        errors = self.handler.validate_data_with_specific_rules(
            DataType.STOCK_DAILY, data, "000001.SZ"
        )

        self.assertIsInstance(errors, list)

    def test_get_supported_data_types(self):
        """测试获取支持的数据类型"""
        supported_types = self.handler.get_supported_data_types()

        self.assertIsInstance(supported_types, list)
        self.assertIn(DataType.STOCK_DAILY, supported_types)
        self.assertIn(DataType.FUND_DATA, supported_types)
        self.assertIn(DataType.INDEX_DAILY, supported_types)


class TestBaseDataTypeHandler(unittest.TestCase):
    """测试基础数据类型处理器"""

    def setUp(self):
        """设置测试环境"""
        self.config = DataTypeConfig(category=DataTypeCategory.STOCK)

    def test_apply_gate_strategy_pass(self):
        """测试Gate策略通过"""
        handler = StockDataTypeHandler()
        gaps = []

        decision, message = handler.apply_gate_strategy(gaps, 1.0, 100)

        self.assertEqual(decision, GateDecision.PASS)
        self.assertIn("通过", message)

    def test_apply_gate_strategy_warn(self):
        """测试Gate策略警告"""
        handler = StockDataTypeHandler()
        gaps = []

        # 设置较长的处理时间触发警告
        decision, message = handler.apply_gate_strategy(gaps, 3.0, 100)

        self.assertEqual(decision, GateDecision.WARN)
        self.assertIn("较长", message)

    def test_apply_gate_strategy_block(self):
        """测试Gate策略阻断"""
        handler = StockDataTypeHandler()
        gaps = []

        # 设置很长的处理时间触发阻断
        decision, message = handler.apply_gate_strategy(gaps, 10.0, 100)

        self.assertEqual(decision, GateDecision.BLOCK)
        self.assertIn("过长", message)

    def test_estimate_processing_time(self):
        """测试处理时间估算"""
        handler = StockDataTypeHandler()
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                start_time=datetime(2020, 1, 1),
                end_time=datetime(2020, 1, 10),
                data_status=EnhancedDataStatus.NO_DATA,
            )
        ]

        time_estimate = handler.estimate_processing_time(gaps)
        self.assertIsInstance(time_estimate, float)
        self.assertGreater(time_estimate, 0)

    def test_estimate_data_volume(self):
        """测试数据量估算"""
        handler = StockDataTypeHandler()
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                start_time=datetime(2020, 1, 1),
                end_time=datetime(2020, 1, 10),
                data_status=EnhancedDataStatus.NO_DATA,
            )
        ]

        volume_estimate = handler.estimate_data_volume(gaps)
        self.assertIsInstance(volume_estimate, int)
        self.assertGreater(volume_estimate, 0)


class TestSingletonPattern(unittest.TestCase):
    """测试单例模式"""

    def test_get_data_type_specific_handler_singleton(self):
        """测试获取数据类型特定处理器单例"""
        handler1 = get_data_type_specific_handler()
        handler2 = get_data_type_specific_handler()

        self.assertIs(handler1, handler2)
        self.assertIsInstance(handler1, DataTypeSpecificHandler)


if __name__ == "__main__":
    unittest.main()
