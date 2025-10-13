"""
analyze_gaps函数重构子模块的单元测试
"""

from unittest.mock import Mock, patch

import pytest

from share.types.data_types import DataType as GapDataType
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


class TestInputValidator:
    """输入验证器测�?""

    def test_validate_date_range_success(self):
        """测试日期范围验证成功"""
        # 正常日期范围不应抛出异常
        InputValidator.validate_date_range("2023-01-01", "2023-12-31")

    def test_validate_date_range_invalid_format(self):
        """测试无效日期格式"""
        with pytest.raises(ValueError):
            InputValidator.validate_date_range("invalid-date", "2023-12-31")

    def test_validate_date_range_start_after_end(self):
        """测试开始日期晚于结束日�?""
        with pytest.raises(ValueError):
            InputValidator.validate_date_range("2023-12-31", "2023-01-01")

    def test_validate_symbols_empty_list(self):
        """测试空股票列表验�?""
        # 空列表应该通过验证（允许全市场分析�?        result = InputValidator.validate_symbols([])
        assert result is True


class TestBaselineCalculator:
    """基线计算器测�?""

    @patch('zservices.services.gap_analysis_service_gaps.calculate_date_range')
    def test_calculate_baseline_success(self, mock_calculate_date_range):
        """测试基线计算成功"""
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
        """测试基线计算异常"""
        mock_data_baseline_service = Mock()
        mock_logger = Mock()
        
        calculator = BaselineCalculator(mock_data_baseline_service, mock_logger)
        calculator._convert_to_baseline_data_type = Mock(side_effect=Exception("Test error"))

        with pytest.raises(Exception):  # noqa: B017
            calculator.calculate_baseline(GapDataType.STOCK, "test_trace_id")


class TestCacheManager:
    """测试缓存管理�?""
    
    def setup_method(self):
        """设置测试环境"""
        self.mock_gap_service = Mock()
        self.mock_logger = Mock()
        self.cache_manager = CacheManager(self.mock_gap_service, self.mock_logger)
    
    def test_generate_cache_key(self):
        """测试生成缓存�?""
        cache_key = self.cache_manager._generate_cache_key(
            ["AAPL", "GOOGL"], GapDataType.STOCK, "2023-01-01", "2023-01-31", False
        )
        assert isinstance(cache_key, str)
        assert len(cache_key) > 0
    
    def test_get_cached_result_hit(self):
        """测试缓存命中"""
        # 先缓存一个结�?        mock_result = Mock(spec=GapAnalysisResult)
        cache_key = "test_key"
        self.cache_manager.cache_result(cache_key, mock_result)
        
        # 获取缓存结果
        result = self.cache_manager.get_cached_result(cache_key)
        assert result is mock_result
    
    def test_get_cached_result_miss(self):
        """测试缓存未命�?""
        result = self.cache_manager.get_cached_result("non_existent_key")
        assert result is None
    
    def test_cache_result(self):
        """测试缓存结果"""
        mock_result = Mock(spec=GapAnalysisResult)
        cache_key = "test_key"
        
        # 缓存结果不应抛出异常
        self.cache_manager.cache_result(cache_key, mock_result)
        
        # 验证结果已缓�?        cached_result = self.cache_manager.get_cached_result(cache_key)
        assert cached_result is mock_result


class TestGapAnalyzer:
    """测试缺口分析�?""
    
    def setup_method(self):
        """设置测试环境"""
        self.mock_gap_service = Mock()
        self.mock_logger = Mock()
        self.gap_analyzer = GapAnalyzer(self.mock_gap_service, self.mock_logger)
    
    def test_analyze_gaps_for_symbols(self):
        """测试股票缺口分析"""
        # 设置Mock返回�?        expected_gaps = [Mock(spec=GapInfo)]
        self.mock_gap_service._analyze_gaps_for_symbols.return_value = expected_gaps
        
        result = self.gap_analyzer.analyze_gaps_for_symbols(
            ["AAPL"], GapDataType.STOCK, "trace123", False
        )
        
        assert result == expected_gaps
        self.mock_gap_service._analyze_gaps_for_symbols.assert_called_once()
    
    def test_estimate_download_time(self):
        """测试下载时间估算"""
        # 设置Mock返回�?        expected_time = 10.5
        self.mock_gap_service._estimate_download_time.return_value = expected_time
        
        result = self.gap_analyzer.estimate_download_time([], GapDataType.STOCK)
        
        assert result == expected_time
        self.mock_gap_service._estimate_download_time.assert_called_once()
    
    def test_estimate_data_volume(self):
        """测试数据量估�?""
        # 设置Mock返回�?        expected_volume = 1024
        self.mock_gap_service._estimate_data_volume.return_value = expected_volume
        
        result = self.gap_analyzer.estimate_data_volume([], GapDataType.STOCK)
        
        assert result == expected_volume
        self.mock_gap_service._estimate_data_volume.assert_called_once()


class TestGateController:
    """门禁控制器测�?""
    
    def setup_method(self):
        """设置测试环境"""
        self.mock_gap_service = Mock()
        self.gate_controller = GateController(self.mock_gap_service)
    
    def test_apply_gate_strategy_pass(self):
        """测试门禁策略-通过"""
        # 设置Mock返回�?        expected_result = (GateDecision.PASS, "通过")
        self.mock_gap_service._apply_gate_strategy.return_value = expected_result
        
        result = self.gate_controller.apply_gate_strategy([], 1.0, 100)
        
        assert result == expected_result
        self.mock_gap_service._apply_gate_strategy.assert_called_once()
    
    def test_apply_gate_strategy_warn(self):
        """测试门禁策略-警告"""
        # 设置Mock返回�?        expected_result = (GateDecision.WARN, "警告")
        self.mock_gap_service._apply_gate_strategy.return_value = expected_result
        
        result = self.gate_controller.apply_gate_strategy([], 5.0, 500)
        
        assert result == expected_result
        self.mock_gap_service._apply_gate_strategy.assert_called_once()
    
    def test_apply_gate_strategy_block(self):
        """测试门禁策略-阻止"""
        # 设置Mock返回�?        expected_result = (GateDecision.BLOCK, "阻止")
        self.mock_gap_service._apply_gate_strategy.return_value = expected_result
        
        result = self.gate_controller.apply_gate_strategy([], 10.0, 1000)
        
        assert result == expected_result
        self.mock_gap_service._apply_gate_strategy.assert_called_once()


class TestDiagnosisGenerator:
    """诊断生成器测�?""
    
    def setup_method(self):
        """设置测试环境"""
        self.mock_gap_service = Mock()
        self.mock_logger = Mock()
        self.diagnosis_generator = DiagnosisGenerator(self.mock_gap_service, self.mock_logger)
    
    def test_generate_diagnosis(self):
        """测试诊断信息生成"""
        # 设置Mock返回�?        expected_diagnosis = {"status": "success", "gaps_count": 0}
        self.mock_gap_service._generate_diagnosis.return_value = expected_diagnosis
        
        result = self.diagnosis_generator.generate_diagnosis(
            [], {}, GateDecision.PASS, "通过"
        )
        
        assert result == expected_diagnosis
        self.mock_gap_service._generate_diagnosis.assert_called_once()
    
    def test_check_metadata_integrity(self):
        """测试元数据完整性检�?""
        # 设置Mock返回�?        expected_integrity = {"integrity_check": "PASSED", "issues": []}
        self.mock_gap_service._check_metadata_integrity.return_value = expected_integrity
        
        result = self.diagnosis_generator.check_metadata_integrity([])
        
        assert result == expected_integrity
        self.mock_gap_service._check_metadata_integrity.assert_called_once()


class TestAnalyzeGapsImpl:
    """analyze_gaps_impl函数测试"""

    @patch('zservices.services.gap_analysis_service_gaps.generate_trace_id')
    def test_analyze_gaps_impl_success(self, mock_generate_trace_id):
        """测试analyze_gaps_impl成功执行"""
        mock_generate_trace_id.return_value = "test_trace_id"
        
        # Mock所有依�?        mock_gap_service = Mock()
        
        # Mock各个组件的返回�?        mock_baseline_summary = ({"baseline_hash": "test_hash"}, "hash123")
        mock_gaps = [Mock(spec=GapInfo)]
        mock_estimated_time = 5.0
        mock_estimated_volume = 100
        mock_gate_decision = GateDecision.PASS
        mock_gate_reason = "通过"
        mock_diagnosis = {"status": "success"}
        
        # 设置Mock返回�?        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager, \
             patch('zservices.services.gap_analysis_service_gaps.GapAnalyzer') as MockGapAnalyzer, \
             patch('zservices.services.gap_analysis_service_gaps.GateController') as MockGateController, \
             patch('zservices.services.gap_analysis_service_gaps.DiagnosisGenerator') as MockDiagnosisGenerator:
            
            # 配置Mock实例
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
            
            # Mock gap_analysis_service的方�?            mock_gap_service._resolve_target_symbols.return_value = ["AAPL"]
            mock_gap_service._validate_input_parameters.return_value = None
            mock_gap_service._ensure_dependency_health.return_value = None
            
            # 执行测试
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
            
            # 验证结果
            assert isinstance(result, GapAnalysisResult)
            assert result.total_symbols == 1  # 修正：应该是1个股�?            assert result.total_gaps == len(mock_gaps)
            assert result.gate_decision == mock_gate_decision

    def test_analyze_gaps_impl_empty_symbols(self):
        """测试空股票列表处�?""
        # Mock所有依�?        mock_gap_service = Mock()
        
        # 设置Mock返回�?- 空股票列表应该返回PASS
        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager, \
             patch('zservices.services.gap_analysis_service_gaps.GapAnalyzer') as MockGapAnalyzer, \
             patch('zservices.services.gap_analysis_service_gaps.GateController') as MockGateController, \
             patch('zservices.services.gap_analysis_service_gaps.DiagnosisGenerator') as MockDiagnosisGenerator:
            
            # 配置Mock实例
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
            mock_gate_ctrl.apply_gate_strategy.return_value = (GateDecision.PASS, "无缺�?)
            
            mock_diagnosis_gen = MockDiagnosisGenerator.return_value
            mock_diagnosis_gen.generate_diagnosis.return_value = {"status": "no_gaps"}
            
            # 执行测试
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
            
            # 验证结果
            assert isinstance(result, GapAnalysisResult)
            assert result.total_symbols == 0  # 修正：空列表应该�?个股�?            assert result.total_gaps == 0
            assert result.gate_message == "输入股票列表为空"

    def test_analyze_gaps_impl_cached_result(self):
        """测试缓存结果返回"""
        # Mock所有依�?        mock_gap_service = Mock()
        
        # 创建缓存的结�?        cached_result = GapAnalysisResult(
            data_type="stock",
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="缓存结果",
            diagnosis={},
            trace_id="cached_trace",
            analysis_timestamp="2023-01-01T00:00:00"
        )
        
        # 设置Mock返回�?        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager:
            
            # 配置Mock实例 - 返回缓存结果
            mock_baseline_calc = MockBaselineCalculator.return_value
            mock_baseline_calc.calculate_baseline.return_value = ({}, "hash123")
            
            mock_cache_mgr = MockCacheManager.return_value
            mock_cache_mgr._generate_cache_key.return_value = "cache_key"
            mock_cache_mgr.get_cached_result.return_value = cached_result
            
            # 执行测试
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
            
            # 验证结果
            assert isinstance(result, GapAnalysisResult)
            assert result.gate_message == "缓存结果"

    def test_analyze_gaps_impl_gate_block(self):
        """测试门禁阻断情况"""
        # Mock所有依�?        mock_gap_service = Mock()
        
        # Mock gap_analysis_service的方�?        mock_gap_service._resolve_target_symbols.return_value = ["AAPL"]
        mock_gap_service._validate_input_parameters.return_value = None
        mock_gap_service._ensure_dependency_health.return_value = None
        
        # 设置Mock返回�?        with patch('zservices.services.gap_analysis_service_gaps.BaselineCalculator') as MockBaselineCalculator, \
             patch('zservices.services.gap_analysis_service_gaps.CacheManager') as MockCacheManager, \
             patch('zservices.services.gap_analysis_service_gaps.GapAnalyzer') as MockGapAnalyzer, \
             patch('zservices.services.gap_analysis_service_gaps.GateController') as MockGateController, \
             patch('zservices.services.gap_analysis_service_gaps.DiagnosisGenerator') as MockDiagnosisGenerator:
            
            # 配置Mock实例
            mock_baseline_calc = MockBaselineCalculator.return_value
            mock_baseline_calc.calculate_baseline.return_value = ({}, "hash123")
            
            mock_cache_mgr = MockCacheManager.return_value
            mock_cache_mgr._generate_cache_key.return_value = "cache_key"
            mock_cache_mgr.get_cached_result.return_value = None  # 无缓�?            
            mock_gap_analyzer = MockGapAnalyzer.return_value
            mock_gap_analyzer.analyze_gaps_for_symbols.return_value = []
            mock_gap_analyzer.estimate_download_time.return_value = 5.0
            mock_gap_analyzer.estimate_data_volume.return_value = 100
            
            # 门禁阻断
            mock_gate_controller = MockGateController.return_value
            mock_gate_controller.apply_gate_strategy.return_value = (GateDecision.BLOCK, "数据缺口过多，阻断执�?)
            
            mock_diagnosis_gen = MockDiagnosisGenerator.return_value
            mock_diagnosis_gen.generate_diagnosis.return_value = {"status": "blocked"}
            mock_diagnosis_gen.check_metadata_integrity.return_value = {"integrity": "ok"}
            
            # 执行测试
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
            
            # 验证结果
            assert isinstance(result, GapAnalysisResult)
            assert result.total_symbols == 1  # 修正：应该是1个股�?            assert result.gate_decision == GateDecision.BLOCK
            assert "阻断" in result.gate_message


class TestGapAnalysisServiceIntegration:
    """GapAnalysisService集成测试"""

    def test_gap_analysis_service_analyze_gaps(self):
        """测试GapAnalysisService的analyze_gaps方法"""
        # 创建mock的GapAnalysisService
        mock_service = Mock()
        mock_service.analyze_gaps = Mock()
        
        # 模拟analyze_gaps_impl的返回�?        expected_result = GapAnalysisResult(
            data_type="stock", total_symbols=1, total_gaps=0, gaps=[],
            estimated_time_minutes=0.0, estimated_volume_mb=0,
            gate_decision=GateDecision.PASS, gate_message="test",
            diagnosis={}, trace_id="test", analysis_timestamp="2023-01-01T00:00:00"
        )
        
        with patch('zservices.services.gap_analysis_service_gaps.analyze_gaps_impl') as mock_impl:
            mock_impl.return_value = expected_result
            
            # 模拟真实的analyze_gaps方法调用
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
