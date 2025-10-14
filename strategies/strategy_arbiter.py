"""StrategyArbiter - 策略仲裁器

职责：
- 根据OpponentAnalyzer的对手盘意图动态调整交易员权重
- 协调多个交易员策略的权重分配
- 根据市场环境和对手盘阶段优化策略组合
"""

import logging

logger = logging.getLogger(__name__)


class StrategyArbiter:
    """策略仲裁器

    根据OpponentAnalyzer的分析结果动态调整交易员权重
    """

    def __init__(self, opponent_analyzer=None):
        """初始化策略仲裁器

        Args:
            opponent_analyzer: OpponentAnalyzer实例（可选，支持依赖注入）
        """
        self.opponent_analyzer = opponent_analyzer

        # 默认交易员权重
        self.default_weights = {
            "conservative": 0.4,  # 保守型
            "aggressive": 0.3,  # 激进型
            "swing": 0.2,  # 趋势型
            "opportunistic": 0.1,  # 机会型
        }

        # 当前交易员权重
        self.trader_weights = self.default_weights.copy()

        logger.info("StrategyArbiter初始化完成")

    def set_opponent_analyzer(self, opponent_analyzer):
        """设置OpponentAnalyzer实例（依赖注入）

        Args:
            opponent_analyzer: OpponentAnalyzer实例
        """
        self.opponent_analyzer = opponent_analyzer
        logger.info("OpponentAnalyzer已注入到StrategyArbiter")

    def adjust_trader_weights_by_opponent(
        self, symbol: str, opponent_intent: dict = None
    ) -> dict[str, float]:
        """根据对手盘意图调整交易员权重

        Args:
            symbol: 股票代码
            opponent_intent: 对手盘意图字典（来自OpponentAnalyzer）
                如果为None，则尝试从OpponentAnalyzer获取

        Returns:
            调整后的交易员权重字典
        """
        # 如果未提供opponent_intent，尝试从OpponentAnalyzer获取
        if opponent_intent is None and self.opponent_analyzer:
            try:
                analysis = self.opponent_analyzer.analyze(symbol, check_position=False)
                if analysis["analysis_status"] == "success":
                    opponent_intent = analysis["opponent_intent"]
                else:
                    logger.debug(f"[{symbol}] OpponentAnalyzer分析失败，使用默认权重")
                    return self.default_weights.copy()
            except Exception as e:
                logger.error(f"[{symbol}] 获取OpponentAnalyzer分析失败: {e}")
                return self.default_weights.copy()

        if not opponent_intent:
            return self.default_weights.copy()

        pattern = opponent_intent.get("pattern", "unknown")
        stage = opponent_intent.get("stage", "unknown")
        confidence = opponent_intent.get("confidence", 0.0)

        # 低置信度时使用默认权重
        if confidence < 0.6:
            logger.debug(f"[{symbol}] 置信度{confidence:.1%}过低，使用默认权重")
            return self.default_weights.copy()

        # 根据对手盘模式和阶段调整权重
        adjusted_weights = self._calculate_weights_by_pattern(pattern, stage, confidence)

        # 更新当前权重
        self.trader_weights = adjusted_weights

        logger.info(
            f"[{symbol}] 交易员权重已调整：{pattern}({stage}) "
            f"→ conservative={adjusted_weights['conservative']:.2f}, "
            f"aggressive={adjusted_weights['aggressive']:.2f}"
        )

        return adjusted_weights

    def _calculate_weights_by_pattern(
        self, pattern: str, stage: str, confidence: float
    ) -> dict[str, float]:
        """根据对手盘模式和阶段计算权重

        Args:
            pattern: 对手盘模式（accumulation/washout/markup/distribution/false_breakout）
            stage: 操作阶段（early/mid/late/mid_to_late）
            confidence: 置信度

        Returns:
            交易员权重字典
        """
        weights = self.default_weights.copy()

        # 吸筹阶段
        if pattern == "accumulation":
            if stage in ["mid_to_late", "late"]:
                # 吸筹后期：提高保守型权重（稳健建仓）
                weights["conservative"] = 0.6
                weights["aggressive"] = 0.2
                weights["swing"] = 0.1
                weights["opportunistic"] = 0.1
            else:
                # 吸筹早期：保持平衡
                weights["conservative"] = 0.5
                weights["aggressive"] = 0.2
                weights["swing"] = 0.2
                weights["opportunistic"] = 0.1

        # 洗盘阶段
        elif pattern == "washout":
            if stage == "late":
                # 洗盘后期：提高机会型权重（快速介入）
                weights["conservative"] = 0.3
                weights["aggressive"] = 0.3
                weights["swing"] = 0.2
                weights["opportunistic"] = 0.2
            else:
                # 洗盘中早期：谨慎观望
                weights["conservative"] = 0.6
                weights["aggressive"] = 0.1
                weights["swing"] = 0.2
                weights["opportunistic"] = 0.1

        # 拉升阶段
        elif pattern == "markup":
            if stage in ["early", "mid"]:
                # 拉升初中期：提高激进型权重（跟随趋势）
                weights["conservative"] = 0.2
                weights["aggressive"] = 0.6
                weights["swing"] = 0.2
                weights["opportunistic"] = 0.0
            elif stage == "late":
                # 拉升后期：降低仓位，准备离场
                weights["conservative"] = 0.5
                weights["aggressive"] = 0.3
                weights["swing"] = 0.1
                weights["opportunistic"] = 0.1

        # 出货阶段
        elif pattern == "distribution":
            # 出货阶段：整体降权，准备离场
            scale_factor = 0.3  # 整体降权到30%
            weights = {k: v * scale_factor for k, v in weights.items()}
            logger.warning("检测到出货阶段，交易员权重整体降至30%")

        # 诱多/诱空
        elif pattern in ["false_breakout", "false_breakdown"]:
            # 诱多/诱空：极度谨慎，大幅降权
            scale_factor = 0.1  # 整体降权到10%
            weights = {k: v * scale_factor for k, v in weights.items()}
            logger.warning(f"检测到{pattern}，交易员权重整体降至10%")

        # 未知模式：使用默认权重
        else:
            logger.debug(f"未知对手盘模式: {pattern}，使用默认权重")

        # 确保权重归一化
        total_weight = sum(weights.values())
        if total_weight > 0:
            weights = {k: v / total_weight for k, v in weights.items()}

        return weights

    def get_current_weights(self) -> dict[str, float]:
        """获取当前交易员权重

        Returns:
            当前交易员权重字典
        """
        return self.trader_weights.copy()

    def reset_weights(self):
        """重置交易员权重为默认值"""
        self.trader_weights = self.default_weights.copy()
        logger.info("交易员权重已重置为默认值")


# 全局实例（单例模式）
_arbiter_instance = None


def get_strategy_arbiter(opponent_analyzer=None) -> StrategyArbiter:
    """获取全局StrategyArbiter实例

    Args:
        opponent_analyzer: OpponentAnalyzer实例（可选）

    Returns:
        StrategyArbiter实例
    """
    global _arbiter_instance
    if _arbiter_instance is None:
        _arbiter_instance = StrategyArbiter(opponent_analyzer)
    elif opponent_analyzer and _arbiter_instance.opponent_analyzer is None:
        _arbiter_instance.set_opponent_analyzer(opponent_analyzer)
    return _arbiter_instance


def reset_strategy_arbiter():
    """重置全局实例（测试用）"""
    global _arbiter_instance
    _arbiter_instance = None
