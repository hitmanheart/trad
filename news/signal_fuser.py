import json
from collections.abc import Mapping
from datetime import date
from typing import Protocol

import pandas as pd

from zcore.market_state.state_provider import MarketStateProvider
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

SIGNAL_FUSER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _DataCache(Protocol):
    def get_data_from_cache(self, namespace: str, key: str) -> object: ...

    def set(self, key: str, value: Mapping[str, object]) -> None: ...


def _as_dict(value: object) -> JsonDict:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


def _float_or_default(value: object, default: float) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


class SignalFuser:
    """信号融合器，负责将不同来源的信号融合成最终决策信号"""

    def __init__(self, config_path: str = "news/config/signal_caps.json") -> None:
        """初始化信号融合器
        :param config_path: 配置文件路径
        """
        self.config = self._load_config(config_path)
        self.audit_logs: JsonRows = []
        self.data_cache: _DataCache | None = None
        self.market_state_provider: MarketStateProvider | None = None

    def set_data_cache(self, data_cache: _DataCache) -> None:
        """设置数据缓存实例
        :param data_cache: 数据缓存实例
        """
        self.data_cache = data_cache

    def set_market_state_provider(self, market_state_provider: MarketStateProvider) -> None:
        """设置市场状态提供器
        :param market_state_provider: 市场状态提供器实例
        """
        self.market_state_provider = market_state_provider

    def _get_market_regime_auto(
        self,
        index_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        fallback_regime: str = "choppy",
    ) -> str:
        """自动获取市场状态
        Args:
            index_data: 指数数据
            macro_data: 宏观经济数据
            fallback_regime: 默认市场状态
        Returns:
            str: 推断得出的市场状态
        """
        if self.market_state_provider is None:
            logger.warning("未设置市场状态提供器，使用默认状态 %s", fallback_regime)
            return fallback_regime

        if index_data is None or index_data.empty:
            logger.warning("未提供市场数据，使用默认状态 %s", fallback_regime)
            return fallback_regime

        try:
            # 使用统一市场状态提供器获取状态（返回新闻模块口径：trending/volatile/stable/no_data）。
            s = self.market_state_provider.get_current_market_state(
                index_data=index_data,
                macro_data=macro_data,
                use_cache=True,
            )
            # 兼容旧配置：把 stable 映射为 choppy（人话：震荡市）。
            if s == "stable":
                return "choppy"
            if s == "no_data":
                return fallback_regime
            return str(s)
        except SIGNAL_FUSER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("获取市场状态失败: %s", e)
            return fallback_regime

    def _load_config(self, config_path: str) -> JsonDict:
        """加载配置文件"""
        try:
            with open(config_path, encoding="utf-8") as f:
                raw_config = json.load(f)
            config = _as_dict(raw_config)

            # 确保默认值存在
            config.setdefault("news", {"weight": 1.0, "max_contrib_pct_default": 0.06})
            config.setdefault("policy", {"weight": 1.2, "max_contrib_pct_default": 0.08})
            config.setdefault("nda", {"weight": 1.5, "max_contrib_pct_default": 0.10})
            config.setdefault("nbs", {"weight": 1.3, "max_contrib_pct_default": 0.09})
            config.setdefault("default_cap_pct", 0.06)

            return config
        except SIGNAL_FUSER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("加载信号配置失败: %s", e)
            return {
                "news": {"weight": 1.0, "max_contrib_pct_default": 0.06},
                "policy": {"weight": 1.2, "max_contrib_pct_default": 0.08},
                "nda": {"weight": 1.5, "max_contrib_pct_default": 0.10},
                "nbs": {"weight": 1.3, "max_contrib_pct_default": 0.09},
                "default_cap_pct": 0.06,
            }

    def get_cached_fused_signal(self, target_date: date) -> JsonDict | None:
        """从缓存中获取融合信号
        :param target_date: 目标日期
        :return: 融合结果
        """
        if not self.data_cache:
            return None

        try:
            cache_key = f"fused_signal_{target_date.strftime('%Y%m%d')}"
            cached_result = self.data_cache.get_data_from_cache("fused_signal", cache_key)

            if cached_result is not None:
                logger.info("从 %s 缓存中加载了融合信号", target_date)
                if isinstance(cached_result, pd.Series):
                    return {str(key): value for key, value in cached_result.to_dict().items()}
                if isinstance(cached_result, dict):
                    return _as_dict(cached_result)
        except SIGNAL_FUSER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("加载缓存的融合信号失败: %s", e)

        return None

    def save_fused_signal_to_cache(
        self,
        target_date: date,
        result: Mapping[str, object],
    ) -> None:
        """将融合信号保存到缓存
        :param target_date: 目标日期
        :param result: 融合结果
        """
        if not self.data_cache:
            return

        try:
            cache_key = f"fused_signal_{target_date.strftime('%Y%m%d')}"
            # 使用标准缓存接口
            full_cache_key = f"fused_signal:{cache_key}"
            self.data_cache.set(full_cache_key, result)
            logger.info("已将 %s 的融合信号保存到缓存", target_date)
        except SIGNAL_FUSER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("将融合信号保存到缓存失败: %s", e)

    def fuse_signals_auto(
        self,
        base_signal: float,
        news_signal: float,
        signal_type: str = "news",
        index_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        fallback_regime: str = "choppy",
    ) -> JsonDict:
        """自动融合信号，自动获取市场状态"""
        market_regime = self._get_market_regime_auto(
            index_data,
            macro_data,
            fallback_regime,
        )
        return self.fuse_signals(base_signal, news_signal, signal_type, market_regime)

    def fuse_signals(
        self,
        base_signal: float,
        news_signal: float,
        signal_type: str = "news",
        market_regime: str = "choppy",
    ) -> JsonDict:
        """融合信号
        :param base_signal: 基础信号
        :param news_signal: 新闻信号
        :param signal_type: 信号类型 (news, policy, nda, nbs)
        :param market_regime: 市场状态
        :return: 融合结果字典
        """
        signal_config = _as_dict(self.config.get(signal_type, self.config["news"]))
        signal_weight = _float_or_default(signal_config.get("weight"), 1.0)

        regime_adjustments = _as_dict(signal_config.get("regime_adjustments", {}))
        max_contrib_pct = _float_or_default(
            regime_adjustments.get(
                market_regime,
                signal_config.get("max_contrib_pct_default", self.config["default_cap_pct"]),
            ),
            0.06,
        )

        signal_contribution = news_signal * signal_weight

        # 根据市场状态调整贡献
        clipped_contribution = max(min(signal_contribution, max_contrib_pct), -max_contrib_pct)
        was_clipped = signal_contribution != clipped_contribution

        final_signal = base_signal + clipped_contribution

        audit_entry: JsonDict = {
            "timestamp": pd.Timestamp.now(),
            "market_regime": market_regime,
            "signal_type": signal_type,
            "base_signal": base_signal,
            "news_signal": news_signal,
            "signal_weight": signal_weight,
            "raw_contribution": signal_contribution,
            "clipped_contribution": clipped_contribution,
            "max_contrib_pct": max_contrib_pct,
            "was_clipped": was_clipped,
            "final_signal": final_signal,
        }
        self.audit_logs.append(audit_entry)

        return {
            "final_signal": final_signal,
            "base_signal": base_signal,
            "signal_contribution": clipped_contribution,
            "was_clipped": was_clipped,
            "audit_entry": audit_entry,
        }

    def get_audit_logs(self) -> JsonRows:
        """获取审计日志"""
        return self.audit_logs.copy()

    def clear_audit_logs(self) -> None:
        """清空审计日志"""
        self.audit_logs.clear()

    def get_clipping_stats(self) -> JsonDict:
        """获取剪裁统计信息"""
        if not self.audit_logs:
            return {"total_signals": 0, "clipped_count": 0, "clip_rate": 0.0}

        total_signals = len(self.audit_logs)
        clipped_count = sum(1 for entry in self.audit_logs if entry["was_clipped"])
        clip_rate = clipped_count / total_signals if total_signals > 0 else 0.0

        return {
            "total_signals": total_signals,
            "clipped_count": clipped_count,
            "clip_rate": clip_rate,
        }

    def get_top_source_contributions(self, top_n: int = 5) -> JsonRows:
        """获取贡献Top-N (占位符)"""
        # 需要实现 NewsPolicyAnalyzer 模块来获取详细的信息
        logger.warning("get_top_source_contributions 是一个占位符")
        return []

    def get_policy_contribution_ratio(self) -> float:
        """获取政策类贡献占比 (占位符)"""
        # 需要完善与不同类型信号相关的处理
        logger.warning("get_policy_contribution_ratio 是一个占位符")
        policy_contrib = sum(
            _float_or_default(e.get("clipped_contribution"), 0.0)
            for e in self.audit_logs
            if str(e.get("signal_type")) in ["policy", "nda", "nbs"]
        )
        total_contrib = sum(
            _float_or_default(e.get("clipped_contribution"), 0.0)
            for e in self.audit_logs
        )

        if total_contrib == 0:
            return 0.0

        return policy_contrib / total_contrib
