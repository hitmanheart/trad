#!/usr/bin/env python3
"""智能MoE模式选择器

根据市场环境和专家共识度智能选择最优的MoE运行模式
支持动态切换和性能监控
"""

import uuid
from datetime import datetime
from typing import Any

import numpy as np

from zinfra.logging.log_config import get_logger

from .moe_coordinator import MoEMode
from .moe_metrics_collector import get_moe_metrics_collector

logger = get_logger(__name__)


class IntelligentModeSelector:
    """智能MoE模式选择器

    基于市场环境评估和专家共识度分析，智能选择最优的MoE运行模式
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化智能模式选择器

        Args:
            config: 配置参数

        """
        self.config = config or {}
        self.metrics_collector = get_moe_metrics_collector()

        # 模式选择阈值配置
        self.volatility_threshold_high = self.config.get("volatility_threshold_high", 0.3)
        self.volatility_threshold_low = self.config.get("volatility_threshold_low", 0.15)
        self.trend_strength_threshold = self.config.get("trend_strength_threshold", 0.7)
        self.consensus_threshold_high = self.config.get("consensus_threshold_high", 0.8)
        self.consensus_threshold_low = self.config.get("consensus_threshold_low", 0.6)

        # 历史性能记录
        self.mode_performance_history: dict[MoEMode, list[float]] = {mode: [] for mode in MoEMode}

        # 当前选择的模式
        self.current_mode: MoEMode | None = None
        self.last_switch_time: datetime | None = None

        logger.info("智能MoE模式选择器初始化完成")

    def select_mode(
        self,
        market_env: dict[str, Any],
        expert_consensus: float,
        expert_predictions: list[dict[str, Any]] | None = None,
    ) -> MoEMode:
        """智能选择MoE运行模式

        Args:
            market_env: 市场环境指标字典
            expert_consensus: 专家共识度 (0-1)
            expert_predictions: 专家预测结果列表

        Returns:
            选择的MoE运行模式

        """
        try:
            # 提取市场环境指标
            volatility = market_env.get("volatility", 0.0)
            trend_strength = market_env.get("trend_strength", 0.0)
            volume_ratio = market_env.get("volume_ratio", 1.0)
            market_regime = market_env.get("market_regime", "normal")
            _data_quality = market_env.get("data_quality", 1.0)

            # 记录输入参数
            logger.debug(
                f"市场环境: 波动率={volatility:.3f}, 趋势强度={trend_strength:.3f}, "
                f"成交量比={volume_ratio:.3f}, 专家共识度={expert_consensus:.3f}"
            )

            # 模式选择逻辑
            selected_mode = self._apply_selection_rules(
                volatility,
                trend_strength,
                volume_ratio,
                expert_consensus,
                market_regime,
                expert_predictions,
                data_quality=market_env.get("data_quality", None),
            )

            # 检查是否需要切换模式
            if self._should_switch_mode(selected_mode):
                self._switch_mode(selected_mode, market_env, expert_consensus)

            # 记录选择结果
            self._record_mode_selection(selected_mode, market_env, expert_consensus)

            return selected_mode

        except Exception as e:
            logger.error(f"模式选择失败: {e}")
            # 降级到自适应模式
            return MoEMode.ADAPTIVE

    def _apply_selection_rules(
        self,
        volatility: float,
        trend_strength: float,
        volume_ratio: float,
        expert_consensus: float,
        market_regime: str,
        expert_predictions: list[dict[str, Any]] | None = None,
        data_quality: float | None = None,
    ) -> MoEMode:
        """应用模式选择规则

        Args:
            volatility: 市场波动率
            trend_strength: 趋势强度
            volume_ratio: 成交量比率
            expert_consensus: 专家共识度
            market_regime: 市场状态
            expert_predictions: 专家预测结果

        Returns:
            选择的模式

        """
        # 数据质量过低时回退到保守模式
        if data_quality is not None and data_quality < self.config.get(
            "data_quality_threshold", 0.5
        ):
            logger.debug("数据质量较低，选择单专家保守模式")
            return MoEMode.SINGLE_EXPERT

        # 规则1: 高波动 + 低共识 -> 完整MoE
        if (
            volatility > self.volatility_threshold_high
            and expert_consensus < self.consensus_threshold_low
        ):
            logger.debug("选择完整MoE模式: 高波动低共识场景")
            return MoEMode.FULL_MOE

        # 规则2: 强趋势 + 高共识 -> 单专家
        if (
            trend_strength > self.trend_strength_threshold
            and expert_consensus > self.consensus_threshold_high
        ):
            logger.debug("选择单专家模式: 强趋势高共识场景")
            return MoEMode.SINGLE_EXPERT

        # 规则3.1: 中等波动 + 中等共识 -> 加权集成
        if (
            self.volatility_threshold_low <= volatility <= self.volatility_threshold_high
            and self.consensus_threshold_low <= expert_consensus <= self.consensus_threshold_high
        ):
            logger.debug("选择加权集成模式: 中等波动中等共识场景")
            return MoEMode.WEIGHTED_ENSEMBLE

        # 规则3: 低波动 + 中等共识 -> 集成模式
        if (
            volatility < self.volatility_threshold_low
            and self.consensus_threshold_low <= expert_consensus <= self.consensus_threshold_high
        ):
            logger.debug("选择加权集成模式: 低波动中等共识场景")
            return MoEMode.WEIGHTED_ENSEMBLE

        # 规则4: 特殊市场状态处理
        if market_regime in ["crisis", "bubble"]:
            logger.debug(f"特殊市场状态 {market_regime}，选择完整MoE模式")
            return MoEMode.FULL_MOE

        # 规则5: 基于历史性能的动态选择
        if expert_predictions and len(expert_predictions) > 1:
            performance_based_mode = self._select_by_performance(expert_predictions)
            if performance_based_mode:
                logger.debug(f"基于历史性能选择: {performance_based_mode}")
                return performance_based_mode

        # 默认: 自适应模式
        logger.debug("选择自适应模式: 默认选择")
        return MoEMode.ADAPTIVE

    def _select_by_performance(self, expert_predictions: list[dict[str, Any]]) -> MoEMode | None:
        """基于历史性能选择模式

        Args:
            expert_predictions: 专家预测结果

        Returns:
            基于性能选择的模式，如果无法确定则返回None

        """
        try:
            # 计算各模式的平均历史性能
            mode_avg_performance = {}
            for mode, performances in self.mode_performance_history.items():
                if len(performances) >= 5:  # 至少需要5个历史记录
                    mode_avg_performance[mode] = np.mean(performances[-10:])  # 取最近10次的平均值

            if not mode_avg_performance:
                return None

            # 选择性能最好的模式
            best_mode = max(mode_avg_performance.items(), key=lambda x: x[1])[0]

            # 只有当最佳模式明显优于其他模式时才选择
            best_performance = mode_avg_performance[best_mode]
            other_performances = [
                perf for mode, perf in mode_avg_performance.items() if mode != best_mode
            ]

            if (
                other_performances and best_performance > max(other_performances) + 0.05
            ):  # 5%的性能优势
                return best_mode

            return None

        except Exception as e:
            logger.warning(f"基于性能选择模式失败: {e}")
            return None

    def _should_switch_mode(self, new_mode: MoEMode) -> bool:
        """判断是否应该切换模式

        Args:
            new_mode: 新选择的模式

        Returns:
            是否应该切换

        """
        # 如果是首次选择，直接切换
        if self.current_mode is None:
            return True

        # 如果模式相同，不需要切换
        if self.current_mode == new_mode:
            return False

        # 检查切换频率限制（避免频繁切换）
        if self.last_switch_time:
            time_since_last_switch = datetime.now() - self.last_switch_time
            min_switch_interval = self.config.get("min_switch_interval_minutes", 15)
            if time_since_last_switch.total_seconds() < min_switch_interval * 60:
                logger.debug(f"模式切换过于频繁，保持当前模式: {self.current_mode}")
                return False

        return True

    def _switch_mode(self, new_mode: MoEMode, market_env: dict[str, Any], expert_consensus: float):
        """执行模式切换

        Args:
            new_mode: 新模式
            market_env: 市场环境
            expert_consensus: 专家共识度

        """
        old_mode = self.current_mode
        self.current_mode = new_mode
        self.last_switch_time = datetime.now()

        logger.info(f"MoE模式切换: {old_mode} -> {new_mode}")

        # 记录模式切换事件
        try:
            if hasattr(self.metrics_collector, "record_mode_switch"):
                self.metrics_collector.record_mode_switch(
                    old_mode=old_mode,
                    new_mode=new_mode,
                    market_env=market_env,
                    expert_consensus=expert_consensus,
                    timestamp=self.last_switch_time,
                )
        except Exception as e:
            logger.warning(f"记录模式切换失败: {e}")

    def _record_mode_selection(
        self, selected_mode: MoEMode, market_env: dict[str, Any], expert_consensus: float
    ):
        """记录模式选择结果

        Args:
            selected_mode: 选择的模式
            market_env: 市场环境
            expert_consensus: 专家共识度

        """
        selection_record = {
            "mode": selected_mode.value,
            "volatility": market_env.get("volatility", 0.0),
            "trend_strength": market_env.get("trend_strength", 0.0),
            "volume_ratio": market_env.get("volume_ratio", 1.0),
            "expert_consensus": expert_consensus,
            "timestamp": datetime.now(),
            "selection_id": str(uuid.uuid4()),
        }

        # 记录到指标收集器
        try:
            if hasattr(self.metrics_collector, "record_mode_selection"):
                self.metrics_collector.record_mode_selection(selection_record)
        except Exception as e:
            logger.warning(f"记录模式选择失败: {e}")

    def update_mode_performance(self, mode: MoEMode, performance: float):
        """更新模式性能记录

        Args:
            mode: 模式
            performance: 性能指标 (0-1, 越高越好)

        """
        if mode not in self.mode_performance_history:
            self.mode_performance_history[mode] = []

        self.mode_performance_history[mode].append(performance)

        # 保持历史记录在合理范围内
        max_history_length = self.config.get("max_performance_history", 100)
        if len(self.mode_performance_history[mode]) > max_history_length:
            self.mode_performance_history[mode] = self.mode_performance_history[mode][
                -max_history_length:
            ]

        logger.debug(f"更新模式 {mode} 性能记录: {performance:.4f}")

    def get_current_mode(self) -> MoEMode | None:
        """获取当前选择的模式"""
        return self.current_mode

    def get_mode_statistics(self) -> dict[str, Any]:
        """获取模式选择统计信息

        Returns:
            统计信息字典

        """
        mode_performance_summary: dict[str, dict[str, float | int]] = {}
        stats: dict[str, Any] = {
            "current_mode": self.current_mode.value if self.current_mode else None,
            "last_switch_time": (
                self.last_switch_time.isoformat() if self.last_switch_time else None
            ),
            "mode_performance_summary": mode_performance_summary,
        }

        # 计算各模式性能统计
        for mode, performances in self.mode_performance_history.items():
            if performances:
                mode_performance_summary[mode.value] = {
                    "count": len(performances),
                    "mean": float(np.mean(performances)),
                    "std": float(np.std(performances)),
                    "min": float(np.min(performances)),
                    "max": float(np.max(performances)),
                }

        return stats
