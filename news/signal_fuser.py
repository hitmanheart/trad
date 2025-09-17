import json
from datetime import date
from typing import Any

import pandas as pd

from core.logging.log_config import get_logger
from core.market_state.state_provider import MarketStateProvider

logger = get_logger(__name__)


class SignalFuser:
    """
    信号融合器，负责将不同来源的信号融合成最终决策信号
    """

    def __init__(self, config_path: str = "news/config/signal_caps.json"):
        """
        初始化信号融合器
        :param config_path: 配置文件路径
        """
        self.config = self._load_config(config_path)
        self.audit_logs: list[dict[str, Any]] = []
        self.data_cache = None
        self.market_state_provider: MarketStateProvider | None = None

    def set_data_cache(self, data_cache):
        """
        设置数据缓存实例
        :param data_cache: 数据缓存实例
        """
        self.data_cache = data_cache

    def set_market_state_provider(self, market_state_provider: MarketStateProvider):
        """
        设置市场状态提供器
        :param market_state_provider: 市场状态提供器实例
        """
        self.market_state_provider = market_state_provider

    def _get_market_regime_auto(
        self,
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        fallback_regime: str = "choppy",
    ) -> str:
        """
        自动获取当前市场状态

        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            fallback_regime: 回退市场状态

        Returns:
            str: 新闻模块格式的市场状态
        """
        if self.market_state_provider is None:
            logger.warning("未设置市场状态提供器，使用回退状态: %s", fallback_regime)
            return fallback_regime

        if index_data is None or index_data.empty:
            logger.warning("未提供市场数据，使用回退状态: %s", fallback_regime)
            return fallback_regime

        try:
            # 使用统一市场状态提供器获取状态
            # 注意：这里的参数需要根据 MarketStateProvider 的实际接口进行调整
            market_state = self.market_state_provider.get_market_state(
                index_data=index_data,
                concept_data=concept_data,
                macro_data=macro_data,
                industry_data=industry_data,
            )
            return market_state.regime
        except Exception as e:
            logger.error(f"获取市场状态失败: {e}")
            return fallback_regime

    def _load_config(self, config_path: str) -> dict[str, Any]:
        """加载配置文件"""
        try:
            with open(config_path, encoding="utf-8") as f:
                config = json.load(f)

            # 确保关键默认值存在
            config.setdefault("news", {"weight": 1.0, "max_contrib_pct_default": 0.06})
            config.setdefault("policy", {"weight": 1.2, "max_contrib_pct_default": 0.08})
            config.setdefault("nda", {"weight": 1.5, "max_contrib_pct_default": 0.10})
            config.setdefault("nbs", {"weight": 1.3, "max_contrib_pct_default": 0.09})
            config.setdefault("default_cap_pct", 0.06)

            return config
        except Exception as e:
            logger.error(f"加载信号融合配置失败: {e}")
            return {
                "news": {"weight": 1.0, "max_contrib_pct_default": 0.06},
                "policy": {"weight": 1.2, "max_contrib_pct_default": 0.08},
                "nda": {"weight": 1.5, "max_contrib_pct_default": 0.10},
                "nbs": {"weight": 1.3, "max_contrib_pct_default": 0.09},
                "default_cap_pct": 0.06,
            }

    def get_cached_fused_signal(self, target_date: date) -> dict[str, Any] | None:
        """
        从缓存中获取融合信号
        :param target_date: 目标日期
        :return: 融合信号结果
        """
        if not self.data_cache:
            return None

        try:
            cache_key = f"fused_signal_{target_date.strftime('%Y%m%d')}"
            cached_result = self.data_cache.get_data_from_cache("fused_signal", cache_key)

            if cached_result is not None:
                logger.info(f"为 {target_date} 加载了缓存的融合信号")
                if isinstance(cached_result, pd.Series):
                    return cached_result.to_dict()
                return cached_result
        except Exception as e:
            logger.error(f"加载缓存的融合信号失败: {e}")

        return None

    def save_fused_signal_to_cache(self, target_date: date, result: dict[str, Any]):
        """
        保存融合信号到缓存
        :param target_date: 目标日期
        :param result: 融合信号结果
        """
        if not self.data_cache:
            return

        try:
            cache_key = f"fused_signal_{target_date.strftime('%Y%m%d')}"
            # 使用标准接口替代兼容接口
            full_cache_key = f"fused_signal:{cache_key}"
            self.data_cache.set(full_cache_key, result)
            logger.info(f"已将 {target_date} 的融合信号保存到缓存")
        except Exception as e:
            logger.error(f"保存融合信号到缓存失败: {e}")

    def fuse_signals_auto(
        self,
        base_signal: float,
        news_signal: float,
        signal_type: str = "news",
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        fallback_regime: str = "choppy",
    ) -> dict[str, Any]:
        """
        自动融合信号（自动获取市场状态）
        """
        market_regime = self._get_market_regime_auto(
            index_data, concept_data, macro_data, industry_data, fallback_regime
        )
        return self.fuse_signals(base_signal, news_signal, signal_type, market_regime)

    def fuse_signals(
        self,
        base_signal: float,
        news_signal: float,
        signal_type: str = "news",
        market_regime: str = "choppy",
    ) -> dict[str, Any]:
        """
        融合信号
        :param base_signal: 基础信号
        :param news_signal: 新闻信号
        :param signal_type: 信号类型 (news, policy, nda, nbs)
        :param market_regime: 市场状态
        :return: 融合结果字典
        """
        signal_config = self.config.get(signal_type, self.config["news"])
        signal_weight = signal_config.get("weight", 1.0)

        regime_adjustments = signal_config.get("regime_adjustments", {})
        max_contrib_pct = regime_adjustments.get(
            market_regime,
            signal_config.get("max_contrib_pct_default", self.config["default_cap_pct"]),
        )

        signal_contribution = news_signal * signal_weight

        # 根据贡献上限进行裁剪
        clipped_contribution = max(min(signal_contribution, max_contrib_pct), -max_contrib_pct)
        was_clipped = signal_contribution != clipped_contribution

        final_signal = base_signal + clipped_contribution

        audit_entry = {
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

    def get_audit_logs(self) -> list[dict[str, Any]]:
        """获取审计日志"""
        return self.audit_logs.copy()

    def clear_audit_logs(self):
        """清空审计日志"""
        self.audit_logs.clear()

    def get_clipping_stats(self) -> dict[str, Any]:
        """获取限幅统计信息"""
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

    def get_top_source_contributions(self, top_n: int = 5) -> list[dict[str, Any]]:
        """
        获取来源贡献Top-N (占位符)
        """
        # 实际实现需要从 NewsPolicyAnalyzer 或其他地方获取更详细的来源信息
        logger.warning("get_top_source_contributions 是一个占位符实现")
        return []

    def get_policy_contribution_ratio(self) -> float:
        """
        获取政策类贡献占比 (占位符)
        """
        # 实际实现需要区分不同类型的信号
        logger.warning("get_policy_contribution_ratio 是一个占位符实现")
        policy_contrib = sum(
            e["clipped_contribution"]
            for e in self.audit_logs
            if e["signal_type"] in ["policy", "nda", "nbs"]
        )
        total_contrib = sum(e["clipped_contribution"] for e in self.audit_logs)

        if total_contrib == 0:
            return 0.0

        return policy_contrib / total_contrib
