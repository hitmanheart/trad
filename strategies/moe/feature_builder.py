#!/usr/bin/env python3
"""Feature Builder - 特征构建器

为MoE系统提供统一的特征工程接口
整合技术指标、基本面特征、市场环境特征
支持特征缓存、增量更新和特征重要性分析
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd
import torch

from config.unified_config_v2 import get_moe_detailed_config
from share.utils.daily_basic_fundamental_service import LocalDailyBasicFundamentalService
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class FeatureType(Enum):
    """特征类型"""

    TECHNICAL = "technical"  # 技术指标
    FUNDAMENTAL = "fundamental"  # 基本面
    MARKET_ENV = "market_env"  # 市场环境
    SENTIMENT = "sentiment"  # 情绪指标
    VOLUME = "volume"  # 成交量
    VOLATILITY = "volatility"  # 波动率
    MOMENTUM = "momentum"  # 动量
    MEAN_REVERSION = "mean_reversion"  # 均值回归


@dataclass
class FeatureMetadata:
    """特征元数据"""

    name: str  # 特征名称
    feature_type: FeatureType  # 特征类型
    description: str  # 特征描述
    data_type: str  # 数据类型
    valid_range: tuple[float, float]  # 有效范围
    missing_value_strategy: str  # 缺失值处理策略
    normalization_method: str  # 归一化方法
    importance_score: float = 0.0  # 重要性评分
    last_updated: datetime = field(default_factory=datetime.now)

    # 统计信息
    mean: float | None = None
    std: float | None = None
    min_val: float | None = None
    max_val: float | None = None

    # 审计信息
    created_by: str = "feature_builder"
    version: str = "1.0"

    @property
    def statistics(self) -> dict[str, float]:
        """获取统计信息"""
        return {
            "mean": self.mean or 0.0,
            "std": self.std or 0.0,
            "min": self.min_val or 0.0,
            "max": self.max_val or 0.0,
        }

    def is_valid_value(self, value: float) -> bool:
        """检查值是否在有效范围内"""
        min_val, max_val = self.valid_range
        return min_val <= value <= max_val

    def update_statistics(self, values: np.ndarray) -> None:
        """更新统计信息"""
        if len(values) > 0:
            self.mean = float(np.mean(values))
            self.std = float(np.std(values))
            self.min_val = float(np.min(values))
            self.max_val = float(np.max(values))
            self.last_updated = datetime.now()


@dataclass
class FeatureSet:
    """特征集合"""

    features: dict[str, Any]  # 特征值
    metadata: dict[str, FeatureMetadata]  # 特征元数据
    timestamp: datetime  # 时间戳
    trace_id: str  # 审计追踪ID

    # 质量指标
    completeness_score: float = 1.0  # 完整性评分
    quality_score: float = 1.0  # 质量评分

    # 缓存信息
    cache_key: str = ""  # 缓存键
    cache_hit: bool = False  # 是否命中缓存

    # 调试信息
    debug_info: dict[str, Any] = field(default_factory=dict)

    def calculate_quality_metrics(self) -> dict[str, float]:
        """计算质量指标"""
        return {
            "completeness": self.completeness_score,
            "consistency": 1.0,  # 简化实现
            "validity": 1.0,  # 简化实现
        }

    def get_cache_key(self) -> str:
        """获取缓存键"""
        if not self.cache_key:
            # 生成基于特征和时间戳的缓存键
            feature_hash = hash(str(sorted(self.features.keys())))
            time_hash = hash(self.timestamp.isoformat())
            self.cache_key = f"feature_set_{feature_hash}_{time_hash}"
        return self.cache_key

    def is_cache_valid(self, max_age_minutes: int = 30) -> bool:
        """检查缓存是否有效"""
        if not self.cache_hit:
            return False

        # 检查缓存是否过期
        age = datetime.now() - self.timestamp
        return age.total_seconds() / 60 <= max_age_minutes


class FeatureBuilder:
    """特征构建器

    为MoE系统提供统一的特征工程接口
    支持多种特征类型的计算、缓存和管理
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        config_manager: Any | None = None,
        **_kwargs: Any,
    ):
        """初始化特征构建器

        Args:
            config: 可选的配置字典
            config_manager: 统一配置管理器（兼容旧接口）

        """
        self.config_manager = config_manager

        # 从配置管理器兜底获取配置（兼容测试传入 config_manager）
        config_from_manager: dict[str, Any] = {}
        if config_manager is not None:
            get_cfg = getattr(config_manager, "get_config", None)
            if callable(get_cfg):
                try:
                    # SSOT: config/config.json -> moe_detailed.feature_engineering
                    manager_config = get_cfg("moe_detailed.feature_engineering", {})
                except TypeError:
                    manager_config = get_cfg()
                if isinstance(manager_config, dict):
                    cache_enabled = manager_config.get("cache_enabled", True)
                    ttl_hours = manager_config.get("cache_ttl_hours")
                    if isinstance(ttl_hours, (int, float)):
                        ttl_seconds = int(float(ttl_hours) * 3600)
                        config_from_manager["cache_ttl"] = ttl_seconds if cache_enabled else 0
                    elif cache_enabled is False:
                        config_from_manager["cache_ttl"] = 0

                    fg = manager_config.get("feature_groups")
                    if isinstance(fg, dict):
                        config_from_manager["feature_groups"] = fg
                    norm = manager_config.get("normalization")
                    if isinstance(norm, dict):
                        config_from_manager["normalization"] = norm

            elif isinstance(config_manager, dict):
                moe_detailed = config_manager.get_config("moe_detailed", {})
                fe = moe_detailed.get("feature_engineering", {}) if isinstance(moe_detailed, dict) else {}
                if isinstance(fe, dict):
                    cache_enabled = fe.get("cache_enabled", True)
                    ttl_hours = fe.get("cache_ttl_hours")
                    if isinstance(ttl_hours, (int, float)):
                        ttl_seconds = int(float(ttl_hours) * 3600)
                        config_from_manager["cache_ttl"] = ttl_seconds if cache_enabled else 0
                    elif cache_enabled is False:
                        config_from_manager["cache_ttl"] = 0

                    fg = fe.get("feature_groups")
                    if isinstance(fg, dict):
                        config_from_manager["feature_groups"] = fg
                    norm = fe.get("normalization")
                    if isinstance(norm, dict):
                        config_from_manager["normalization"] = norm

        self.config = {**config_from_manager, **(config or {})}

        # 加载配置
        self._load_feature_config()

        # 特征缓存
        self.feature_cache: dict[str, FeatureSet] = {}
        self.cache_ttl = self.config.get("cache_ttl", 300)  # 5分钟
        self.max_cache_size = self.config.get("max_cache_size", 1000)

        # 特征元数据注册表
        self.feature_registry: dict[str, FeatureMetadata] = {}

        # 特征计算配置
        self.enable_technical = self.config.get("enable_technical", True)
        self.enable_fundamental = self.config.get("enable_fundamental", True)
        self.enable_market_env = self.config.get("enable_market_env", True)
        self.enable_sentiment = self.config.get("enable_sentiment", False)

        # 性能配置
        self.parallel_computation = self.config.get("parallel_computation", False)
        self.batch_size = self.config.get("batch_size", 100)

        # 初始化特征注册表
        self._register_default_features()

        # 初始化基本面服务（历史研究链兼容：统一复用本地 daily_basic 共享口径）
        self.fundamental_analyzer = None
        self.fundamental_service: LocalDailyBasicFundamentalService | None = None
        if self.enable_fundamental:
            try:
                fundamental_config = self.config.get("fundamental_config", {})
                root_dir = None
                if isinstance(fundamental_config, dict):
                    root_dir = (
                        fundamental_config.get("daily_basic_root_dir")
                        or fundamental_config.get("root_dir")
                    )
                self.fundamental_service = LocalDailyBasicFundamentalService(root_dir=root_dir)
                logger.info("本地 daily_basic 基本面服务初始化成功")
            except Exception as e:
                logger.warning(f"本地 daily_basic 基本面服务初始化失败: {e}，将跳过基本面特征")
                self.fundamental_service = None

        # 初始化情绪特征缓存相关组件
        self._sentiment_cache: dict[str, dict] = {}
        self._news_analyzer: Any | None = None
        self._cache_lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="sentiment")

        logger.info(
            f"特征构建器初始化完成: 缓存TTL={self.cache_ttl}s, 最大缓存={self.max_cache_size}",
        )

    def _load_feature_config(self):
        """加载特征配置"""
        try:
            # 从统一配置加载
            detailed_config = get_moe_detailed_config()

            fe = detailed_config.get("feature_engineering") if isinstance(detailed_config, dict) else None
            if isinstance(fe, dict):
                cache_enabled = fe.get("cache_enabled", True)
                ttl_hours = fe.get("cache_ttl_hours")
                if isinstance(ttl_hours, (int, float)):
                    ttl_seconds = int(float(ttl_hours) * 3600)
                    self.config["cache_ttl"] = ttl_seconds if cache_enabled else 0
                elif cache_enabled is False:
                    self.config["cache_ttl"] = 0

                fg = fe.get("feature_groups")
                if isinstance(fg, dict):
                    self.config["feature_groups"] = fg
                norm = fe.get("normalization")
                if isinstance(norm, dict):
                    self.config["normalization"] = norm

            elif detailed_config and "feature_builder" in detailed_config:
                feature_config = detailed_config["feature_builder"]
                if isinstance(feature_config, dict):
                    self.config.update(feature_config)

        except Exception as e:
            logger.warning(f"加载特征配置失败，使用默认配置: {e}")

    def _register_default_features(self):
        """注册默认特征"""
        # 技术指标特征
        technical_features = [
            ("rsi_14", "14日RSI", (0, 100), "技术分析中的相对强弱指数"),
            ("macd_signal", "MACD信号", (-1, 1), "MACD与信号线的关系"),
            ("bb_position", "布林带位置", (0, 1), "价格在布林带中的相对位置"),
            ("sma_ratio_20", "20日均线比率", (0.5, 2.0), "当前价格与20日均线的比率"),
            ("volume_ratio", "成交量比率", (0, 10), "当前成交量与平均成交量的比率"),
            ("atr_normalized", "标准化ATR", (0, 1), "标准化的平均真实波幅"),
        ]

        for name, _desc, valid_range, description in technical_features:
            self.feature_registry[name] = FeatureMetadata(
                name=name,
                feature_type=FeatureType.TECHNICAL,
                description=description,
                data_type="float",
                valid_range=valid_range,
                missing_value_strategy="interpolate",
                normalization_method="minmax",
            )

        # 基本面特征
        fundamental_features = [
            ("pe_ratio", "市盈率", (0, 100), "价格收益比"),
            ("pb_ratio", "市净率", (0, 20), "价格净值比"),
            ("roe", "净资产收益率", (-1, 1), "净资产收益率"),
            ("debt_ratio", "负债率", (0, 1), "总负债与总资产的比率"),
            ("revenue_growth", "营收增长率", (-1, 5), "营业收入同比增长率"),
            ("profit_margin", "净利润率", (-1, 1), "净利润与营业收入的比率"),
        ]

        for name, _desc, valid_range, description in fundamental_features:
            self.feature_registry[name] = FeatureMetadata(
                name=name,
                feature_type=FeatureType.FUNDAMENTAL,
                description=description,
                data_type="float",
                valid_range=valid_range,
                missing_value_strategy="median",
                normalization_method="zscore",
            )

        # 市场环境特征
        market_env_features = [
            ("market_volatility", "市场波动率", (0, 1), "市场整体波动水平"),
            ("market_trend", "市场趋势", (-1, 1), "市场整体趋势方向"),
            ("sector_momentum", "行业动量", (-1, 1), "所属行业的动量指标"),
            ("market_sentiment", "市场情绪", (-1, 1), "市场整体情绪指标"),
            ("liquidity_score", "流动性评分", (0, 1), "市场流动性评分"),
        ]

        for name, _desc, valid_range, description in market_env_features:
            self.feature_registry[name] = FeatureMetadata(
                name=name,
                feature_type=FeatureType.MARKET_ENV,
                description=description,
                data_type="float",
                valid_range=valid_range,
                missing_value_strategy="forward_fill",
                normalization_method="robust",
            )

    def build_features(
        self,
        market_data: pd.DataFrame | list[str] | tuple[str, ...],
        stock_code: str | pd.DataFrame | None = None,
        market_env: dict[str, Any] | None = None,
        trace_id: str | None = None,
        use_cache: bool = True,
    ) -> FeatureSet:
        """构建特征集合

        Args:
            market_data: 市场数据，兼容批量股票列表 + DataFrame 的调用方式
            stock_code: 股票代码或批量模式下的市场数据 DataFrame
            market_env: 市场环境
            trace_id: 审计追踪ID
            use_cache: 是否使用缓存

        Returns:
            特征集合

        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        # 兼容测试/旧接口：允许直接传入股票列表 + 全量 DataFrame
        if isinstance(market_data, (list, tuple)) and isinstance(stock_code, pd.DataFrame):
            return self._build_batch_tensor_features(
                stock_codes=list(market_data),
                market_data=stock_code,
                trace_id=trace_id,
            )

        # 生成缓存键
        cache_key = self._generate_cache_key(market_data, stock_code, market_env)

        # 检查缓存
        if use_cache and cache_key in self.feature_cache:
            cached_features = self.feature_cache[cache_key]
            if self._is_cache_valid(cached_features):
                cached_features.cache_hit = True
                cached_features.trace_id = trace_id
                logger.debug(f"特征缓存命中: {cache_key}")
                return cached_features

        try:
            # 构建特征
            if not isinstance(market_data, pd.DataFrame) or not isinstance(stock_code, str):
                raise ValueError(
                    "build_features expects market_data: DataFrame and stock_code: str in single-stock mode"
                )

            features: dict[str, Any] = {}
            metadata: dict[str, FeatureMetadata] = {}

            # 技术指标特征
            if self.enable_technical:
                tech_features, tech_metadata = self._build_technical_features(
                    market_data,
                    stock_code,
                )
                features.update(tech_features)
                metadata.update(tech_metadata)

            # 基本面特征
            if self.enable_fundamental:
                fund_features, fund_metadata = self._build_fundamental_features(
                    market_data,
                    stock_code,
                )
                features.update(fund_features)
                metadata.update(fund_metadata)

            # 市场环境特征
            if self.enable_market_env:
                env_features, env_metadata = self._build_market_env_features(
                    market_env or {}, stock_code
                )
                features.update(env_features)
                metadata.update(env_metadata)

            # 情绪特征（可选）
            if self.enable_sentiment:
                sent_features, sent_metadata = self._build_sentiment_features(
                    market_data,
                    stock_code,
                )
                features.update(sent_features)
                metadata.update(sent_metadata)

            # 计算质量指标
            completeness_score = self._calculate_completeness_score(features, metadata)
            quality_score = self._calculate_quality_score(features, metadata)

            # 创建特征集合
            feature_set = FeatureSet(
                features=features,
                metadata=metadata,
                timestamp=datetime.now(),
                trace_id=trace_id,
                completeness_score=completeness_score,
                quality_score=quality_score,
                cache_key=cache_key,
                cache_hit=False,
                debug_info={
                    "stock_code": stock_code,
                    "feature_count": len(features),
                    "enabled_types": [
                        t
                        for t, enabled in [
                            ("technical", self.enable_technical),
                            ("fundamental", self.enable_fundamental),
                            ("market_env", self.enable_market_env),
                            ("sentiment", self.enable_sentiment),
                        ]
                        if enabled
                    ],
                },
            )

            # 缓存特征
            if use_cache:
                self._cache_features(cache_key, feature_set)

            logger.info(
                f"特征构建完成 [trace_id={trace_id}]: "
                f"股票={stock_code}, 特征数={len(features)}, "
                f"完整性={completeness_score:.3f}, 质量={quality_score:.3f}",
            )

            return feature_set

        except Exception as e:
            logger.error(f"特征构建失败 [trace_id={trace_id}]: {e}")
            return self._create_empty_feature_set(trace_id, cache_key, str(e))

    def get_feature_importance_ranking(self, feature_set: FeatureSet) -> list[tuple[str, float]]:
        """给出简单的特征重要性排序（默认按绝对值降序，供调试/可视化使用）。"""
        ranking: list[tuple[str, float]] = []
        for name, value in feature_set.features.items():
            if name == "tensor":
                continue
            try:
                ranking.append((name, abs(float(value))))
            except Exception:
                continue
        ranking.sort(key=lambda x: x[1], reverse=True)
        return ranking

    def _build_technical_features(
        self,
        market_data: pd.DataFrame,
        stock_code: str,
    ) -> tuple[dict[str, Any], dict[str, FeatureMetadata]]:
        """构建技术指标特征"""
        features: dict[str, Any] = {}
        metadata: dict[str, FeatureMetadata] = {}

        try:
            if market_data.empty:
                return features, metadata

            # 确保数据按时间排序
            if "timestamp" in market_data.columns:
                market_data = market_data.sort_values("timestamp")

            # 基础价格数据
            close_prices = (
                market_data["close"].to_numpy(dtype=float)
                if "close" in market_data.columns
                else None
            )
            high_prices = (
                market_data["high"].to_numpy(dtype=float) if "high" in market_data.columns else None
            )
            low_prices = (
                market_data["low"].to_numpy(dtype=float) if "low" in market_data.columns else None
            )
            volumes = (
                market_data["volume"].to_numpy(dtype=float)
                if "volume" in market_data.columns
                else None
            )

            if close_prices is None or len(close_prices) < 2:
                return features, metadata

            # RSI (14日)
            if len(close_prices) >= 14:
                rsi = self._calculate_rsi(close_prices, 14)
                features["rsi_14"] = rsi
                rsi_meta = self.feature_registry.get("rsi_14")
                if rsi_meta is not None:
                    metadata["rsi_14"] = rsi_meta

            # 移动平均线比率
            if len(close_prices) >= 20:
                sma_20 = np.mean(close_prices[-20:])
                current_price = close_prices[-1]
                sma_ratio = current_price / sma_20 if sma_20 > 0 else 1.0
                features["sma_ratio_20"] = sma_ratio
                sma_meta = self.feature_registry.get("sma_ratio_20")
                if sma_meta is not None:
                    metadata["sma_ratio_20"] = sma_meta

            # MACD信号
            if len(close_prices) >= 26:
                macd_signal = self._calculate_macd_signal(close_prices)
                features["macd_signal"] = macd_signal
                macd_meta = self.feature_registry.get("macd_signal")
                if macd_meta is not None:
                    metadata["macd_signal"] = macd_meta

            # 布林带位置
            if len(close_prices) >= 20:
                bb_position = self._calculate_bollinger_position(close_prices, 20)
                features["bb_position"] = bb_position
                bb_meta = self.feature_registry.get("bb_position")
                if bb_meta is not None:
                    metadata["bb_position"] = bb_meta

            # 成交量比率
            if volumes is not None and len(volumes) >= 20:
                avg_volume = np.mean(volumes[-20:])
                current_volume = volumes[-1]
                volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1.0
                features["volume_ratio"] = volume_ratio
                vol_meta = self.feature_registry.get("volume_ratio")
                if vol_meta is not None:
                    metadata["volume_ratio"] = vol_meta

            # 标准化ATR
            if high_prices is not None and low_prices is not None and len(close_prices) >= 14:
                atr = self._calculate_atr(high_prices, low_prices, close_prices, 14)
                current_price = close_prices[-1]
                atr_normalized = atr / current_price if current_price > 0 else 0.0
                features["atr_normalized"] = atr_normalized
                atr_meta = self.feature_registry.get("atr_normalized")
                if atr_meta is not None:
                    metadata["atr_normalized"] = atr_meta

        except Exception as e:
            logger.warning(f"技术指标特征计算失败 [{stock_code}]: {e}")

        return features, metadata

    def _generate_cache_key(
        self,
        market_data: Any,
        stock_code: Any,
        market_env: dict[str, Any] | None,
    ) -> str:
        """生成缓存键，尽量使用输入信息构建稳定签名。"""
        data_sig: object | None = None
        try:
            if isinstance(market_data, pd.DataFrame):
                data_sig = (tuple(market_data.columns), market_data.shape)
            else:
                data_sig = len(market_data) if hasattr(market_data, "__len__") else None
        except Exception:
            data_sig = None

        env_sig = tuple(sorted(market_env.items())) if isinstance(market_env, dict) else market_env
        return str(hash((stock_code, data_sig, env_sig)))

    def _is_cache_valid(self, feature_set: FeatureSet) -> bool:
        """检查缓存是否在 TTL 内有效。"""
        age_seconds = (datetime.now() - feature_set.timestamp).total_seconds()
        return age_seconds <= self.cache_ttl

    def _cache_features(self, cache_key: str, feature_set: FeatureSet) -> None:
        """缓存特征集合，简单 LRU：超过容量时弹出最早键。"""
        with self._cache_lock:
            if len(self.feature_cache) >= self.max_cache_size:
                # 移除最旧的键
                oldest_key = next(iter(self.feature_cache), None)
                if oldest_key is not None:
                    self.feature_cache.pop(oldest_key, None)
            self.feature_cache[cache_key] = feature_set

    def _create_empty_feature_set(
        self,
        trace_id: str,
        cache_key: str,
        error_message: str | None = None,
    ) -> FeatureSet:
        """构建空特征集（失败兜底，保持调用方契约稳定）。"""
        return FeatureSet(
            features={},
            metadata={},
            timestamp=datetime.now(),
            trace_id=trace_id,
            completeness_score=0.0,
            quality_score=0.0,
            cache_key=cache_key,
            cache_hit=False,
            debug_info={"error": error_message or "unknown"},
        )

    def _calculate_completeness_score(
        self,
        features: dict[str, Any],
        metadata: dict[str, FeatureMetadata],
    ) -> float:
        """完整性评分：在已启用的特征池中，实际产出的覆盖率。"""
        enabled_types: set[FeatureType] = set()
        if self.enable_technical:
            enabled_types.add(FeatureType.TECHNICAL)
        if self.enable_fundamental:
            enabled_types.add(FeatureType.FUNDAMENTAL)
        if self.enable_market_env:
            enabled_types.add(FeatureType.MARKET_ENV)
        if self.enable_sentiment:
            enabled_types.add(FeatureType.SENTIMENT)

        expected = [
            k
            for k, m in self.feature_registry.items()
            if m is not None and m.feature_type in enabled_types
        ]
        expected_total = max(1, len(expected))
        produced = len([k for k in expected if k in features])
        score = produced / expected_total
        return float(max(0.0, min(1.0, score)))

    def _calculate_quality_score(
        self,
        features: dict[str, Any],
        metadata: dict[str, FeatureMetadata],
    ) -> float:
        """质量评分：对可校验的数值特征做范围/NaN 检查。"""
        checked = 0
        valid = 0
        for name, meta in metadata.items():
            if meta is None:
                continue
            if name not in features:
                continue
            value = features[name]
            try:
                value_f = float(value)
            except Exception:
                continue
            if not np.isfinite(value_f):
                checked += 1
                continue
            checked += 1
            if meta.is_valid_value(value_f):
                valid += 1
        if checked == 0:
            return 1.0
        return float(max(0.0, min(1.0, valid / checked)))

    @staticmethod
    def _ema(values: np.ndarray, period: int) -> np.ndarray:
        """指数移动平均（最小实现，供技术指标计算使用）。"""
        if period <= 1 or len(values) == 0:
            return values
        alpha = 2.0 / (period + 1.0)
        ema = np.zeros_like(values, dtype=float)
        ema[0] = float(values[0])
        for i in range(1, len(values)):
            ema[i] = alpha * float(values[i]) + (1.0 - alpha) * ema[i - 1]
        return ema

    def _calculate_rsi(self, close_prices: np.ndarray, period: int) -> float:
        """计算 RSI（返回最后一个值）。"""
        if len(close_prices) < period + 1:
            return 50.0
        deltas = np.diff(close_prices.astype(float))
        gains = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)
        avg_gain = float(np.mean(gains[-period:]))
        avg_loss = float(np.mean(losses[-period:]))
        if avg_loss <= 0.0:
            return 100.0
        rs = avg_gain / avg_loss
        rsi = 100.0 - (100.0 / (1.0 + rs))
        return float(max(0.0, min(100.0, rsi)))

    def _calculate_macd_signal(self, close_prices: np.ndarray) -> float:
        """计算 MACD 信号（macd - signal 的最后值）。"""
        values: np.ndarray = close_prices.astype(float)
        if len(values) < 26:
            return 0.0
        ema12 = self._ema(values, 12)
        ema26 = self._ema(values, 26)
        macd = ema12 - ema26
        signal = self._ema(macd, 9)
        return float(macd[-1] - signal[-1])

    def _calculate_bollinger_position(
        self,
        close_prices: np.ndarray,
        window: int,
        num_std: float = 2.0,
    ) -> float:
        """计算布林带位置（0~1）。"""
        values: np.ndarray = close_prices.astype(float)
        if len(values) < window:
            return 0.5
        window_values = values[-window:]
        mean = float(np.mean(window_values))
        std = float(np.std(window_values))
        upper = mean + num_std * std
        lower = mean - num_std * std
        if upper <= lower:
            return 0.5
        pos = (float(values[-1]) - lower) / (upper - lower)
        return float(max(0.0, min(1.0, pos)))

    def _calculate_atr(
        self,
        high_prices: np.ndarray,
        low_prices: np.ndarray,
        close_prices: np.ndarray,
        period: int,
    ) -> float:
        """计算 ATR（返回最后一个值）。"""
        n = min(len(high_prices), len(low_prices), len(close_prices))
        if n < period + 1:
            return 0.0
        high: np.ndarray = high_prices.astype(float)[-n:]
        low: np.ndarray = low_prices.astype(float)[-n:]
        close: np.ndarray = close_prices.astype(float)[-n:]
        prev_close = np.roll(close, 1)
        prev_close[0] = close[0]
        tr = np.maximum(high - low, np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)))
        atr = np.mean(tr[-period:])
        return float(atr)

    def _build_batch_tensor_features(
        self,
        stock_codes: list[str],
        market_data: pd.DataFrame,
        trace_id: str,
    ) -> FeatureSet:
        """兼容批量接口：返回 torch.Tensor 特征矩阵。"""
        # 去重保持顺序
        dedup_codes: list[str] = list(dict.fromkeys(stock_codes))

        feature_vectors: list[list[float]] = []
        feature_dim = 10  # 固定维度，保证门控网络输入可用

        for code in dedup_codes:
            stock_df = (
                market_data[market_data.get("stock_code") == code]
                if hasattr(market_data, "get")
                else market_data[market_data["stock_code"] == code]
            )

            if stock_df.empty:
                feature_vectors.append([0.0] * feature_dim)
                continue

            close_mean = float(stock_df["close"].mean()) if "close" in stock_df else 0.0
            volume_mean = float(stock_df["volume"].mean()) if "volume" in stock_df else 0.0
            high_max = float(stock_df["high"].max()) if "high" in stock_df else 0.0
            low_min = float(stock_df["low"].min()) if "low" in stock_df else 0.0
            pe_avg = float(stock_df["pe_ratio"].mean()) if "pe_ratio" in stock_df else 0.0
            pb_avg = float(stock_df["pb_ratio"].mean()) if "pb_ratio" in stock_df else 0.0
            roe_avg = float(stock_df["roe"].mean()) if "roe" in stock_df else 0.0
            debt_avg = float(stock_df["debt_ratio"].mean()) if "debt_ratio" in stock_df else 0.0
            revenue_growth = (
                float(stock_df["revenue_growth"].mean()) if "revenue_growth" in stock_df else 0.0
            )
            profit_growth = (
                float(stock_df["profit_growth"].mean()) if "profit_growth" in stock_df else 0.0
            )

            feature_vectors.append(
                [
                    close_mean,
                    volume_mean,
                    high_max,
                    low_min,
                    pe_avg,
                    pb_avg,
                    roe_avg,
                    debt_avg,
                    revenue_growth,
                    profit_growth,
                ]
            )

        features_tensor = torch.tensor(feature_vectors, dtype=torch.float32)
        return FeatureSet(
            features={"tensor": features_tensor, "stock_codes": dedup_codes},
            metadata={},
            timestamp=datetime.now(),
            trace_id=trace_id,
            completeness_score=1.0,
            quality_score=1.0,
            cache_key="",
            cache_hit=False,
            debug_info={
                "mode": "batch_tensor",
                "stocks": dedup_codes,
                "feature_dim": feature_dim,
            },
        )

    def _build_fundamental_features(
        self,
        market_data: pd.DataFrame,
        stock_code: str,
    ) -> tuple[dict[str, Any], dict[str, FeatureMetadata]]:
        """构建基本面特征"""
        features = {}
        metadata = {}

        try:
            if self.fundamental_service is not None:
                fundamental_result = self._load_daily_basic_analysis(
                    market_data=market_data,
                    stock_code=stock_code,
                )
                raw_daily_basic = (
                    fundamental_result.get("raw_daily_basic")
                    if isinstance(fundamental_result, dict)
                    and isinstance(fundamental_result.get("raw_daily_basic"), dict)
                    else {}
                )

                pe_ratio = pd.to_numeric(raw_daily_basic.get("pe"), errors="coerce")
                pb_ratio = pd.to_numeric(raw_daily_basic.get("pb"), errors="coerce")

                if pd.notna(pe_ratio):
                    features["pe_ratio"] = float(pe_ratio)
                if pd.notna(pb_ratio):
                    features["pb_ratio"] = float(pb_ratio)

                if features:
                    logger.debug(
                        f"获取到 daily_basic 基本面特征 [{stock_code}]: {list(features.keys())}"
                    )
                else:
                    logger.warning(f"daily_basic 基本面数据为空或缺关键字段 [{stock_code}]")

            else:
                # 本地基本面服务不可用时：禁止使用任何模拟/硬编码数值兜底。
                # 允许缺失（由 completeness_score/quality_score 反映），供上游决定是否丢弃样本。
                logger.warning(f"本地 daily_basic 基本面服务不可用，跳过基本面特征 [{stock_code}]")

            # 应用特征注册表中的有效范围限制和元数据
            for feature_name, value in list(features.items()):
                if feature_name in self.feature_registry:
                    feature_meta = self.feature_registry[feature_name]
                    min_val, max_val = feature_meta.valid_range

                    # 处理异常值
                    if pd.isna(value) or np.isinf(value):
                        # 禁止以“合理默认值”伪造缺失数据：直接丢弃该特征。
                        del features[feature_name]
                        continue

                    # 应用有效范围限制
                    value = np.clip(value, min_val, max_val)
                    features[feature_name] = value
                    metadata[feature_name] = feature_meta
                else:
                    # 未注册的特征，移除
                    del features[feature_name]

        except Exception as e:
            logger.warning(f"基本面特征计算失败 [{stock_code}]: {e}")
            # 禁止用默认值伪造特征：异常时返回空特征集合，由上游决定丢弃/降级。
            features = {}
            metadata = {}

        return features, metadata

    @staticmethod
    def _resolve_feature_trade_date(market_data: pd.DataFrame) -> pd.Timestamp | None:
        if not isinstance(market_data, pd.DataFrame) or market_data.empty:
            return None

        for col in ("timestamp", "trade_date", "date"):
            if col in market_data.columns:
                series = pd.to_datetime(market_data[col], errors="coerce").dropna()
                if not series.empty:
                    return pd.Timestamp(series.iloc[-1])

        try:
            idx = pd.to_datetime(market_data.index, errors="coerce")
        except Exception:
            idx = None
        if idx is not None and len(idx) > 0:
            valid = pd.Series(idx).dropna()
            if not valid.empty:
                return pd.Timestamp(valid.iloc[-1])
        return None

    @staticmethod
    def _build_symbol_candidates(stock_code: str) -> list[str]:
        raw = str(stock_code or "").strip().upper()
        if not raw:
            return []

        base = raw.split(".")[0].strip()
        if not base:
            return []
        code = base.zfill(6)

        preferred_suffix = (
            "BJ" if code.startswith(("4", "8")) else ("SH" if code.startswith(("5", "6", "9")) else "SZ")
        )
        ordered = [raw, code, f"{code}.{preferred_suffix}"]
        for suffix in ("SZ", "SH", "BJ"):
            ordered.append(f"{code}.{suffix}")

        seen: set[str] = set()
        out: list[str] = []
        for candidate in ordered:
            key = str(candidate or "").strip().upper()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(key)
        return out

    def _load_daily_basic_analysis(
        self,
        *,
        market_data: pd.DataFrame,
        stock_code: str,
    ) -> dict[str, Any] | None:
        if self.fundamental_service is None:
            return None

        trade_date = self._resolve_feature_trade_date(market_data)
        if trade_date is None:
            logger.warning(f"无法从行情窗口解析 trade_date，跳过 daily_basic 基本面特征 [{stock_code}]")
            return None

        for candidate_symbol in self._build_symbol_candidates(stock_code):
            result = self.fundamental_service.get_analysis_for_trade_date(
                symbol=candidate_symbol,
                trade_date=trade_date,
            )
            if isinstance(result, dict) and result:
                return result
        return None

    def _build_market_env_features(
        self,
        market_env: dict[str, Any],
        stock_code: str,
    ) -> tuple[dict[str, Any], dict[str, FeatureMetadata]]:
        """构建市场环境特征"""
        features = {}
        metadata: dict[str, FeatureMetadata] = {}

        try:
            # 从市场环境中提取特征

            # 市场波动率
            if "market_volatility" in market_env:
                features["market_volatility"] = market_env["market_volatility"]
                meta = self.feature_registry.get("market_volatility")
                if meta is not None:
                    metadata["market_volatility"] = meta

            # 市场趋势
            if "market_trend" in market_env:
                features["market_trend"] = market_env["market_trend"]
                meta = self.feature_registry.get("market_trend")
                if meta is not None:
                    metadata["market_trend"] = meta

            # 行业动量
            if "sector_momentum" in market_env:
                features["sector_momentum"] = market_env["sector_momentum"]
                meta = self.feature_registry.get("sector_momentum")
                if meta is not None:
                    metadata["sector_momentum"] = meta

            # 市场情绪
            if "market_sentiment" in market_env:
                features["market_sentiment"] = market_env["market_sentiment"]
                meta = self.feature_registry.get("market_sentiment")
                if meta is not None:
                    metadata["market_sentiment"] = meta

            # 流动性评分
            if "liquidity_score" in market_env:
                features["liquidity_score"] = market_env["liquidity_score"]
                meta = self.feature_registry.get("liquidity_score")
                if meta is not None:
                    metadata["liquidity_score"] = meta

            # 如果市场环境中没有这些特征，使用默认值
            default_env_features = {
                "market_volatility": 0.2,
                "market_trend": 0.0,
                "sector_momentum": 0.0,
                "market_sentiment": 0.0,
                "liquidity_score": 0.5,
            }

            for feature_name, default_value in default_env_features.items():
                if feature_name not in features and feature_name in self.feature_registry:
                    features[feature_name] = default_value
                    metadata[feature_name] = self.feature_registry[feature_name]

        except Exception as e:
            logger.warning(f"市场环境特征计算失败 [{stock_code}]: {e}")

        return features, metadata

    def _build_sentiment_features(
        self,
        market_data: pd.DataFrame,
        stock_code: str,
    ) -> tuple[dict[str, Any], dict[str, FeatureMetadata]]:
        """构建情绪特征，集成NewsPolicyAnalyzer"""
        features = {}
        metadata = {}

        try:
            # 获取目标日期
            if not market_data.empty:
                # pandas stubs 对 Index.__getitem__ 的返回类型较保守，取最后一个值时显式转为 numpy 标量，
                # 保持运行时语义不变，同时让 mypy 可推断。
                idx_last: Any = market_data.index.to_numpy()[-1]
                target_date = pd.Timestamp(idx_last)
            else:
                target_date = pd.Timestamp.now()

            # 使用缓存机制获取情绪特征
            sentiment_features = self._get_cached_sentiment_features(target_date, stock_code)

            # 创建特征元数据
            for feature_name, value in sentiment_features.items():
                temp_metadata = FeatureMetadata(
                    name=feature_name,
                    feature_type=FeatureType.SENTIMENT,
                    description=f"情绪指标: {feature_name}",
                    data_type="float",
                    valid_range=(-1, 1) if "sentiment" in feature_name else (0, 1),
                    missing_value_strategy="zero",
                    normalization_method="none",
                )

                features[feature_name] = value
                metadata[feature_name] = temp_metadata

        except Exception as e:
            logger.error(f"情绪特征计算失败 [{stock_code}]: {e}")
            # 使用默认值
            sentiment_features = self._get_default_sentiment_features()
            for feature_name, value in sentiment_features.items():
                temp_metadata = FeatureMetadata(
                    name=feature_name,
                    feature_type=FeatureType.SENTIMENT,
                    description=f"默认情绪指标: {feature_name}",
                    data_type="float",
                    valid_range=(-1, 1) if "sentiment" in feature_name else (0, 1),
                    missing_value_strategy="zero",
                    normalization_method="none",
                )
                features[feature_name] = value
                metadata[feature_name] = temp_metadata

        return features, metadata

    def _get_cached_sentiment_features(
        self,
        target_date: pd.Timestamp,
        stock_code: str,
    ) -> dict[str, float]:
        """获取缓存的情绪特征，优化版本支持LRU和批量处理"""
        cache_key = f"sentiment_{stock_code}_{target_date.strftime('%Y%m%d')}"

        with self._cache_lock:
            # 检查缓存
            if cache_key in self._sentiment_cache:
                cached_data = self._sentiment_cache[cache_key]
                # 检查缓存是否过期
                if (pd.Timestamp.now() - cached_data["timestamp"]).total_seconds() < self.cache_ttl:
                    # 更新访问时间（LRU）
                    cached_data["last_access"] = pd.Timestamp.now()
                    logger.debug(f"使用缓存的情绪特征: {cache_key}")
                    return cached_data["features"]
                # 缓存过期，删除
                del self._sentiment_cache[cache_key]

        # 缓存清理（LRU策略）
        self._cleanup_cache()

        # 重试机制（优化版）
        max_retries = 3
        base_delay = 0.5  # 减少基础延迟

        for attempt in range(max_retries):
            try:
                # 异步获取真实情绪特征
                features = self._build_real_sentiment_features_optimized(target_date, stock_code)

                # 简单数据质量检查
                if features and isinstance(features, dict) and len(features) > 0:
                    # 更新缓存
                    with self._cache_lock:
                        self._sentiment_cache[cache_key] = {
                            "features": features,
                            "timestamp": pd.Timestamp.now(),
                            "last_access": pd.Timestamp.now(),
                            "access_count": 1,
                        }
                    logger.info(f"成功获取并缓存情绪特征: {cache_key}")
                    return features
                logger.warning(f"情绪特征数据质量检查失败，尝试 {attempt + 1}/{max_retries}")

            except Exception as e:
                logger.warning(f"获取情绪特征失败，尝试 {attempt + 1}/{max_retries}: {e}")

            # 指数退避（优化）
            if attempt < max_retries - 1:
                import time

                time.sleep(base_delay * (1.5**attempt))  # 更温和的退避策略

        # 所有重试失败，返回默认值
        logger.error(f"所有重试失败，使用默认情绪特征: {cache_key}")
        return self._get_default_sentiment_features()

    def _cleanup_cache(self):
        """清理过期和最少使用的缓存项（LRU策略）"""
        with self._cache_lock:
            if len(self._sentiment_cache) <= self.max_cache_size:
                return

            # 按最后访问时间排序，删除最旧的项
            sorted_items = sorted(
                self._sentiment_cache.items(),
                key=lambda x: x[1]["last_access"],
            )

            # 删除最旧的20%项目
            items_to_remove = len(sorted_items) // 5
            for i in range(items_to_remove):
                key = sorted_items[i][0]
                del self._sentiment_cache[key]

            logger.debug(f"缓存清理完成，删除了 {items_to_remove} 个项目")

    def _build_real_sentiment_features_optimized(
        self,
        target_date: pd.Timestamp,
        stock_code: str,
    ) -> dict[str, float]:
        """构建真实的情绪特征（优化版本）"""
        # 延迟初始化NewsPolicyAnalyzer（单例模式）
        if not hasattr(self, "_news_analyzer") or self._news_analyzer is None:
            try:
                from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
                from news.entity_relation_extractor import EntityRelationExtractor
                from news.loaders.akshare_news_loader import AkShareNewsLoader

                news_loader = AkShareNewsLoader()
                entity_extractor = EntityRelationExtractor()
                self._news_analyzer = NewsPolicyAnalyzer(
                    news_loader=news_loader,
                    entity_extractor=entity_extractor,
                )
                logger.info("成功初始化NewsPolicyAnalyzer")
            except Exception as init_error:
                logger.error(f"初始化NewsPolicyAnalyzer失败: {init_error}")
                self._news_analyzer = None
                raise init_error

        if not self._news_analyzer:
            raise ValueError("NewsPolicyAnalyzer未正确初始化")

        try:
            # 并行获取数据
            future_impacts = self._executor.submit(
                self._news_analyzer.get_impact_on_date,
                target_date.date(),
            )
            future_signal = self._executor.submit(
                self._news_analyzer.calculate_composite_signal,
                target_date.date(),
            )

            # 等待结果
            impacts = future_impacts.result(timeout=10)  # 10秒超时
            composite_signal = future_signal.result(timeout=5)  # 5秒超时

            # 快速计算各类情绪指标
            news_impacts = [imp for imp in impacts if imp.get("type") == "news"]
            policy_impacts = [imp for imp in impacts if imp.get("type") == "policy"]

            # 向量化计算情绪指标
            news_sentiment = self._calculate_sentiment_vectorized(tuple(news_impacts))
            policy_sentiment = self._calculate_sentiment_vectorized(tuple(policy_impacts))

            # 媒体关注度（基于影响事件数量）
            media_attention = min(len(impacts) / 10.0, 1.0)  # 标准化到[0,1]

            # 情绪波动性（基于影响分数的标准差）
            impact_scores = [imp.get("decayed_impact_score", 0) for imp in impacts]
            sentiment_volatility = float(np.std(impact_scores)) if impact_scores else 0.0
            sentiment_volatility = min(max(sentiment_volatility, 0.0), 1.0)  # 限制范围

            # 综合情绪（加权平均）
            composite_sentiment = float(
                0.4 * news_sentiment + 0.3 * policy_sentiment + 0.3 * composite_signal,
            )
            composite_sentiment = max(min(composite_sentiment, 1.0), -1.0)  # 限制范围

            return {
                "news_sentiment": news_sentiment,
                "policy_sentiment": policy_sentiment,
                "composite_sentiment": composite_sentiment,
                "media_attention": media_attention,
                "sentiment_volatility": sentiment_volatility,
            }

        except Exception as e:
            logger.error(f"情绪特征计算失败: {e}")
            raise

    def _calculate_sentiment_vectorized(self, impacts_tuple: tuple) -> float:
        """向量化计算情绪指标（带缓存）"""
        if not impacts_tuple:
            return 0.0

        # 转换为numpy数组进行向量化计算
        scores = np.array([imp.get("decayed_impact_score", 0) for imp in impacts_tuple])
        sentiment = float(np.mean(scores)) if len(scores) > 0 else 0.0
        return max(min(sentiment, 1.0), -1.0)  # 限制范围

    def get_batch_sentiment_features(
        self,
        stock_codes: list[str],
        target_date: pd.Timestamp,
    ) -> dict[str, dict[str, float]]:
        """批量获取多个股票的情绪特征"""
        results = {}

        # 并行处理多个股票
        futures = {}
        for stock_code in stock_codes:
            future = self._executor.submit(
                self._get_cached_sentiment_features,
                target_date,
                stock_code,
            )
            futures[stock_code] = future

        # 收集结果
        for stock_code, future in futures.items():
            try:
                results[stock_code] = future.result(timeout=15)
            except Exception as e:
                logger.error(f"批量获取情绪特征失败 [{stock_code}]: {e}")
                results[stock_code] = self._get_default_sentiment_features()

        return results

    def __del__(self):
        """清理资源"""
        if hasattr(self, "_executor"):
            self._executor.shutdown(wait=True)

    def _get_default_sentiment_features(self) -> dict[str, float]:
        """获取默认情绪特征"""
        return {
            "news_sentiment": 0.0,  # 中性情绪
            "policy_sentiment": 0.0,
            "composite_sentiment": 0.0,
            "media_attention": 0.0,
            "sentiment_volatility": 0.0,
        }


# 模块级别的工厂函数
def create_feature_builder(config: dict[str, Any] | None = None) -> FeatureBuilder:
    """创建特征构建器实例"""
    return FeatureBuilder(config)


def build_stock_features(
    market_data: pd.DataFrame,
    stock_code: str,
    market_env: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
) -> FeatureSet:
    """构建股票特征的便捷函数（单标的模式）。"""
    builder = create_feature_builder(config)
    return builder.build_features(
        market_data=market_data,
        stock_code=stock_code,
        market_env=market_env,
        use_cache=True,
    )


def get_feature_importance_ranking(
    feature_set: FeatureSet,
    config: dict[str, Any] | None = None,
) -> list[tuple[str, float]]:
    """获取特征重要性排名。"""
    builder = create_feature_builder(config)
    return builder.get_feature_importance_ranking(feature_set)
