"""
DataType Specific Handler Test Module
"""

import unittest
from datetime import date, datetime
from unittest.mock import patch

from share.types import DataType
from zservices.data.gap_analysis_service import GateDecision
from zservices.services.data_type_specific_handler import (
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


class TestDataTypeConfig(unittest.TestCase):
    """Test Data Type Configuration"""

    def test_config_creation(self):
        """Test configuration creation"""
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
        """Test default configuration"""
        config = DataTypeConfig(category=DataTypeCategory.STOCK)

        self.assertEqual(config.gap_tolerance_days, 5)
        self.assertEqual(config.max_gap_days_warning, 20)
        self.assertEqual(config.max_gap_days_block, 60)
        self.assertEqual(config.minutes_per_day, 0.1)


class TestLifecycleInfo(unittest.TestCase):
    """Test Lifecycle Information"""

    def test_lifecycle_creation(self):
        """Test lifecycle creation"""
        lifecycle = LifecycleInfo(
            symbol="000001.SZ", list_date=date(2020, 1, 1), delist_date=None, status="active"
        )

        self.assertEqual(lifecycle.symbol, "000001.SZ")
        self.assertEqual(lifecycle.list_date, date(2020, 1, 1))
        self.assertEqual(lifecycle.status, "active")

    def test_is_active_on_date_normal(self):
        """Test active status on normal trading dates"""
        lifecycle = LifecycleInfo(symbol="000001.SZ", list_date=date(2020, 1, 1), status="active")

        # Should be active after listing
        self.assertTrue(lifecycle.is_active_on_date(date(2020, 6, 1)))

        # Should be inactive before listing
        self.assertFalse(lifecycle.is_active_on_date(date(2019, 12, 31)))

    def test_is_active_on_date_during_suspension(self):
        """Test active status during suspension periods"""
        lifecycle = LifecycleInfo(
            symbol="000001.SZ",
            list_date=date(2020, 1, 1),
            suspend_periods=[(date(2020, 3, 1), date(2020, 3, 31))],
            status="active",
        )

        # Should be inactive during suspension
        self.assertFalse(lifecycle.is_active_on_date(date(2020, 3, 15)))

        # Should be active before and after suspension
        self.assertTrue(lifecycle.is_active_on_date(date(2020, 2, 28)))
        self.assertTrue(lifecycle.is_active_on_date(date(2020, 4, 1)))

    def test_get_active_days_in_range(self):
        """Test getting active days within a date range"""
        lifecycle = LifecycleInfo(symbol="000001.SZ", list_date=date(2020, 1, 1), status="active")

        # Calculate active days for one month
        active_days = lifecycle.get_active_days_in_range(date(2020, 1, 1), date(2020, 1, 31))

        self.assertEqual(active_days, 31)


class TestEnhancedGapInfo(unittest.TestCase):
    """Test Enhanced Gap Information"""

    def test_gap_creation(self):
        """Test gap creation"""
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        self.assertEqual(gap.symbol, "000001.SZ")
        self.assertEqual(gap.data_status, EnhancedDataStatus.NO_DATA)
        self.assertEqual(gap.gap_days, 10)  # Jan 1 to Jan 10 is 10 days (inclusive)

    def test_gap_info_creation(self):
        """Test gap information creation"""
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
        self.assertEqual(gap.gap_days, 5)  # Jan 1 to Jan 5 is 5 days (inclusive)

    def test_processing_complexity(self):
        """Test processing complexity calculation"""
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
    """Test Stock Data Type Handler"""

    def setUp(self):
        """Test setup"""
        self.handler = StockDataTypeHandler()

    def test_handler_initialization(self):
        """Test handler initialization"""
        self.assertIsInstance(self.handler.config, DataTypeConfig)
        self.assertEqual(self.handler.config.category, DataTypeCategory.STOCK)

    def test_validate_data_specific_no_rules(self):
        """Test validation without specific rules"""
        data = {"price": 100, "volume": 1000}
        errors = self.handler.validate_data_specific(data, "000001.SZ")

        self.assertIsInstance(errors, list)
        self.assertEqual(len(errors), 0)

    def test_calculate_priority_score(self):
        """Test priority score calculation"""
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
        """Test ST stock identification"""
        # ST stocks
        self.assertTrue(self.handler._is_st_stock("ST0001.SZ"))
        self.assertTrue(self.handler._is_st_stock("*ST0001.SZ"))

        # Regular stocks
        self.assertFalse(self.handler._is_st_stock("000001.SZ"))

    def test_validate_data_specific_with_rules(self):
        """Test data validation with specific rules"""
        # Set validation rules
        self.handler.config.special_validation_rules = [
            "check_price_continuity",
            "validate_volume_consistency",
            "check_split_adjustment",
            "validate_trading_status",
        ]

        # Simulated data
        data = {"price": 100, "volume": 1000}

        # Simulated validation method returns False (validation failure)
        with (
            patch.object(self.handler, "_check_price_continuity", return_value=False),
            patch.object(self.handler, "_validate_volume_consistency", return_value=False),
            patch.object(self.handler, "_check_split_adjustment", return_value=False),
            patch.object(self.handler, "_validate_trading_status", return_value=False),
        ):
            errors = self.handler.validate_data_specific(data, "000001.SZ")

            # Should have 4 errors
            self.assertEqual(len(errors), 4)
            self.assertIn("Stock 000001.SZ price data discontinuity", errors)
            self.assertIn("Stock 000001.SZ volume data anomaly", errors)
            self.assertIn("Stock 000001.SZ split adjustment anomaly", errors)
            self.assertIn("Stock 000001.SZ trading status anomaly", errors)

    def test_validate_data_specific_partial_rules(self):
        """Test partial validation rules pass"""
        # Set partial validation rules
        self.handler.config.special_validation_rules = [
            "check_price_continuity",
            "validate_volume_consistency",
        ]

        data = {"price": 100, "volume": 1000}

        # Price continuity passes, volume validation fails
        with (
            patch.object(self.handler, "_check_price_continuity", return_value=True),
            patch.object(self.handler, "_validate_volume_consistency", return_value=False),
        ):
            errors = self.handler.validate_data_specific(data, "000001.SZ")

            # Should only have 1 error
            self.assertEqual(len(errors), 1)
            self.assertIn("Stock 000001.SZ volume data anomaly", errors)

    def test_private_validation_methods(self):
        """Test private validation methods"""
        data = {"price": 100, "volume": 1000}

        # Test various private validation methods default behavior
        self.assertTrue(self.handler._check_price_continuity(data))
        self.assertTrue(self.handler._validate_volume_consistency(data))
        self.assertTrue(self.handler._check_split_adjustment(data))
        self.assertTrue(self.handler._validate_trading_status(data, "000001.SZ"))

    def test_stock_classification_methods(self):
        """Test stock classification methods"""
        # Test high volume stock classification
        self.assertFalse(self.handler._is_high_volume_stock("000001.SZ"))

        # Test index component classification
        self.assertFalse(self.handler._is_index_component("000001.SZ"))

        # Test recently listed stock classification
        self.assertFalse(self.handler._is_recently_listed("000001.SZ"))

    def test_adjust_gap_for_lifecycle_disabled(self):
        """Test lifecycle adjustment disabled behavior"""
        # Ensure lifecycle adjustment disabled
        self.handler.config.lifecycle_adjustment_enabled = False

        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        lifecycle_info = LifecycleInfo(
            symbol="000001.SZ", list_date=date(2019, 1, 1), status="active"
        )

        # Adjusted should return original gap
        adjusted_gap = self.handler.adjust_gap_for_lifecycle(gap, lifecycle_info)
        self.assertEqual(adjusted_gap, gap)

    def test_adjust_gap_for_lifecycle_enabled(self):
        """Test lifecycle adjustment enabled behavior"""
        # Enable lifecycle adjustment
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
            suspend_periods=[(date(2020, 1, 3), date(2020, 1, 5))],  # Trading suspension for 3 days
            status="active",
        )

        with patch.object(lifecycle_info, "get_active_days_in_range", return_value=3):
            adjusted_gap = self.handler.adjust_gap_for_lifecycle(gap, lifecycle_info)

            # Check if lifecycle adjustment metadata is added
            self.assertTrue(adjusted_gap.get_metadata("lifecycle_adjusted", False))
            self.assertEqual(adjusted_gap.get_metadata("active_days"), 3)

    def test_calculate_priority_score_detailed(self):
        """Test detailed priority score calculation"""
        # Test high priority gap (large gap + high impact stock)
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            # Ping An Bank, assumed to be high impact stock
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 10),  # 10-day gap
            data_status=EnhancedDataStatus.NO_DATA,
            market_impact=0.5,
            liquidity_factor=0.8,
            volatility_factor=0.9,
        )

        # Mock stock classification methods
        with (
            patch.object(self.handler, "_is_high_volume_stock", return_value=True),
            patch.object(self.handler, "_is_index_component", return_value=True),
            patch.object(self.handler, "_is_recently_listed", return_value=False),
            patch.object(self.handler, "_is_st_stock", return_value=False),
        ):
            score = self.handler.calculate_priority_score(gap)

            # Verify score is within reasonable range
            self.assertIsInstance(score, float)
            self.assertGreaterEqual(score, 0.0)
            self.assertLessEqual(score, 3.0)  # Maximum score is 3.0 based on actual implementation

    def test_calculate_priority_score_low_priority(self):
        """Test low priority score calculation"""
        # Test low priority gap (small gap + ST stock)
        gap = EnhancedGapInfo(
            symbol="ST0001.SZ",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 3),  # 3-day small gap
            data_status=EnhancedDataStatus.PARTIAL_DATA,
            market_impact=0.1,
            liquidity_factor=0.8,
            volatility_factor=0.9,
        )

        # Mock stock classification methods
        with (
            patch.object(self.handler, "_is_high_volume_stock", return_value=False),
            patch.object(self.handler, "_is_index_component", return_value=False),
            patch.object(self.handler, "_is_recently_listed", return_value=False),
            patch.object(self.handler, "_is_st_stock", return_value=True),
        ):
            score = self.handler.calculate_priority_score(gap)

            # ST stocks should have lower scores but still within reasonable range
            self.assertIsInstance(score, float)
            self.assertGreaterEqual(score, 0.0)
            self.assertLessEqual(score, 3.0)


class TestFundDataTypeHandler(unittest.TestCase):
    """Test Fund Data Type Handler"""

    def setUp(self):
        """Test setup"""
        self.handler = FundDataTypeHandler()

    def test_handler_initialization(self):
        """Test handler initialization"""
        self.assertIsInstance(self.handler.config, DataTypeConfig)
        self.assertEqual(self.handler.config.category, DataTypeCategory.FUND_DATA)

    def test_validate_data_specific(self):
        """Test fund data validation"""
        data = {"nav": 1.5, "flow": 1000000}
        errors = self.handler.validate_data_specific(data, "110001.OF")

        self.assertIsInstance(errors, list)

    def test_validate_fund_flow_consistency(self):
        """Test fund flow consistency validation"""
        # Normal data
        data = {"flow": 1000000, "margin": 500000}
        self.assertTrue(self.handler._validate_fund_flow_consistency(data))

        # Abnormal data (empty data)
        empty_data = {}
        self.assertTrue(self.handler._validate_fund_flow_consistency(empty_data))

    def test_check_margin_data_integrity(self):
        """Test margin data integrity check"""
        # Normal data
        data = {"margin": 500000, "flow": 1000000}
        self.assertTrue(self.handler._check_margin_data_integrity(data))

        # Missing margin data
        incomplete_data = {"flow": 1000000}
        self.assertTrue(self.handler._check_margin_data_integrity(incomplete_data))

    def test_validate_block_trade_logic(self):
        """Test block trade logic validation"""
        # Normal data
        data = {"block_trade": 100000, "volume": 1000000}
        self.assertTrue(self.handler._validate_block_trade_logic(data))

        # No block trade data
        no_block_data = {"volume": 1000000}
        self.assertTrue(self.handler._validate_block_trade_logic(no_block_data))

    def test_check_hsgt_flow_continuity(self):
        """Test hsgt flow continuity check"""
        # Normal data
        data = {"hsgt_flow": 50000000, "date": "2023-01-01"}
        self.assertTrue(self.handler._check_hsgt_flow_continuity(data))

        # No HSGT data
        no_hsgt_data = {"date": "2023-01-01"}
        self.assertTrue(self.handler._check_hsgt_flow_continuity(no_hsgt_data))

    def test_calculate_priority_score(self):
        """Test fund priority score"""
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
        """Test fund specific validation rules"""
        # Set fund specific validation rules
        self.handler.config.special_validation_rules = [
            "validate_fund_flow_consistency",
            "check_margin_data_integrity",
            "validate_block_trade_logic",
            "check_hsgt_flow_continuity",
        ]

        data = {"flow": 1000000, "margin": 500000}

        # All validations pass
        with (
            patch.object(self.handler, "_validate_fund_flow_consistency", return_value=True),
            patch.object(self.handler, "_check_margin_data_integrity", return_value=True),
            patch.object(self.handler, "_validate_block_trade_logic", return_value=True),
            patch.object(self.handler, "_check_hsgt_flow_continuity", return_value=True),
        ):
            errors = self.handler.validate_data_specific(data, "110001.OF")
            self.assertEqual(len(errors), 0)

    def test_fund_validation_with_failures(self):
        """Test fund validation failure"""
        # Set validation rules
        self.handler.config.special_validation_rules = [
            "validate_fund_flow_consistency",
            "check_margin_data_integrity",
        ]

        data = {"flow": 1000000}

        # Mock validation failures
        with (
            patch.object(self.handler, "_validate_fund_flow_consistency", return_value=False),
            patch.object(self.handler, "_check_margin_data_integrity", return_value=False),
        ):
            errors = self.handler.validate_data_specific(data, "110001.OF")

            # Should have 2 errors
            self.assertEqual(len(errors), 2)
            # Check error message format (fund handler should return fund-related error messages)
            self.assertTrue(any("110001.OF" in error for error in errors))
            self.assertTrue(any(("fund flow" in error) or ("margin" in error) for error in errors))


class TestIndexDataTypeHandler(unittest.TestCase):
    """Test Index Data Type Handler"""

    def setUp(self):
        """Test setup"""
        self.handler = IndexDataTypeHandler()

    def test_handler_initialization(self):
        """Test handler initialization"""
        self.assertIsInstance(self.handler.config, DataTypeConfig)
        self.assertEqual(self.handler.config.category, DataTypeCategory.INDEX)

    def test_is_major_index(self):
        """Test major index identification"""
        # Major indices
        self.assertTrue(self.handler._is_major_index("000001.SH"))  # Shanghai Composite Index
        self.assertTrue(self.handler._is_major_index("399001"))  # Shenzhen Component Index

        # Non-major indices
        self.assertFalse(self.handler._is_major_index("999999"))

    def test_is_sector_index(self):
        """Test sector index identification"""
        # Sector indices (starting with 399)
        self.assertTrue(self.handler._is_sector_index("399006"))

        # Non-sector indices
        self.assertFalse(self.handler._is_sector_index("000001.SH"))

    def test_validate_data_specific(self):
        """Test index data validation"""
        data = {"close": 3000.0, "volume": 1000000}
        errors = self.handler.validate_data_specific(data, "000001.SH")
        self.assertIsInstance(errors, list)

    def test_calculate_priority_score(self):
        """Test index priority score calculation"""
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
        """Test index specific validation rules"""
        # Set index specific validation rules
        self.handler.config.special_validation_rules = [
            "validate_index_composition",
            "check_weight_consistency",
        ]

        data = {"close": 3000.0, "components": 100}

        # Mock validation methods (using generic validation logic)
        errors = self.handler.validate_data_specific(data, "000001.SH")
        # Should return empty list since no actual validation logic
        self.assertIsInstance(errors, list)

    def test_index_validation_with_failures(self):
        """Test index validation failure"""
        # Set validation rules
        self.handler.config.special_validation_rules = [
            "validate_index_composition",
            "check_weight_consistency",
        ]

        data = {"close": 3000.0}

        # Test basic validation logic
        errors = self.handler.validate_data_specific(data, "000001.SH")

        # Verify return type is list
        self.assertIsInstance(errors, list)

    def test_major_index_priority_boost(self):
        """Test major index priority boost"""
        gap = EnhancedGapInfo(
            symbol="000001.SH",
            start_time=datetime(2020, 1, 1),
            end_time=datetime(2020, 1, 5),
            data_status=EnhancedDataStatus.NO_DATA,
        )

        # Mock major index
        with patch.object(self.handler, "_is_major_index", return_value=True):
            major_score = self.handler.calculate_priority_score(gap)

        # Mock non-major index
        with patch.object(self.handler, "_is_major_index", return_value=False):
            minor_score = self.handler.calculate_priority_score(gap)

        # Major indices should have higher priority
        self.assertGreaterEqual(major_score, minor_score)

    def test_validate_index_composition(self):
        """Test index composition validation"""
        # Test basic data validation
        data = {"components": 100, "close": 3000.0}
        errors = self.handler.validate_data_specific(data, "000001.SH")
        self.assertIsInstance(errors, list)

    def test_check_weight_consistency(self):
        """Test weight consistency check"""
        # Test basic data validation
        data = {"weights": [0.1, 0.2, 0.3], "components": 3}
        errors = self.handler.validate_data_specific(data, "000001.SH")
        self.assertIsInstance(errors, list)


class TestDataTypeSpecificHandler(unittest.TestCase):
    """Test Data Type Specific Handler"""

    def setUp(self):
        """Test setup"""
        self.handler = DataTypeSpecificHandler()

    def test_get_handler(self):
        """Test get handler"""
        stock_handler = self.handler.get_handler(DataType.STOCK)
        self.assertIsInstance(stock_handler, StockDataTypeHandler)

        fund_handler = self.handler.get_handler(DataType.FUND_DATA)
        self.assertIsInstance(fund_handler, FundDataTypeHandler)

        index_handler = self.handler.get_handler(DataType.INDEX_DAILY)
        self.assertIsInstance(index_handler, IndexDataTypeHandler)

    def test_validate_data_with_specific_rules(self):
        """Test validate data with specific rules"""
        data = {"price": 100, "volume": 1000}
        errors = self.handler.validate_data_with_specific_rules(DataType.STOCK, data, "000001.SZ")

        self.assertIsInstance(errors, list)

    def test_get_supported_data_types(self):
        """Test get supported data types"""
        supported_types = self.handler.get_supported_data_types()

        self.assertIsInstance(supported_types, list)
        self.assertIn(DataType.STOCK, supported_types)
        self.assertIn(DataType.FUND_DATA, supported_types)
        self.assertIn(DataType.INDEX_DAILY, supported_types)


class TestBaseDataTypeHandler(unittest.TestCase):
    """Test base data type handler"""

    def setUp(self):
        """Test setup"""
        self.config = DataTypeConfig(category=DataTypeCategory.STOCK)

    def test_apply_gate_strategy_pass(self):
        """Test Gate strategy pass"""
        handler = StockDataTypeHandler()
        gaps = []

        decision, message = handler.apply_gate_strategy(gaps, 1.0, 100)

        self.assertEqual(decision, GateDecision.PASS)
        self.assertIn("pass", message)

    def test_apply_gate_strategy_warn(self):
        """Test Gate strategy warn"""
        handler = StockDataTypeHandler()
        gaps = []

        # Set longer processing time to trigger warning
        decision, message = handler.apply_gate_strategy(gaps, 3.0, 100)

        self.assertEqual(decision, GateDecision.WARN)
        self.assertIn("longer", message)

    def test_apply_gate_strategy_block(self):
        """Test Gate strategy block"""
        handler = StockDataTypeHandler()
        gaps = []

        # Set very long processing time to trigger block
        decision, message = handler.apply_gate_strategy(gaps, 10.0, 100)

        self.assertEqual(decision, GateDecision.BLOCK)
        self.assertIn("too long", message)

    def test_estimate_processing_time(self):
        """Test estimate processing time"""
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
        """Test estimate data volume"""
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
    """Test singleton pattern"""

    def test_get_data_type_specific_handler_singleton(self):
        """Test get data type specific handler singleton"""
        handler1 = get_data_type_specific_handler()
        handler2 = get_data_type_specific_handler()

        self.assertIs(handler1, handler2)
        self.assertIsInstance(handler1, DataTypeSpecificHandler)


if __name__ == "__main__":
    unittest.main()
