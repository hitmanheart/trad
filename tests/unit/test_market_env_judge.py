#!/usr/bin/env python3
"""
MarketEnvJudgeService 市场环境识别服务单元测试

测试市场环境识别服务的核心功能：
1. 市场状态判断功能测试
2. 交易员环境适应性评分测试
3. 输出契约验证测试
4. 错误处理和边界条件测试
5. 配置管理集成测试
"""

from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from share.contracts.market_env_contracts import (
    MarketEnvJudgeOutputContract,
    TraderAdaptationContract,
)
from share.types.business_types import TraderType
from share.types.market_environment_types import (
    MarketEnvironment,
    MarketStateFeatures,
    TrendDirection,
    VolatilityState,
)
from tests.base import BaseTestCase
from zcore.market_env.feature_engineering import FeatureConfig, MarketFeatureEngineer
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService, ServiceConfig
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V3,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5,
    MARKET_ENV_MODEL_FEATURE_NAMES,
    MARKET_ENV_MODEL_FEATURE_NAMES_V2,
    get_market_env_model_feature_names,
    normalize_market_env_feature_profile,
)


def test_market_env_judge_does_not_load_unbound_local_model_without_active_pointer(
    tmp_path, monkeypatch
) -> None:
    service = MarketEnvJudgeService(
        ServiceConfig(
            model_save_dir=str(tmp_path),
            model_version="legacy",
            auto_load_existing_model=False,
        )
    )
    legacy_model = tmp_path / "market_env_model_legacy.pkl"
    legacy_model.write_bytes(b"unbound")
    loaded: list[str] = []

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "active_model_pointer_unavailable"},
    )
    monkeypatch.setattr(service, "load_model", lambda path, version=None: loaded.append(str(path)))

    service._try_load_existing_model()

    assert loaded == []


class TestMarketEnvJudgeService(BaseTestCase):
    """MarketEnvJudgeService 单元测试类"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)

        # 创建测试实例
        self.service = MarketEnvJudgeService()

        # 创建测试数据
        self.test_index_data = self._create_test_index_data()
        self.test_sector_daily_data = self._create_test_sector_daily_data()
        self.test_macro_data = self._create_test_macro_data()

        # 创建简单的测试数据用于基本测试
        self.index_data = pd.DataFrame(
            {
                "close": [100, 102, 104, 103, 105],
                "volume": [1000, 1100, 1200, 1050, 1300],
                "high": [101, 103, 105, 104, 106],
                "low": [99, 101, 103, 102, 104],
                "trade_date": pd.date_range("2024-01-01", periods=5),
            }
        )

    def _create_test_index_data(self) -> pd.DataFrame:
        """创建测试指数数据"""
        dates = pd.date_range("2024-01-01", periods=30, freq="D")
        np.random.seed(42)  # 固定随机种子

        # 创建上涨趋势数据
        base_price = 100
        returns = np.random.normal(0.01, 0.02, 30)  # 平均1%日收益率
        prices = base_price * np.cumprod(1 + returns)

        return pd.DataFrame(
            {
                "close": prices,
                "open": prices * np.random.uniform(0.99, 1.01, 30),
                "high": prices * np.random.uniform(1.00, 1.03, 30),
                "low": prices * np.random.uniform(0.97, 1.00, 30),
                "volume": np.random.normal(1000000, 200000, 30),
                "pct_chg": returns * 100,
            },
            index=dates,
        )

    def _create_test_sector_daily_data(self) -> pd.DataFrame:
        """创建测试板块日行情数据（ths_daily 口径）。"""
        dates = pd.date_range("2024-01-01", periods=30, freq="D")
        ts_codes = ["885001.TI", "885002.TI", "885003.TI"]

        data = []
        for date in dates:
            for ts_code in ts_codes:
                data.append(
                    {
                        "trade_date": date.strftime("%Y%m%d"),
                        "ts_code": ts_code,
                        "close": np.random.uniform(50, 150),
                        "pct_change": np.random.normal(0, 3),
                        "vol": np.random.normal(500000, 100000),
                    }
                )

        return pd.DataFrame(data)

    def _create_test_macro_data(self) -> pd.DataFrame:
        """创建测试宏观数据"""
        dates = pd.date_range("2024-01-01", periods=30, freq="D")
        indicators = ["CPI", "GDP增长率", "利率"]

        data = []
        for date in dates:
            for indicator in indicators:
                data.append(
                    {
                        "trade_date": date.strftime("%Y%m%d"),
                        "indicator_name": indicator,
                        "value": np.random.uniform(1, 10),
                    }
                )

        return pd.DataFrame(data)

    def test_judge_market_state_normal_case(self):
        """测试正常情况下的市场状态判断"""
        result = self.service.judge_market_state(
            index_data=self.index_data,
            sector_daily_data=self.test_sector_daily_data,
            macro_data=self.test_macro_data,
        )

        # 验证返回类型
        assert isinstance(result, MarketEnvJudgeOutputContract)

        # 验证必需字段
        assert isinstance(result.environment, MarketEnvironment)
        assert isinstance(result.confidence, float)
        assert 0.0 <= result.confidence <= 1.0
        assert isinstance(result.probability_distribution, dict)
        assert isinstance(result.volatility_state, VolatilityState)
        assert isinstance(result.trend_direction, TrendDirection)
        assert isinstance(result.trend_strength, float)
        assert -1.0 <= result.trend_strength <= 1.0
        assert isinstance(result.timestamp, datetime)

        # 验证返回结果
        assert result.environment in [e for e in MarketEnvironment]
        assert result.volatility_state in [v for v in VolatilityState]
        assert result.trend_direction in [t for t in TrendDirection]

        # 验证概率分布
        total_prob = sum(result.probability_distribution.values())
        assert 0.99 <= total_prob <= 1.01  # 允许浮点误差

    def test_normalize_market_env_feature_profile_always_returns_active_profile(self):
        assert normalize_market_env_feature_profile(None) == str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
        assert normalize_market_env_feature_profile("baseline_v1") == str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
        assert normalize_market_env_feature_profile("expanded_v1") == str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
        assert normalize_market_env_feature_profile(MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2) == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2

    def test_market_env_feature_profiles_keep_v2_and_v3_contracts(self):
        assert len(get_market_env_model_feature_names(profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2)) == 12
        assert len(get_market_env_model_feature_names(profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V3)) == 17
        assert len(get_market_env_model_feature_names(profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4)) == 19
        assert len(get_market_env_model_feature_names(profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5)) == 16
        assert len(MARKET_ENV_MODEL_FEATURE_NAMES) == 16

    def test_feature_engineer_emits_trend_persistence_and_cross_recency(self):
        engineer = MarketFeatureEngineer(FeatureConfig())
        dates = pd.date_range("2024-01-01", periods=140, freq="B")
        close = np.linspace(100.0, 180.0, len(dates))
        index_data = pd.DataFrame(
            {
                "close": close,
                "open": close * 0.998,
                "high": close * 1.003,
                "low": close * 0.997,
                "volume": np.linspace(1_000_000, 1_500_000, len(dates)),
            },
            index=dates,
        )

        features = engineer.extract_all_features(index_data=index_data)

        assert features.ma20_ma60_cross == 1.0
        assert features.ma20_ma60_persistence_days is not None
        assert features.ma20_ma60_cross_recency is not None
        assert float(features.ma20_ma60_persistence_days) > 0.9
        assert 0.0 <= float(features.ma20_ma60_cross_recency) <= 0.1

    def test_feature_engineer_caps_rally_from_60d_low_when_anomalous_low_exists(self):
        engineer = MarketFeatureEngineer(FeatureConfig())
        dates = pd.date_range("2024-01-01", periods=90, freq="B")
        close = np.full(len(dates), 4000.0)
        close[50] = 10.0
        index_data = pd.DataFrame(
            {
                "close": close,
                "open": close,
                "high": close * 1.001,
                "low": close * 0.999,
                "volume": np.linspace(1_000_000, 1_100_000, len(dates)),
            },
            index=dates,
        )

        features = engineer.extract_all_features(index_data=index_data)

        assert features.rally_from_60d_low == pytest.approx(1.0, abs=1e-9)

    def test_feature_engineer_keeps_volatility_and_volume_features_finite_at_boundary(self):
        engineer = MarketFeatureEngineer(FeatureConfig())
        dates = pd.date_range("2024-01-01", periods=21, freq="B")
        close = np.linspace(100.0, 120.0, len(dates))
        index_data = pd.DataFrame(
            {
                "close": close,
                "open": close * 0.998,
                "high": close * 1.003,
                "low": close * 0.997,
                "volume": np.linspace(1_000_000, 1_200_000, len(dates)),
            },
            index=dates,
        )

        features = engineer.extract_all_features(index_data=index_data)

        for value in (
            features.historical_volatility,
            features.parkinson_volatility,
            features.volatility_ratio,
            features.volatility_trend,
            features.volume_trend,
        ):
            assert value is not None
            assert np.isfinite(float(value))

    def test_unified_extract_market_features_matches_traditional_model_features(self):
        traditional_engineer = MarketFeatureEngineer(FeatureConfig())
        dates = pd.date_range("2024-01-01", periods=140, freq="B")
        close = np.linspace(120.0, 80.0, len(dates))
        index_data = pd.DataFrame(
            {
                "close": close,
                "open": close * 1.001,
                "high": close * 1.01,
                "low": close * 0.99,
                "volume": np.linspace(1_500_000, 900_000, len(dates)),
            },
            index=dates,
        )
        expected = traditional_engineer.extract_all_features(index_data=index_data)

        actual = self.service.extract_market_features(index_data=index_data)

        for feature_name in get_market_env_model_feature_names(
            profile=MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4
        ):
            expected_value = getattr(expected, feature_name, None)
            actual_value = getattr(actual, feature_name, None)
            if expected_value is None:
                assert actual_value is None, feature_name
                continue
            assert actual_value is not None, feature_name
            assert float(actual_value) == pytest.approx(float(expected_value), abs=1e-9), feature_name

    def test_load_model_sets_active_profile_for_supported_model(self):
        class _Scaler:
            n_features_in_ = len(MARKET_ENV_MODEL_FEATURE_NAMES)

        def _fake_load_model(_path: str):
            self.service.ml_model.feature_names = list(MARKET_ENV_MODEL_FEATURE_NAMES)
            self.service.ml_model.scaler = _Scaler()
            self.service.ml_model.is_trained = True

        self.service.config.model_feature_profile = "baseline_v1"
        with patch.object(self.service.ml_model, "load_model", _fake_load_model):
            ok = self.service.load_model("dummy.pkl", version="legacy_v1")

        assert ok is True
        assert self.service.config.model_feature_profile == str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)

    def test_load_model_rejects_legacy_profile_model(self):
        class _Scaler:
            n_features_in_ = 7

        def _fake_load_model(_path: str):
            self.service.ml_model.feature_names = []
            self.service.ml_model.scaler = _Scaler()
            self.service.ml_model.is_trained = True

        with patch.object(self.service.ml_model, "load_model", _fake_load_model):
            ok = self.service.load_model("legacy_baseline.pkl", version="legacy_v1")

        assert ok is False

    def test_load_model_accepts_legacy_v2_profile_model(self):
        class _Scaler:
            n_features_in_ = len(MARKET_ENV_MODEL_FEATURE_NAMES_V2)

        def _fake_load_model(_path: str):
            self.service.ml_model.feature_names = list(MARKET_ENV_MODEL_FEATURE_NAMES_V2)
            self.service.ml_model.scaler = _Scaler()
            self.service.ml_model.is_trained = True

        with patch.object(self.service.ml_model, "load_model", _fake_load_model):
            ok = self.service.load_model("legacy_v2.pkl", version="legacy_v2")

        assert ok is True
        assert self.service.config.model_feature_profile == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2

    def test_load_model_updates_service_version_to_loaded_version(self):
        class _Scaler:
            n_features_in_ = len(MARKET_ENV_MODEL_FEATURE_NAMES)

        def _fake_load_model(_path: str):
            self.service.ml_model.feature_names = list(MARKET_ENV_MODEL_FEATURE_NAMES)
            self.service.ml_model.scaler = _Scaler()
            self.service.ml_model.is_trained = True

        self.service.config.model_version = "v1.0"
        with patch.object(self.service.ml_model, "load_model", _fake_load_model):
            ok = self.service.load_model("active.pkl", version="market_env_active_v20260412")

        assert ok is True
        assert self.service.config.model_version == "market_env_active_v20260412"

    def test_judge_market_state_wraps_model_predict_failure(self):
        with patch.object(self.service, "_is_model_loaded", True), patch.object(
            self.service, "is_model_trained", return_value=True
        ), patch.object(
            self.service,
            "extract_market_features",
            return_value=MarketStateFeatures(rsi=50.0, macd=0.1, bollinger_position=0.0),
        ), patch.object(
            self.service,
            "_predict_with_model",
            side_effect=ValueError("predict boom"),
        ):
            with pytest.raises(RuntimeError, match="market_env_model_predict_failed"):
                self.service.judge_market_state(index_data=self.index_data)

    def test_judge_market_state_re_raises_wrapped_runtime_error(self):
        with patch.object(self.service, "_is_model_loaded", True), patch.object(
            self.service, "is_model_trained", return_value=True
        ), patch.object(
            self.service,
            "extract_market_features",
            return_value=MarketStateFeatures(rsi=50.0, macd=0.1, bollinger_position=0.0),
        ), patch.object(
            self.service,
            "_predict_with_model",
            side_effect=RuntimeError("wrapped failure"),
        ):
            with pytest.raises(RuntimeError, match="market_env_model_predict_failed"):
                self.service.judge_market_state(index_data=self.index_data)

    def test_analyze_trend_uses_multiple_signals(self):
        direction, strength = self.service._analyze_trend(  # noqa: SLF001
            MarketStateFeatures(
                rsi=74.0,
                macd=0.45,
                bollinger_position=0.08,
                volume_trend=0.12,
            )
        )

        assert direction == TrendDirection.UPWARD
        assert strength > 0.1

    def test_fallback_prediction_reads_market_state_features_directly(self):
        out = self.service._fallback_prediction(  # noqa: SLF001
            MarketStateFeatures(
                rsi=76.0,
                macd=0.4,
                bollinger_position=0.09,
                volume_trend=0.1,
                historical_volatility=0.12,
                parkinson_volatility=0.11,
            )
        )

        assert out["trend_direction"] == TrendDirection.UPWARD
        assert out["volatility_state"] in {VolatilityState.LOW, VolatilityState.MEDIUM}

    def test_judge_market_state_with_timestamp(self):
        """测试带时间戳的市场状态判断"""
        test_timestamp = datetime(2024, 1, 15, 10, 30, 0)

        result = self.service.judge_market_state(
            index_data=self.test_index_data,
            timestamp=test_timestamp,
        )

        assert result.timestamp == test_timestamp

    def test_judge_market_state_minimal_data(self):
        """测试最小数据集的市场状态判断"""
        # 只提供指数数据
        result = self.service.judge_market_state(
            index_data=self.test_index_data,
        )

        assert isinstance(result, MarketEnvJudgeOutputContract)
        assert isinstance(result.environment, MarketEnvironment)

    def test_judge_market_state_empty_data(self):
        """测试空数据的处理"""
        empty_data = pd.DataFrame()

        result = self.service.judge_market_state(
            index_data=empty_data,
        )

        # 应该返回默认结果而不是抛出异常
        assert isinstance(result, MarketEnvJudgeOutputContract)
        assert result.environment == MarketEnvironment.NEUTRAL
        assert result.confidence == 0.5

    def test_judge_market_state_invalid_data(self):
        """测试无效数据的处理"""
        # 缺少必要列的数据
        invalid_data = pd.DataFrame(
            {
                "price": [100, 101, 102],  # 错误的列名
            }
        )

        result = self.service.judge_market_state(
            index_data=invalid_data,
        )

        # 应该返回默认结果
        assert isinstance(result, MarketEnvJudgeOutputContract)
        assert result.environment == MarketEnvironment.NEUTRAL
        assert result.confidence == 0.5

    def test_get_trader_environment_score_normal_case(self):
        """测试正常情况下的交易员环境适应性评分"""
        # 先获取市场状态
        market_state = self.service.judge_market_state(
            index_data=self.test_index_data,
        )

        # 测试所有交易员类型
        for trader_type in TraderType:
            result = self.service.get_trader_environment_score(
                trader_type=trader_type,
                market_state=market_state,
            )

            # 验证返回类型
            assert isinstance(result, TraderAdaptationContract)

            # 验证必需字段
            assert result.trader_type == trader_type
            assert result.environment == market_state.environment
            assert isinstance(result.adaptation_score, float)
            assert 0.0 <= result.adaptation_score <= 1.0
            assert isinstance(result.performance_expectation, float)
            assert -1.0 <= result.performance_expectation <= 1.0
            assert result.risk_level in ["low", "medium", "high"]
            assert isinstance(result.recommended_position_size, float)
            assert 0.0 <= result.recommended_position_size <= 1.0
            assert isinstance(result.timestamp, datetime)

    def test_get_trader_environment_score_specific_combinations(self):
        """测试特定交易员类型和市场环境组合的评分"""
        # 创建市场状态
        market_state = MarketEnvJudgeOutputContract(
            environment=MarketEnvironment.BULL_MARKET,
            confidence=0.8,
            probability_distribution={MarketEnvironment.BULL_MARKET: 1.0},
            volatility_state=VolatilityState.LOW,
            trend_direction=TrendDirection.UPWARD,
            trend_strength=0.7,
            timestamp=datetime.now(),
        )

        # 测试稳健型交易员在牛市中的表现
        score = self.service.get_trader_environment_score(
            trader_type=TraderType.STABLE, market_state=market_state
        )
        assert isinstance(score, TraderAdaptationContract)
        assert 0.0 <= score.adaptation_score <= 1.0

        # 创建震荡市状态
        sideways_state = MarketEnvJudgeOutputContract(
            environment=MarketEnvironment.VOLATILE_SIDEWAYS,
            confidence=0.7,
            probability_distribution={MarketEnvironment.VOLATILE_SIDEWAYS: 1.0},
            volatility_state=VolatilityState.HIGH,
            trend_direction=TrendDirection.SIDEWAYS,
            trend_strength=0.3,
            timestamp=datetime.now(),
        )

        # 测试趋势型交易员在震荡市中的表现
        score = self.service.get_trader_environment_score(
            trader_type=TraderType.TREND, market_state=sideways_state
        )
        assert isinstance(score, TraderAdaptationContract)
        assert 0.0 <= score.adaptation_score <= 1.0

    def test_market_environment_enum_coverage(self):
        """测试MarketEnvironment枚举的完整性"""
        # 验证所有枚举值都能被正确处理
        for env in MarketEnvironment:
            # 创建对应的市场状态
            market_state = MarketEnvJudgeOutputContract(
                environment=env,
                confidence=0.5,
                probability_distribution={env: 1.0},
                volatility_state=VolatilityState.MEDIUM,
                trend_direction=TrendDirection.SIDEWAYS,
                trend_strength=0.5,
                timestamp=datetime.now(),
            )

            # 验证能正确处理每种环境
            score = self.service.get_trader_environment_score(
                trader_type=TraderType.STABLE, market_state=market_state
            )
            assert isinstance(score, TraderAdaptationContract)
            assert score.environment == env

    def test_trader_type_enum_coverage(self):
        """测试TraderType枚举覆盖率"""
        market_state = self.service.judge_market_state(
            index_data=self.test_index_data,
        )

        # 验证所有交易员类型都能被正确处理
        for trader_type in TraderType:
            result = self.service.get_trader_environment_score(
                trader_type=trader_type,
                market_state=market_state,
            )

            assert result.trader_type == trader_type

    def test_caching_functionality(self):
        """测试缓存功能"""
        # 启用缓存
        with patch.object(self.service.config, "enable_cache", True):
            # 第一次调用
            result1 = self.service.judge_market_state(
                index_data=self.test_index_data,
            )

            # 第二次调用相同数据
            result2 = self.service.judge_market_state(
                index_data=self.test_index_data,
            )

            # 结果应该相同（来自缓存）
            assert result1.environment == result2.environment
            assert result1.confidence == result2.confidence

    def test_logging_integration(self):
        """测试日志集成"""
        # 简化测试，只验证方法能正常执行
        result = self.service.judge_market_state(
            index_data=self.test_index_data,
        )

        # 验证返回结果正常
        assert isinstance(result, MarketEnvJudgeOutputContract)
        assert isinstance(result.environment, MarketEnvironment)

    def test_model_fallback_strategy(self):
        """测试模型回退策略"""
        # 模拟模型未加载的情况
        with patch.object(self.service, "_is_model_loaded", False):
            result = self.service.judge_market_state(
                index_data=self.test_index_data,
            )

            # 应该使用回退策略并返回有效结果
            assert isinstance(result, MarketEnvJudgeOutputContract)
            assert isinstance(result.environment, MarketEnvironment)

    def test_error_handling_robustness(self):
        """测试错误处理的健壮性"""
        # 测试各种异常情况
        test_cases = [
            (None, None, None),  # 全部为None
            (pd.DataFrame(), pd.DataFrame(), pd.DataFrame()),  # 空DataFrame
        ]

        for index_data, sector_daily_data, macro_data in test_cases:
            result = self.service.judge_market_state(
                index_data=index_data,
                sector_daily_data=sector_daily_data,
                macro_data=macro_data,
            )

            # 所有情况都应该返回有效的默认结果
            assert isinstance(result, MarketEnvJudgeOutputContract)
            assert result.environment == MarketEnvironment.NEUTRAL
            assert result.confidence == 0.5

    def test_performance_metrics(self):
        """测试性能指标"""
        start_time = datetime.now()

        result = self.service.judge_market_state(
            index_data=self.test_index_data,
        )

        end_time = datetime.now()
        processing_time = (end_time - start_time).total_seconds() * 1000

        # 验证处理时间合理（应该在合理范围内）
        assert processing_time < 5000  # 5秒内完成

        # 验证返回的处理时间字段
        if result.processing_time_ms is not None:
            assert isinstance(result.processing_time_ms, float)
            assert result.processing_time_ms > 0

    def test_contract_validation(self):
        """测试契约验证"""
        result = self.service.judge_market_state(
            index_data=self.test_index_data,
        )

        # 验证输出契约的所有约束
        assert 0.0 <= result.confidence <= 1.0
        assert -1.0 <= result.trend_strength <= 1.0

        # 验证概率分布约束
        total_prob = sum(result.probability_distribution.values())
        assert 0.99 <= total_prob <= 1.01

        # 验证所有概率都是非负的
        for prob in result.probability_distribution.values():
            assert prob >= 0.0

    def test_data_consistency(self):
        """测试数据一致性"""
        # 多次调用相同数据应该得到一致的结果
        results = []
        for _ in range(3):
            result = self.service.judge_market_state(
                index_data=self.test_index_data,
            )
            results.append(result)

        # 验证结果一致性（在没有随机性的情况下）
        base_result = results[0]
        for result in results[1:]:
            assert result.environment == base_result.environment
            # 置信度可能有小的差异，但应该在合理范围内
            assert abs(result.confidence - base_result.confidence) < 0.1
