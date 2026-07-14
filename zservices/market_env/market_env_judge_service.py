#!/usr/bin/env python3
"""
市场环境判断服务 - ZServices。整合特征工程和ML模型能力，提供统一的市场环境判断服务
"""

import pickle
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from share.contracts.market_env_contracts import (
    MarketEnvJudgeInputContract,
    MarketEnvJudgeOutputContract,
    build_market_env_axis_probability_read,
)
from share.types.market_environment_types import (
    FeatureCacheConfig,
    MarketEnvironment as ShareMarketEnvironment,
    MarketEnvTraderStyle,
    MarketStateFeatures,
    SectorHeatInfo,
    TrendDirection,
    UnifiedMarketFeatures,
    VolatilityState,
)
from zcore.market_env.feature_engineering import (
    FeatureConfig,
    MarketFeatureEngineer,
    UnifiedMarketFeatureEngineer,
)
from zcore.market_env.ml_models import KMeansTransformerModel, ModelConfig
from zinfra.logging import get_logger
from zservices.market_env.market_env_judge_service_heavy_mixin import (
    MarketEnvJudgeServiceHeavyMixin,
    _MarketEnvDefaultOutput,
    _MarketEnvPredictionResult,
)
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    get_market_env_model_feature_names,
    infer_market_env_feature_profile,
)

logger = get_logger(__name__)
_RECOVERABLE_DISPLAY_ONLY_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
_RECOVERABLE_MODEL_PERSISTENCE_EXCEPTIONS = (
    AttributeError,
    EOFError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    pickle.PickleError,
)


@dataclass
class ServiceConfig:
    """服务配置"""

    # 模型配置
    model_save_dir: str = "models/market_env"
    model_version: str = "v1.0"
    auto_retrain_threshold: float = 0.7  # 自动重训练阈值
    # 特征工程配置
    feature_config: FeatureConfig | None = None
    model_config: ModelConfig | None = None

    # 统一特征仓库配置
    use_unified_features: bool = True  # 是否使用统一特征仓库
    feature_cache_config: FeatureCacheConfig | None = None
    model_feature_profile: str = str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)

    # 缓存配置
    enable_cache: bool = True
    cache_ttl_minutes: int = 30  # 缓存TTL（分钟）
    auto_load_existing_model: bool = True

    # 回退策略配置
    enable_fallback: bool = True
    fallback_confidence_threshold: float = 0.5

    # 日志配置
    log_predictions: bool = True
    log_features: bool = False


class MarketEnvJudgeService(MarketEnvJudgeServiceHeavyMixin):
    """市场环境判断服务实现"""

    def __init__(self, config: ServiceConfig | None = None) -> None:
        self.config = config or ServiceConfig()

        # 初始化特征工程组件
        if self.config.use_unified_features:
            # 使用统一特征仓库
            self.unified_feature_engineer: UnifiedMarketFeatureEngineer | None = (
                UnifiedMarketFeatureEngineer(
                    config=self.config.feature_config or FeatureConfig(),
                    cache_config=self.config.feature_cache_config or FeatureCacheConfig(),
                )
            )
            self.feature_engineer: MarketFeatureEngineer | None = None  # 保持向后兼容
        else:
            # 使用传统特征工程
            self.feature_engineer = MarketFeatureEngineer(
                self.config.feature_config or FeatureConfig()
            )
            self.unified_feature_engineer = None

        self.ml_model = KMeansTransformerModel(self.config.model_config or ModelConfig())

        # 缓存
        self._prediction_cache: dict[str, MarketEnvJudgeOutputContract] = {}
        self._cache_timestamps: dict[str, datetime] = {}

        # 状态
        self._is_model_loaded = False
        self._last_training_time: datetime | None = None

        # 默认服务读取 formal active 模型；版本化 factory 创建的实例必须由调用方显式加载。
        if self.config.auto_load_existing_model:
            self._try_load_existing_model()


    # =========================================================================
    # 兼容接口（供旧分区器/测试使用）
    # =========================================================================

    def validate_environment_partition(
        self, partitions: dict[ShareMarketEnvironment, pd.DataFrame]
    ) -> bool:
        """验证环境分区结果（迁移期兼容层）。"""
        if not isinstance(partitions, dict) or not partitions:
            return False
        total = 0
        for env, df in partitions.items():
            if not isinstance(env, ShareMarketEnvironment):
                return False
            if not isinstance(df, pd.DataFrame):
                return False
            total += len(df)
        return total > 0


    def _normalize_probability_distribution(
        self,
        probability_distribution: Mapping[ShareMarketEnvironment, object] | None,
        *,
        preferred_env: object | None = None,
    ) -> dict[ShareMarketEnvironment, float]:
        """归一化概率分布为合法契约口径（和值=1，非负）。"""
        normalized: dict[ShareMarketEnvironment, float] = {
            env: 0.0 for env in ShareMarketEnvironment
        }

        if isinstance(probability_distribution, dict):
            for env, value in probability_distribution.items():
                if env in normalized:
                    try:
                        normalized[env] = max(0.0, float(value))
                    except (TypeError, ValueError, OverflowError):
                        normalized[env] = 0.0

        total = float(sum(normalized.values()))
        if total <= 0.0 or not np.isfinite(total):
            # 完全不可用时：给 preferred_env/NEUTRAL 100% 概率
            fallback_env = (
                preferred_env if preferred_env in normalized else ShareMarketEnvironment.NEUTRAL
            )
            normalized = {env: 0.0 for env in ShareMarketEnvironment}
            normalized[fallback_env] = 1.0
            return normalized

        for env in list(normalized.keys()):
            normalized[env] = float(normalized[env] / total)
        return normalized


    # NOTE(SSOT): legacy analyze_concept_heat 已被全仓替换为板块口径 analyze_sector_heat。

    # NOTE(SSOT): judge_market_state_v2 已移除；judge_market_state 已统一为“板块口径 + 自动加载本地 SSOT”。

    def analyze_sector_heat(
        self,
        sector_daily_data: pd.DataFrame,
        lookback_period: int = 20,
    ) -> list[SectorHeatInfo]:
        """v2：板块热度分析（ths_daily 口径）。"""
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.market_env.data_adapters import SectorHeatAnalyzer

            # Best-effort name mapping (display only).
            udm = get_local_unified_data_manager()
            idx = udm.load_sector_index()
            mapping: dict[str, str] = {}
            if not idx.empty and {"ts_code", "name"}.issubset(set(idx.columns)):
                mapping = {str(r["ts_code"]): str(r["name"]) for _, r in idx[["ts_code", "name"]].iterrows()}

            ana = SectorHeatAnalyzer()
            _ = lookback_period  # reserved (kept for signature compatibility)
            return ana.analyze_sector_heat(sector_daily_data, ts_code_to_name=mapping)
        except _RECOVERABLE_DISPLAY_ONLY_EXCEPTIONS as e:
            logger.error("analyze_sector_heat failed: %s", e)
            return []


    def train(
        self,
        training_data: pd.DataFrame,
        features: list[str] | None = None,
        **kwargs,
    ) -> bool:
        """训练模型

        Args:
            training_data: 训练数据
            features: 特征列表
            **kwargs: 其他参数

        Returns:
            训练是否成功

        """
        try:
            # 真实训练必须走本地 SSOT runtime：不允许在此方法内使用传入 DF 伪造训练成功
            logger.warning(
                "MarketEnvJudgeService.train 已废弃：训练必须走本地 SSOT runtime；"
                "将忽略传入 training_data/features，仅作为触发器使用。"
            )

            from zservices.market_env.training_runtime import (
                run_scheduled_market_env_training_job,
            )

            window_days = int(kwargs.get("window_days", 730))
            index_universe = kwargs.get("index_universe")
            as_of_date = kwargs.get("as_of_date")
            sampling_strategy = kwargs.get("sampling_strategy")

            extra_meta = dict(kwargs.get("metadata") or {})
            extra_meta.setdefault("called_from", "MarketEnvJudgeService.train")

            result = run_scheduled_market_env_training_job(
                window_days=window_days,
                index_universe=index_universe,
                as_of_date=as_of_date,
                sampling_strategy=sampling_strategy,
                trigger_source="market_env_judge_service.train",
                extra_metadata=extra_meta,
            )

            ok = bool(result.get("success"))
            if ok:
                self._try_load_existing_model()
                self._last_training_time = datetime.now()
                return True

            logger.error("MarketEnv 训练触发失败: %s", result.get("error") or result)
            return False

        except _RECOVERABLE_DISPLAY_ONLY_EXCEPTIONS as e:
            logger.error("模型训练失败: %s", e)
            return False

    def save_model(self, model_path: str, version: str | None = None) -> bool:
        """保存模型

        Args:
            model_path: 模型保存路径
            version: 模型版本

        Returns:
            保存是否成功

        """
        try:
            self.ml_model.save_model(model_path)
            self._is_model_loaded = True
            logger.info("模型已保存到: %s", model_path)
            return True
        except _RECOVERABLE_MODEL_PERSISTENCE_EXCEPTIONS as e:
            logger.error("模型保存失败: %s", e)
            return False

    def load_model(self, model_path: str, version: str | None = None) -> bool:
        """加载模型

        Args:
            model_path: 模型路径
            version: 模型版本

        Returns:
            加载是否成功

        """
        try:
            self.ml_model.load_model(model_path)
            actual_count = getattr(getattr(self.ml_model, "scaler", None), "n_features_in_", None)
            actual_names = list(getattr(self.ml_model, "feature_names", []) or [])
            loaded_profile = infer_market_env_feature_profile(
                feature_names=actual_names,
                feature_count=(int(actual_count) if actual_count is not None else None),
            )
            if loaded_profile is None:
                raise ValueError(
                    "legacy_market_env_model_profile_not_supported:"
                    f" feature_count={actual_count} feature_names={len(actual_names)}"
                )
            expected_feature_names = list(get_market_env_model_feature_names(profile=loaded_profile))
            expected_count = int(len(expected_feature_names))
            if actual_count is not None and int(actual_count) != expected_count:
                raise ValueError(
                    f"legacy_market_env_model_profile_not_supported: expected_features={expected_count} got={actual_count}"
                )
            if not actual_names:
                self.ml_model.feature_names = list(expected_feature_names)
            elif list(actual_names) != expected_feature_names:
                raise ValueError(
                    "legacy_market_env_model_feature_names_not_supported:"
                    f" expected={expected_feature_names} got={actual_names}"
                )
            resolved_version = str(version or "").strip()
            if resolved_version:
                self.config.model_version = str(resolved_version)
            self.config.model_feature_profile = str(loaded_profile)
            self._is_model_loaded = True
            logger.info("模型已从 %s 加载", model_path)
            return True
        except _RECOVERABLE_MODEL_PERSISTENCE_EXCEPTIONS as e:
            logger.error("模型加载失败: %s", e)
            return False

    def get_model_info(self) -> dict[str, object]:
        """获取模型信息"""
        info: dict[str, object] = {
            "service_version": self.config.model_version,
            "is_model_loaded": self._is_model_loaded,
            "last_training_time": (
                self._last_training_time.isoformat() if self._last_training_time else None
            ),
            "cache_enabled": self.config.enable_cache,
            "fallback_enabled": self.config.enable_fallback,
        }

        if self._is_model_loaded:
            model_info = self.ml_model.get_model_info()
            info.update(model_info)

        return info

    def partition_data_by_environment(
        self, data: pd.DataFrame
    ) -> dict[ShareMarketEnvironment, pd.DataFrame]:
        """按环境分区数据
        将历史数据按照不同的市场环境进行分区，为环境特定的模型训练提供数据基础。
        Args:
            data: 历史价格数据DataFrame

        Returns:
            Dict[MarketEnvironment, pd.DataFrame]: 按环境类型分区的数据字典
        """
        if data.empty:
            return {}

        partitions = {}
        window = 20  # 默认窗口
        # 滑动窗口分析，为每个时间点识别环
        environments = []

        for i in range(window, len(data)):
            window_data = data.iloc[i - window : i + 1]
            env = self.identify_market_environment(window_data, window)
            environments.append((data.index[i], env))

        # 按环境类型分组数
        for env_type in ShareMarketEnvironment:
            env_indices = [idx for idx, env in environments if env == env_type]
            if env_indices:
                partitions[env_type] = data.loc[env_indices]
            else:
                partitions[env_type] = pd.DataFrame()

        # 记录分区统计信息
        partition_stats = {env.value: len(df) for env, df in partitions.items()}
        logger.info("数据分区完成，各环境数据量: %s", partition_stats)

        return partitions


    def identify_market_environment(
        self, data: pd.DataFrame, window: int = 20
    ) -> ShareMarketEnvironment:
        """识别市场环境

        基于价格数据和技术指标识别当前市场环境类型
        Args:
            data: 包含OHLCV数据的DataFrame，必须包含'close'列
            window: 分析窗口期，如果为None则使用配置中的默认
        Returns:
            MarketEnvironment: 识别出的市场环境类型

        Raises:
            ValueError: 当数据格式不正确或缺少必要列
        """
        if data.empty:
            raise ValueError("输入数据不能为空")

        if "close" not in data.columns:
            raise ValueError("数据必须包含'close'列")

        if window is None:
            window = 20

        if len(data) < window:
            logger.warning("数据长度(%s)小于分析窗口(%s)，使用全部数据", len(data), window)
            window = len(data)

        try:
            # 提取环境特征
            features = self.get_environment_features(data, window)

            # 基于特征判断环境类型
            environment = self._classify_environment(features)

            logger.info("识别市场环境: %s, 特征: %s", environment.value, features)
            return environment

        except _RECOVERABLE_DISPLAY_ONLY_EXCEPTIONS as e:
            logger.error("市场环境识别失败: %s", e)
            # 返回默认环境类型
            return ShareMarketEnvironment.NEUTRAL

    def _classify_environment(self, features: dict[str, float]) -> ShareMarketEnvironment:
        """基于特征分类环境类型

        Args:
            features: 环境特征字典

        Returns:
            MarketEnvironment: 分类结果
        """
        trend_return = features.get("trend_return", 0.0)
        volatility = features.get("volatility", 0.0)

        # 优先判断波动率环
        if volatility > 0.02:
            return ShareMarketEnvironment.HIGH_VOLATILITY
        elif volatility < 0.005:
            return ShareMarketEnvironment.LOW_VOLATILITY

        # 其次判断趋势环境
        if trend_return > 0.05:
            return ShareMarketEnvironment.BULL_MARKET
        elif trend_return < -0.05:
            return ShareMarketEnvironment.BEAR_MARKET
        else:
            return ShareMarketEnvironment.NEUTRAL

    def is_model_trained(self) -> bool:
        """检查模型是否已训练"""
        return self._is_model_loaded and self.ml_model.is_trained

    # 私有方法

    def _try_load_existing_model(self) -> None:
        """尝试加载已有模型"""
        try:
            # 优先：从正式 active pointer 加载，避免“仓库里最新模型文件”误切主链。
            try:
                from zservices.market_env.daily_facts_runtime import (
                    resolve_active_market_env_model_context,
                )

                current = resolve_active_market_env_model_context()
                if str(current.get("status") or "") == "ready":
                    p = Path(str(current.get("model_path") or ""))
                    if p.exists():
                        version_id = str(current.get("model_version_id") or "").strip() or None
                        self.load_model(str(p), version=version_id)
                        logger.info(
                            "MarketEnvJudgeService 已加载 formal active 模型 [version_id=%s, source=%s]",
                            version_id,
                            current.get("source"),
                        )
                        return
            except _RECOVERABLE_DISPLAY_ONLY_EXCEPTIONS as e:  # pragma: no cover - 防御性兜底
                logger.debug("registry model load skipped: %s", e)

            model_path = self._get_model_path()
            if model_path.exists():
                self.load_model(str(model_path))
                logger.info("MarketEnvJudgeService 初始化完成")
        except _RECOVERABLE_DISPLAY_ONLY_EXCEPTIONS as e:
            logger.warning("加载已有模型失败: %s", e)

    def _get_model_path(self) -> Path:
        """获取模型保存路径"""
        model_dir = Path(self.config.model_save_dir)
        model_dir.mkdir(parents=True, exist_ok=True)
        return model_dir / f"market_env_model_{self.config.model_version}.pkl"

    def _generate_cache_key(self, input_contract: MarketEnvJudgeInputContract) -> str:
        """生成缓存键"""
        # 简化实现，使用数据的哈希值
        key_parts = [
            str(hash(tuple(input_contract.index_data.iloc[-1]))),
        ]

        if input_contract.sector_daily_data is not None and not input_contract.sector_daily_data.empty:
            key_parts.append(str(hash(tuple(input_contract.sector_daily_data.iloc[-1]))))

        return "_".join(key_parts)

    def _predict_with_model(self, features: MarketStateFeatures) -> _MarketEnvPredictionResult:
        """使用模型进行预测"""
        start_time = datetime.now()

        # 准备特征数组
        feature_array = self._features_to_array(features)

        # 模型预测
        cluster_labels, transformer_probs = self.ml_model.predict(feature_array)

        # 解析结果
        environment = self._map_cluster_to_environment(cluster_labels[-1])
        # 构建概率分布
        probability_distribution = self._build_probability_distribution(transformer_probs[-1])
        axis_probabilities: dict[str, float] = {
            str(getattr(env, "value", env)): probability
            for env, probability in probability_distribution.items()
        }
        axis_read = build_market_env_axis_probability_read(axis_probabilities)
        legacy_cross_axis_confidence = float(np.max(transformer_probs[-1]))
        confidence_raw = axis_read.get("probability_combined_confidence")
        confidence = (
            float(confidence_raw)
            if isinstance(confidence_raw, (str, int, float))
            else 0.0
        )

        # 分析波动性和趋势
        volatility_state = self._analyze_volatility_state(features)
        trend_direction, trend_strength = self._analyze_trend(features)

        processing_time = (datetime.now() - start_time).total_seconds() * 1000

        return {
            "environment": environment,
            "confidence": confidence,
            "confidence_semantics": "direction_volatility_axis_combined",
            "legacy_cross_axis_confidence": legacy_cross_axis_confidence,
            "probability_distribution": probability_distribution,
            "volatility_state": volatility_state,
            "trend_direction": trend_direction,
            "trend_strength": trend_strength,
            "features": self._features_to_dict(features),
            "processing_time_ms": processing_time,
        }



    def _calculate_performance_expectation(
        self,
        trader_type: MarketEnvTraderStyle,
        market_state: MarketEnvJudgeOutputContract,
        adaptation_score: float,
    ) -> float:
        """计算预期表现"""

        # 基础预期表现
        base_performance = (adaptation_score - 0.5) * 2  # 转换到[-1, 1]范围

        # 根据趋势强度调整
        trend_adjustment = market_state.trend_strength * 0.3
        if trader_type == MarketEnvTraderStyle.CONTRARIAN:
            trend_adjustment *= -1

        final_performance = base_performance + trend_adjustment

        return max(-1.0, min(1.0, final_performance))

    def _assess_risk_level(self, market_state: MarketEnvJudgeOutputContract) -> str:
        """评估风险等级"""

        risk_score = 0.0

        # 波动性风险
        if market_state.volatility_state == VolatilityState.HIGH:
            risk_score += 0.4
        elif market_state.volatility_state == VolatilityState.LOW:
            risk_score += 0.1
        else:
            risk_score += 0.2

        # 置信度风险（置信度低则风险高）
        risk_score += (1 - market_state.confidence) * 0.3

        # 趋势强度风险
        risk_score += abs(market_state.trend_strength) * 0.3

        if risk_score < 0.3:
            return "low"
        elif risk_score < 0.7:
            return "medium"
        else:
            return "high"

    def _recommend_position_size(
        self,
        trader_type: MarketEnvTraderStyle,
        market_state: MarketEnvJudgeOutputContract,
        adaptation_score: float,
    ) -> float:
        """建议仓位大小"""

        # 基础仓位
        base_position = adaptation_score * 0.8  # 最大80%仓位

        # 根据置信度调整
        confidence_adjustment = market_state.confidence * 0.2

        # 根据波动性调整
        volatility_adjustment = 0.0
        if market_state.volatility_state == VolatilityState.HIGH:
            volatility_adjustment = -0.2
        elif market_state.volatility_state == VolatilityState.LOW:
            volatility_adjustment = 0.1

        final_position = base_position + confidence_adjustment + volatility_adjustment

        return max(0.1, min(1.0, final_position))

    # NOTE(SSOT): legacy “概念热度”逻辑已迁移到 zservices.market_env.data_adapters.SectorHeatAnalyzer。

    def _convert_features_for_model(self, features: UnifiedMarketFeatures) -> MarketStateFeatures:
        """将统一特征转换为模型特征"""
        # 简化的转换实现
        model_features = MarketStateFeatures()

        # 复制技术指标
        if hasattr(features, "technical_indicators") and features.technical_indicators:
            model_features.rsi = features.technical_indicators.get("rsi")
            model_features.macd = features.technical_indicators.get("macd")
            if model_features.macd is None:
                model_features.macd = features.technical_indicators.get("macd_line")
            model_features.bollinger_position = features.technical_indicators.get("bollinger_position")
            if model_features.bollinger_position is None:
                model_features.bollinger_position = features.technical_indicators.get("ma_divergence")
            model_features.ma20_ma60_cross = features.technical_indicators.get("ma20_ma60_cross")
            model_features.ma60_slope_20d = features.technical_indicators.get("ma60_slope_20d")
            model_features.drawdown_from_60d_high = features.technical_indicators.get(
                "drawdown_from_60d_high"
            )
            model_features.rally_from_60d_low = features.technical_indicators.get("rally_from_60d_low")
            model_features.rsi_5d_change = features.technical_indicators.get("rsi_5d_change")
            model_features.ma20_ma60_persistence_days = features.technical_indicators.get(
                "ma20_ma60_persistence_days"
            )
            model_features.ma20_ma60_cross_recency = features.technical_indicators.get(
                "ma20_ma60_cross_recency"
            )

        # 复制波动率指标
        if hasattr(features, "volatility_metrics") and features.volatility_metrics:
            model_features.historical_volatility = features.volatility_metrics.get(
                "historical_volatility"
            )
            model_features.parkinson_volatility = features.volatility_metrics.get(
                "parkinson_volatility"
            )
            model_features.realized_volatility = features.volatility_metrics.get(
                "realized_volatility"
            )
            model_features.volatility_ratio = features.volatility_metrics.get("volatility_ratio")
            model_features.volatility_trend = features.volatility_metrics.get("volatility_trend")
            model_features.volatility_percentile = features.volatility_metrics.get(
                "volatility_percentile"
            )

        # 复制成交量指标
        if hasattr(features, "volume_metrics") and features.volume_metrics:
            model_features.volume_ratio = features.volume_metrics.get("volume_ratio")
            volume_trend_value = features.volume_metrics.get("volume_trend")
            model_features.volume_trend = (
                float(volume_trend_value) if volume_trend_value is not None else None
            )
            model_features.price_volume_correlation = features.volume_metrics.get(
                "price_volume_correlation"
            )

        return model_features

    def _get_default_output(self, timestamp: datetime) -> _MarketEnvDefaultOutput:
        """获取默认输出"""
        neutral_env = ShareMarketEnvironment.NEUTRAL
        probability_distribution = self._normalize_probability_distribution(
            {neutral_env: 1.0}, preferred_env=neutral_env
        )
        return {
            "environment": neutral_env,
            "confidence": 0.5,
            "probability_distribution": probability_distribution,
            "volatility_state": VolatilityState.MEDIUM,
            "trend_direction": TrendDirection.SIDEWAYS,
            "trend_strength": 0.0,
            "timestamp": timestamp,
        }

    def _features_to_array(self, features: MarketStateFeatures) -> np.ndarray:
        """将特征转换为数组"""
        from zservices.market_env.model_feature_contract import market_state_features_to_vector

        return market_state_features_to_vector(
            features,
            profile=str(self.config.model_feature_profile or MARKET_ENV_ACTIVE_FEATURE_PROFILE),
        )

    def _map_cluster_to_environment(self, cluster_label: int) -> ShareMarketEnvironment:
        """将聚类标签映射到市场环境"""
        # 优先使用模型内置的可解释 mapping（由训练 runtime 落盘写入）
        try:
            mapping = getattr(self.ml_model, "label_mapping", None)
            if isinstance(mapping, dict) and cluster_label in mapping:
                env = mapping.get(cluster_label)
                if isinstance(env, ShareMarketEnvironment):
                    return env
        except (AttributeError, TypeError, ValueError):
            pass

        # 回退：历史硬编码映射（迁移期兜底）
        mapping = {
            0: ShareMarketEnvironment.NEUTRAL,
            1: ShareMarketEnvironment.TREND_UP,
            2: ShareMarketEnvironment.TREND_DOWN,
            3: ShareMarketEnvironment.HIGH_VOLATILITY,
            4: ShareMarketEnvironment.LOW_VOLATILITY,
        }
        return mapping.get(cluster_label, ShareMarketEnvironment.NEUTRAL)

    def _build_probability_distribution(
        self, probabilities: np.ndarray
    ) -> dict[ShareMarketEnvironment, float]:
        """构建概率分布"""
        probs = np.asarray(probabilities, dtype=float).reshape(-1)
        if probs.size == 0:
            return self._normalize_probability_distribution(
                {ShareMarketEnvironment.NEUTRAL: 1.0},
                preferred_env=ShareMarketEnvironment.NEUTRAL,
            )

        # transformer_probs 是“cluster 概率”，需要按 label_mapping 聚合为“environment 概率”
        env_probs: dict[ShareMarketEnvironment, float] = {}
        for cluster_id, p in enumerate(probs.tolist()):
            env = self._map_cluster_to_environment(int(cluster_id))
            if not np.isfinite(p):
                continue
            env_probs[env] = float(env_probs.get(env, 0.0) + float(p))

        return self._normalize_probability_distribution(
            env_probs,
            preferred_env=ShareMarketEnvironment.NEUTRAL,
        )

    def _analyze_volatility_state(self, features: MarketStateFeatures) -> VolatilityState:
        """分析波动性状态"""
        # 简化的实现
        if hasattr(features, "parkinson_volatility"):
            vol = features.parkinson_volatility or 0.0
            if vol > 0.3:
                return VolatilityState.HIGH
            elif vol < 0.1:
                return VolatilityState.LOW
        return VolatilityState.MEDIUM

    def _fallback_prediction(self, features: MarketStateFeatures) -> dict[str, object]:
        """兼容旧内部测试/调用面的规则回退预测。"""
        trend_direction, trend_strength = self._analyze_trend(features)
        volatility_state = self._analyze_volatility_state(features)
        environment = ShareMarketEnvironment.NEUTRAL
        if trend_direction == TrendDirection.UPWARD:
            environment = ShareMarketEnvironment.TREND_UP
        elif trend_direction == TrendDirection.DOWNWARD:
            environment = ShareMarketEnvironment.TREND_DOWN
        elif volatility_state == VolatilityState.HIGH:
            environment = ShareMarketEnvironment.HIGH_VOLATILITY
        elif volatility_state == VolatilityState.LOW:
            environment = ShareMarketEnvironment.LOW_VOLATILITY
        return {
            "environment": environment,
            "confidence": 0.5,
            "confidence_semantics": "legacy_rule_fallback",
            "legacy_cross_axis_confidence": 0.5,
            "probability_distribution": self._normalize_probability_distribution(
                {environment: 1.0},
                preferred_env=environment,
            ),
            "volatility_state": volatility_state,
            "trend_direction": trend_direction,
            "trend_strength": float(trend_strength),
            "features": self._features_to_dict(features),
            "processing_time_ms": 0.0,
        }

    def _analyze_trend(self, features: MarketStateFeatures) -> tuple[TrendDirection, float]:
        """分析趋势"""
        components: list[float] = []

        rsi = float(features.rsi or 50.0)
        components.append(float(np.clip((rsi - 50.0) / 25.0, -1.0, 1.0)))

        macd = float(features.macd or 0.0)
        components.append(float(np.tanh(macd * 4.0)))

        bollinger_position = float(features.bollinger_position or 0.0)
        components.append(float(np.tanh(bollinger_position * 4.0)))

        volume_trend = float(features.volume_trend or 0.0)
        components.append(float(np.tanh(volume_trend * 2.0)) * 0.5)

        score = float(sum(components) / max(len(components), 1))
        trend_strength = float(min(abs(score), 1.0))
        if score >= 0.15:
            return TrendDirection.UPWARD, trend_strength
        if score <= -0.15:
            return TrendDirection.DOWNWARD, trend_strength
        return TrendDirection.SIDEWAYS, trend_strength * 0.5

    def _features_to_dict(self, features: MarketStateFeatures) -> dict[str, object]:
        """将特征转换为字典"""
        result: dict[str, object] = {}
        for attr in dir(features):
            if not attr.startswith("_"):
                value = getattr(features, attr)
                if not callable(value):
                    result[attr] = value
        return result


class MarketEnvJudgeFactory:
    """创建显式版本化的 MarketEnvJudge transient 实例。"""

    def create_market_env_judge(
        self,
        config: Mapping[str, object] | None = None,
        news_loader: object | None = None,
        entity_extractor: object | None = None,
        ) -> MarketEnvJudgeService:
        """创建不共享模型、配置或预测缓存的服务实例。"""
        values = config or {}
        defaults = ServiceConfig()
        feature_config = values.get("feature_config")
        model_config = values.get("model_config")
        feature_cache_config = values.get("feature_cache_config")
        _ = news_loader, entity_extractor
        return MarketEnvJudgeService(
            config=ServiceConfig(
                model_save_dir=str(values.get("model_save_dir", defaults.model_save_dir)),
                model_version=str(values.get("model_version", defaults.model_version)),
                auto_retrain_threshold=self._float_or_default(
                    values.get("auto_retrain_threshold"), defaults.auto_retrain_threshold
                ),
                feature_config=(
                    feature_config if isinstance(feature_config, FeatureConfig) else defaults.feature_config
                ),
                model_config=model_config if isinstance(model_config, ModelConfig) else defaults.model_config,
                use_unified_features=self._bool_or_default(
                    values.get("use_unified_features"), defaults.use_unified_features
                ),
                feature_cache_config=(
                    feature_cache_config
                    if isinstance(feature_cache_config, FeatureCacheConfig)
                    else defaults.feature_cache_config
                ),
                model_feature_profile=str(
                    values.get("model_feature_profile", defaults.model_feature_profile)
                ),
                enable_cache=self._bool_or_default(
                    values.get("enable_cache"), defaults.enable_cache
                ),
                cache_ttl_minutes=self._int_or_default(
                    values.get("cache_ttl_minutes"), defaults.cache_ttl_minutes
                ),
                auto_load_existing_model=False,
                enable_fallback=self._bool_or_default(
                    values.get("enable_fallback"), defaults.enable_fallback
                ),
                fallback_confidence_threshold=self._float_or_default(
                    values.get("fallback_confidence_threshold"), defaults.fallback_confidence_threshold
                ),
                log_predictions=self._bool_or_default(
                    values.get("log_predictions"), defaults.log_predictions
                ),
                log_features=self._bool_or_default(
                    values.get("log_features"), defaults.log_features
                ),
            )
        )

    @staticmethod
    def _bool_or_default(value: object, default: bool) -> bool:
        return value if isinstance(value, bool) else default

    @staticmethod
    def _int_or_default(value: object, default: int) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) else default

    @staticmethod
    def _float_or_default(value: object, default: float) -> float:
        return float(value) if isinstance(value, int | float) else default
