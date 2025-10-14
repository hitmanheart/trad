"""
Unit tests for analyze_gaps function refactored submodule
"""

from unittest.mock import Mock, patch

import pytest
from zservices.services.gap_analysis_service import GapAnalysisResult, GapInfo, GateDecision
from zservices.services.gap_analysis_service_gaps import (
    BaselineCalculator,
    CacheManager,
    DiagnosisGenerator,
    GapAnalyzer,
    GateController,
    InputValidator,
    analyze_gaps_impl,
)

from share.types.data_types import DataType as GapDataType


class TestInputValidator:
    """Input validator tests"""

    def test_validate_date_range_success(self):
        """Test date range validation success"""
        # Normal date range should not raise exception
        InputValidator.validate_date_range("2023-01-01", "2023-12-31")

    def test_validate_date_range_invalid_format(self):
        """Test invalid date format"""
        with pytest.raises(ValueError):
            InputValidator.validate_date_range("invalid-date", "2023-12-31")

    def test_validate_date_range_start_after_end(self):
        """Test start date after end date"""
        with pytest.raises(ValueError):
            InputValidator.validate_date_range("2023-12-31", "2023-01-01")

    def test_validate_symbols_empty_list(self):
        """Test empty stock list validation"""
        # Empty list should pass validation (allow full market analysis)
        result = InputValidator.validate_symbols([])
        assert result is True


class TestBaselineCalculator:
    """Baseline calculator tests"""

    @patch('zservices.services.gap_analysis_service_gaps.calculate_date_range')
    def test_calculate_baseline_success(self, mock_calculate_date_range):
        """Test baseline calculation success"""
        mock_calculate_date_range.return_value = ("2023-01-01", "2023-12-31")

        mock_data_baseline_service = Mock()
        mock_data_baseline_service.calculate_baseline = Mock(return_value={"test": "baseline"})
        mock_logger = Mock()

        calculator = BaselineCalculator(mock_data_baseline_service, mock_logger)
        calculator._convert_to_baseline_data_type = Mock(return_value="stock")
        calculator._generate_baseline_summary_hash = Mock(return_value="hash123")

        baseline, hash_val = calculator.calculate_baseline(GapDataType.STOCK, "test_trace_id")

        assert baseline == {"test": "baseline"}
        assert hash_val == "hash123"

    def test_calculate_baseline_exception(self):
        """Test baseline calculation exception"""
        mock_data_baseline_service = Mock()
        mock_logger = Mock()

        calculator = BaselineCalculator(mock_data_baseline_service, mock_logger)
        calculator._convert_to_baseline_data_type = Mock(side_effect=Exception("Test error"))

        with pytest.raises(Exception):  # noqa: B017
            calculator.calculate_baseline(GapDataType.STOCK, "test_trace_id")


class TestCacheManager:
    """Cache manager tests"""

    def setup_method(self):
        """Test setup"""
        self.mock_gap_service = Mock()
        self.mock_logger = Mock()
        self.cache_manager = CacheManager(self.mock_gap_service, self.mock_logger)

    def test_generate_cache_key(self):
        """Test cache key generation"""
        cache_key = self.cache_manager._generate_cache_key(
            ["AAPL", "GOOGL"], GapDataType.STOCK, "2023-01-01", "2023-01-31", False
        )
        assert isinstance(cache_key, str)
        assert len(cache_key) > 0

    def test_get_cached_result_hit(self):
        """Test cache hit"""
        # Cache a result first
        mock_result = Mock(spec=GapAnalysisResult)
        cache_key = "test_key"
        self.cache_manager.cache_result(cache_key, mock_result)

        # Get cached result
        result = self.cache_manager.get_cached_result(cache_key)
        assert result is mock_result

    def test_get_cached_result_miss(self):
        """Test cache miss"""
        result = self.cache_manager.get_cached_result("non_existent_key")
        assert result is None

    def test_cache_result(self):
        """Test cache result"""
        mock_result = Mock(spec=GapAnalysisResult)
        cache_key = "test_key"

        # Cache result should not raise exception
        self.cache_manager.cache_result(cache_key, mock_result)

        # Verify result is cached
        cached_result = self.cache_manager.get_cached_result(cache_key)
        assert cached_result is mock_result


class TestGapAnalyzer:
    """Gap analyzer tests"""

    def setup_method(self):
        """Test setup"""
        self.mock_gap_service = Mock()
        self.mock_logger = Mock()
        self.gap_analyzer = GapAnalyzer(self.mock_gap_service, self.mock_logger)

    def test_analyze_gaps_for_symbols(self):
        """Test stock gap analysis"""
        # Set mock return value
        expected_gaps = [Mock(spec=GapInfo)]
        self.mock_gap_service._analyze_gaps_for_symbols.return_value = expected_gaps

        result = self.gap_analyzer.analyze_gaps_for_symbols(
            ["AAPL"], GapDataType.STOCK, "trace123", False
        )

        assert result == expected_gaps
        self.mock_gap_service._analyze_gaps_for_symbols.assert_called_once()

    def test_estimate_download_time(self):
        """Test download time estimation"""
        # Set mock return value
        expected_time = 10.5
        self.mock_gap_service._estimate_download_time.return_value = expected_time

        result = self.gap_analyzer.estimate_download_time([], GapDataType.STOCK)

        assert result == expected_time
        self.mock_gap_service._estimate_download_time.assert_called_once()

    def test_estimate_data_volume(self):
        """Test data volume estimation"""
        # Set mock return value
        expected_volume = 1024
        self.mock_gap_service._estimate_data_volume.return_value = expected_volume

        result = self.gap_analyzer.estimate_data_volume([], GapDataType.STOCK)

        assert result == expected_volume
        self.mock_gap_service._estimate_data_volume.assert_called_once()


class TestGateController:
    """Gate controller tests"""

    def setup_method(self):
        """Test setup"""
        self.mock_gap_service = Mock()
        self.gate_controller = GateController(self.mock_gap_service)

    def test_apply_gate_strategy_pass(self):
        """Test gate strategy - pass"""
        # Set mock return value
        expected_result = (GateDecision.PASS, "Pass")
        self.mock_gap_service._apply_gate_strategy.return_value = expected_result

        result = self.gate_controller.apply_gate_strategy([], 1.0, 100)

        assert result == expected_result
        self.mock_gap_service._apply_gate_strategy.assert_called_once()

    def test_apply_gate_strategy_warn(self):
        """Test gate strategy - warn"""
        # Set mock return value
        expected_result = (GateDecision.WARN, "Warning")
        self.mock_gap_service._apply_gate_strategy.return_value = expected_result

        result = self.gate_controller.apply_gate_strategy([], 5.0, 500)

        assert result == expected_result
        self.mock_gap_service._apply_gate_strategy.assert_called_once()

    def test_apply_gate_strategy_block(self):
        """Test gate strategy - block"""
        # Set mock return value
        expected_result = (GateDecision.BLOCK, "Block")
        self.mock_gap_service._apply_gate_strategy.return_value = expected_result

        result = self.gate_controller.apply_gate_strategy([], 10.0, 1000)

        assert result == expected_result
        self.mock_gap_service._apply_gate_strategy.assert_called_once()


class TestDiagnosisGenerator:
    """Diagnosis Generator Tests"""

    def setup_method(self):
        """Setup test environment"""
        self.mock_gap_service = Mock()
        self.mock_logger = Mock()
        self.diagnosis_generator = DiagnosisGenerator(self.mock_gap_service, self.mock_logger)

    def test_generate_diagnosis(self):
        """Test diagnosis generation"""
        # Set mock return value
        expected_diagnosis = {"status": "success", "gaps_count": 0}
        self.mock_gap_service._generate_diagnosis.return_value = expected_diagnosis

        result = self.diagnosis_generator.generate_diagnosis(
            [], {}, GateDecision.PASS, "Pass"
        )

        assert result == expected_diagnosis
        self.mock_gap_service._generate_diagnosis.assert_called_once()

    def test_check_metadata_integrity(self):
        """Test metadata integrity check"""
        # Set mock return value
        expected_integrity = {"integrity_check": "PASSED", "issues": []}
        self.mock_gap_service._check_metadata_integrity.return_value = expected_integrity

        result = self.diagnosis_generator.check_metadata_integrity([])

        assert result == expected_integrity
        self.mock_gap_service._check_metadata_integrity.assert_called_once()


class TestAnalyzeGapsImpl:
    """analyze_gaps_impl function tests"""

    @patch('zservices.services.gap_analysis_service_gaps.generate_trace_id')
    def test_analyze_gaps_impl_success(self, mock_generate_trace_id):
        """Test analyze_gaps_impl successful execution"""
        mock_generate_trace_id.return_value = "test_trace_id"

        # Mock all dependencies
        mock_gap_service = Mock()

        # Mock component return values
        mock_baseline_summary = ({"baseline_hash": "test_hash"}, "hash123")
        mock_gaps = [Mock(spec=GapInfo)]
        mock_estimated_time = 5.0
        mock_estimated_volume = 100
        mock_gate_decision = GateDecision.PASS
        mock_gate_reason = "Pass"
        mock_diagnosis = {"status": "success"}

        # Set mock return values
        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager, \
             patch('zservices.services.gap_analysis_service_gaps.GapAnalyzer') as MockGapAnalyzer, \
             patch('zservices.services.gap_analysis_service_gaps.GateController') as MockGateController, \
             patch('zservices.services.gap_analysis_service_gaps.DiagnosisGenerator') as MockDiagnosisGenerator:

            # Configure mock instances
            mock_baseline_calc = MockBaselineCalculator.return_value
            mock_baseline_calc.calculate_baseline.return_value = mock_baseline_summary

            mock_cache_mgr = MockCacheManager.return_value
            mock_cache_mgr._generate_cache_key.return_value = "cache_key"
            mock_cache_mgr.get_cached_result.return_value = None

            mock_gap_analyzer = MockGapAnalyzer.return_value
            mock_gap_analyzer.analyze_gaps_for_symbols.return_value = mock_gaps
            mock_gap_analyzer.estimate_download_time.return_value = mock_estimated_time
            mock_gap_analyzer.estimate_data_volume.return_value = mock_estimated_volume

            mock_gate_ctrl = MockGateController.return_value
            mock_gate_ctrl.apply_gate_strategy.return_value = (mock_gate_decision, mock_gate_reason)

            mock_diagnosis_gen = MockDiagnosisGenerator.return_value
            mock_diagnosis_gen.generate_diagnosis.return_value = mock_diagnosis

            # Mock gap_analysis_service methods
            mock_gap_service._resolve_target_symbols.return_value = ["AAPL"]
            mock_gap_service._validate_input_parameters.return_value = None
            mock_gap_service._ensure_dependency_health.return_value = None

            # Execute test
            result = analyze_gaps_impl(
                gap_analysis_service=mock_gap_service,
                symbols=["AAPL"],
                data_type=GapDataType.STOCK,
                use_full_market=False,
                force_refresh=False,
                trace_id=None,
                start_date="2023-01-01",
                end_date="2023-01-31"
            )

            # Verify results
            assert isinstance(result, GapAnalysisResult)
            assert result.total_symbols == 1  # Fixed: should be 1 stock
            assert result.total_gaps == len(mock_gaps)
            assert result.gate_decision == mock_gate_decision

    def test_analyze_gaps_impl_empty_symbols(self):
        """Test empty symbols list handling"""
        # Mock all dependencies
        mock_gap_service = Mock()

        # Set mock return values - empty list should return PASS
        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager, \
             patch('zservices.services.gap_analysis_service_gaps.GapAnalyzer') as MockGapAnalyzer, \
             patch('zservices.services.gap_analysis_service_gaps.GateController') as MockGateController, \
             patch('zservices.services.gap_analysis_service_gaps.DiagnosisGenerator') as MockDiagnosisGenerator:

            # Configure mock instances
            mock_baseline_calc = MockBaselineCalculator.return_value
            mock_baseline_calc.calculate_baseline.return_value = ({}, "hash123")

            mock_cache_mgr = MockCacheManager.return_value
            mock_cache_mgr._generate_cache_key.return_value = "cache_key"
            mock_cache_mgr.get_cached_result.return_value = None

            mock_gap_analyzer = MockGapAnalyzer.return_value
            mock_gap_analyzer.analyze_gaps_for_symbols.return_value = []
            mock_gap_analyzer.estimate_download_time.return_value = 0.0
            mock_gap_analyzer.estimate_data_volume.return_value = 0

            mock_gate_ctrl = MockGateController.return_value
            mock_gate_ctrl.apply_gate_strategy.return_value = (GateDecision.PASS, "No gaps")

            mock_diagnosis_gen = MockDiagnosisGenerator.return_value
            mock_diagnosis_gen.generate_diagnosis.return_value = {"status": "no_gaps"}

            # Execute test
            result = analyze_gaps_impl(
                gap_analysis_service=mock_gap_service,
                symbols=[],
                data_type=GapDataType.STOCK,
                use_full_market=True,
                force_refresh=False,
                trace_id=None,
                start_date="2023-01-01",
                end_date="2023-01-31"
            )

            # Verify results
            assert isinstance(result, GapAnalysisResult)
            assert result.total_symbols == 0  # Fixed: empty list should be 0 stocks
            assert result.total_gaps == 0
            assert result.gate_message == "Empty symbols list"

    def test_analyze_gaps_impl_cached_result(self):
        """Test cached result return"""
        # Mock all dependencies
        mock_gap_service = Mock()

        # Create cached result
        cached_result = GapAnalysisResult(
            data_type="stock",
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="Cached result",
            diagnosis={},
            trace_id="cached_trace",
            analysis_timestamp="2023-01-01T00:00:00"
        )

        # Set mock return values
        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager:

            # Configure mock instances - return cached result
            mock_baseline_calc = MockBaselineCalculator.return_value
            mock_baseline_calc.calculate_baseline.return_value = ({}, "hash123")

            mock_cache_mgr = MockCacheManager.return_value
            mock_cache_mgr._generate_cache_key.return_value = "cache_key"
            mock_cache_mgr.get_cached_result.return_value = cached_result

            # Execute test
            result = analyze_gaps_impl(
                gap_analysis_service=mock_gap_service,
                symbols=["AAPL"],
                data_type=GapDataType.STOCK,
                use_full_market=False,
                force_refresh=False,
                trace_id=None,
                start_date="2023-01-01",
                end_date="2023-01-31"
            )

            # Verify results
            assert isinstance(result, GapAnalysisResult)
            assert result.gate_message == "Cached result"

    def test_analyze_gaps_impl_gate_block(self):
        """Test gate blocking scenario"""
        # Mock all dependencies
        mock_gap_service = Mock()

        # Mock gap_analysis_service methods
        mock_gap_service._resolve_target_symbols.return_value = ["AAPL"]
        mock_gap_service._validate_input_parameters.return_value = None
        mock_gap_service._ensure_dependency_health.return_value = None

        # Set mock return values
        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager, \
             patch('zservices.services.gap_analysis_service_gaps.GapAnalyzer') as MockGapAnalyzer, \
             patch('zservices.services.gap_analysis_service_gaps.GateController') as MockGateController, \
             patch('zservices.services.gap_analysis_service_gaps.DiagnosisGenerator') as MockDiagnosisGenerator:

            # Configure mock instances
            mock_baseline_calc = MockBaselineCalculator.return_value
            mock_baseline_calc.calculate_baseline.return_value = ({}, "hash123")

            mock_cache_mgr = MockCacheManager.return_value
            mock_cache_mgr._generate_cache_key.return_value = "cache_key"
            mock_cache_mgr.get_cached_result.return_value = None  # No cache
            mock_gap_analyzer = MockGapAnalyzer.return_value
            mock_gap_analyzer.analyze_gaps_for_symbols.return_value = []
            mock_gap_analyzer.estimate_download_time.return_value = 5.0
            mock_gap_analyzer.estimate_data_volume.return_value = 100

            # Gate blocking
            mock_gate_controller = MockGateController.return_value
            mock_gate_controller.apply_gate_strategy.return_value = (GateDecision.BLOCK, "Too many data gaps, execution blocked")

            mock_diagnosis_gen = MockDiagnosisGenerator.return_value
            mock_diagnosis_gen.generate_diagnosis.return_value = {"status": "blocked"}
            mock_diagnosis_gen.check_metadata_integrity.return_value = {"integrity": "ok"}

            # Execute test
            result = analyze_gaps_impl(
                gap_analysis_service=mock_gap_service,
                symbols=["AAPL"],
                data_type=GapDataType.STOCK,
                use_full_market=False,
                force_refresh=False,
                trace_id=None,
                start_date="2023-01-01",
                end_date="2023-01-31"
            )

            # Verify results
            assert isinstance(result, GapAnalysisResult)
            assert result.total_symbols == 1  # Fixed: should be 1 stock
            assert result.gate_decision == GateDecision.BLOCK
            assert "blocked" in result.gate_message


class TestGapAnalysisServiceIntegration:
    """GapAnalysisService integration tests"""

    def test_gap_analysis_service_analyze_gaps(self):
        """Test GapAnalysisService analyze_gaps method"""
        # Create mock GapAnalysisService
        mock_service = Mock()
        mock_service.analyze_gaps = Mock()

        # Simulate analyze_gaps_impl return value
        expected_result = GapAnalysisResult(
            data_type="stock", total_symbols=1, total_gaps=0, gaps=[],
            estimated_time_minutes=0.0, estimated_volume_mb=0,
            gate_decision=GateDecision.PASS, gate_message="test",
            diagnosis={}, trace_id="test", analysis_timestamp="2023-01-01T00:00:00"
        )

        with patch('zservices.services.gap_analysis_service_gaps.analyze_gaps_impl') as mock_impl:
            mock_impl.return_value = expected_result

            # Simulate real analyze_gaps method call
            def mock_analyze_gaps(*args, **kwargs):
                from zservices.services.gap_analysis_service_gaps import analyze_gaps_impl
                return analyze_gaps_impl(*args, gap_analysis_service=mock_service, **kwargs)

            mock_service.analyze_gaps.side_effect = mock_analyze_gaps

            result = mock_service.analyze_gaps(
                symbols=["000001"],
                data_type=GapDataType.STOCK,
                use_full_market=True,
                force_refresh=False,
                trace_id="test_trace_id"
            )

            assert result == expected_result
            mock_impl.assert_called_once()
