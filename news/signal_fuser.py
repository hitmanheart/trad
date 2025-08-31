import json

from datetime import date
from typing import Any, Dict, List, Optional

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
        self.audit_logs = []
        self.data_cache = None
        self.market_state_provider = None  # 延迟初始化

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
        index_data: Optional[pd.DataFrame] = None,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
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
            # 如果未设置市场状态提供器，使用回退状态
            logger.warning("市场状态提供器未初始化，使用回退状态")
            return fallback_regime

        if index_data is None or index_data.empty:
            # 如果没有提供数据，使用回退状态
            logger.warning("未提供市场数据，使用回退状态")
            return fallback_regime

        try:
            # 使用统一市场状态提供器获取状态
            market_regime = self.market_state_provider.get_current_market_state(
                index_data=index_data, concept_data=concept_data, macro_data=macro_data, industry_data=industry_data
            )
            return market_regime

        except Exception as e:
            logger.error(f"获取市场状态失败: {e}")
            return fallback_regime

    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """加载配置文件"""
        try:
            with open(config_path, encoding="utf-8") as f:
                config = json.load(f)

            # 检查并添加V2新增的配置项
            if "nda" not in config:
                config["nda"] = {
                    "weight": 1.5,
                    "max_contrib_pct_default": 0.10,
                    "regime_adjustments": {"choppy": 0.08, "trending": 0.12, "volatile": 0.10, "stable": 0.09},
                }

            if "nbs" not in config:
                config["nbs"] = {
                    "weight": 1.3,
                    "max_contrib_pct_default": 0.09,
                    "regime_adjustments": {"choppy": 0.07, "trending": 0.11, "volatile": 0.09, "stable": 0.08},
                }

            return config
        except Exception as e:
            logger.error(f"Failed to load signal fusion config: {e}")
            return {
                "news": {"weight": 1.0, "max_contrib_pct_default": 0.06},
                "policy": {"weight": 1.2, "max_contrib_pct_default": 0.08},
                "nda": {"weight": 1.5, "max_contrib_pct_default": 0.10},
                "nbs": {"weight": 1.3, "max_contrib_pct_default": 0.09},
                "default_cap_pct": 0.06,
            }

    def get_cached_fused_signal(self, target_date: date) -> Optional[Dict[str, Any]]:
        """
        从缓存中获取融合信号
        :param target_date: 目标日期
        :return: 融合信号结果
        """
        if not self.data_cache:
            return None

        try:
            # 生成缓存键
            cache_key = f"fused_signal_{target_date}"

            # 尝试从缓存获取
            cached_result = self.data_cache.get_cached_data(
                "fused_signal", cache_key, str(target_date), str(target_date), None, "calculated"
            )

            if cached_result is not None:
                logger.info(f"Loaded cached fused signal for {target_date}")
                # 如果是Series，转换为字典
                if isinstance(cached_result, pd.Series):
                    return cached_result.to_dict()
                return cached_result
        except Exception as e:
            logger.error(f"Failed to load cached fused signal: {e}")

        # 缓存未命中，返回None
        return None

    def save_fused_signal_to_cache(self, target_date: date, result: Dict[str, Any]):
        """
        保存融合信号到缓存
        :param target_date: 目标日期
        :param result: 融合信号结果
        """
        if not self.data_cache:
            return

        try:
            # 生成缓存键
            cache_key = f"fused_signal_{target_date}"

            # 保存到缓存
            self.data_cache.save_data_to_cache(
                "fused_signal", cache_key, str(target_date), str(target_date), None, result, "calculated"
            )
            logger.info(f"Saved fused signal for {target_date} to cache")
        except Exception as e:
            logger.error(f"Failed to save fused signal to cache: {e}")

    def fuse_signals_auto(
        self,
        base_signal: float,
        news_signal: float,
        signal_type: str = "news",
        index_data: Optional[pd.DataFrame] = None,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
        fallback_regime: str = "choppy",
    ) -> Dict[str, Any]:
        """
        自动融合信号（自动获取市场状态）

        Args:
            base_signal: 基础信号
            news_signal: 新闻信号
            signal_type: 信号类型
            index_data: 指数数据（用于自动判断市场状态）
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            fallback_regime: 回退市场状态

        Returns:
            Dict: 融合结果
        """
        # 自动获取市场状态
        market_regime = self._get_market_regime_auto(
            index_data=index_data,
            concept_data=concept_data,
            macro_data=macro_data,
            industry_data=industry_data,
            fallback_regime=fallback_regime,
        )

        # 使用获取到的市场状态进行融合
        return self.fuse_signals(
            base_signal=base_signal, news_signal=news_signal, signal_type=signal_type, market_regime=market_regime
        )

    def fuse_signals(
        self, base_signal: float, news_signal: float, signal_type: str = "news", market_regime: str = "choppy"
    ) -> Dict[str, Any]:
        """
        融合信号
        :param base_signal: 基础信号
        :param news_signal: 新闻信号
        :param signal_type: 信号类型 (news, policy, nda, nbs)
        :param market_regime: 市场状态
        :return: 融合结果字典
        """
        # 获取信号配置
        signal_config = self.config.get(signal_type, {})
        signal_weight = signal_config.get("weight", 1.0)

        # 获取市场状态调整后的上限值
        regime_adjustments = signal_config.get("regime_adjustments", {})
        max_contrib_pct = regime_adjustments.get(market_regime, self.config.get("default_cap_pct", 0.06))

        # 计算信号贡献
        signal_contribution = signal_weight * news_signal

        # 限幅处理
        clipped_contribution = max(-max_contrib_pct, min(max_contrib_pct, signal_contribution))
        was_clipped = clipped_contribution != signal_contribution

        # 计算最终信号
        final_signal = base_signal + clipped_contribution

        # 记录审计日志
        audit_entry = {
            "timestamp": str(date.today()),
            "market_regime": market_regime,
            "signal_type": signal_type,
            "base_signal": base_signal,
            "news_signal": news_signal,
            "signal_weight": signal_weight,
            "raw_contribution": signal_contribution,
            "clipped_contribution": clipped_contribution,
            "was_clipped": was_clipped,
            "final_signal": final_signal,
            "max_contrib_pct": max_contrib_pct,
        }
        self.audit_logs.append(audit_entry)

        return {
            "final_signal": final_signal,
            "base_signal": base_signal,
            "signal_contribution": clipped_contribution,
            "was_clipped": was_clipped,
            "audit_entry": audit_entry,
        }

    def get_audit_logs(self) -> List[Dict[str, Any]]:
        """
        获取审计日志
        :return: 审计日志列表
        """
        return self.audit_logs.copy()

    def clear_audit_logs(self):
        """清空审计日志"""
        self.audit_logs.clear()

    def get_clipping_stats(self) -> Dict[str, Any]:
        """
        获取限幅统计信息
        :return: 限幅统计信息
        """
        if not self.audit_logs:
            return {"total_signals": 0, "clipped_count": 0, "clip_rate": 0.0}

        total_signals = len(self.audit_logs)
        clipped_count = sum(1 for log in self.audit_logs if log["was_clipped"])
        clip_rate = clipped_count / total_signals if total_signals > 0 else 0.0

        return {"total_signals": total_signals, "clipped_count": clipped_count, "clip_rate": clip_rate}

    def get_top_source_contributions(self, top_n: int = 5) -> List[Dict[str, Any]]:
        """
        获取来源贡献Top-N
        :param top_n: 返回前N个
        :return: 来源贡献列表
        """
        # 这个方法需要从NewsPolicyAnalyzer获取来源信息
        # 这里只是一个占位实现
        return []

    def get_policy_contribution_ratio(self) -> float:
        """
        获取政策类贡献占比
        :return: 政策类贡献占比
        """
        # 这个方法需要额外的政策信号信息
        # 这里只是一个占位实现
        return 0.0
