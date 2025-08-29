import json

from typing import Any, Dict, Optional

from core.evaluation.ssot_evaluator import SSOTEvaluator
from core.logging.log_config import get_logger
from strategies.market_env_judge import MarketEnvJudge

logger = get_logger(__name__)


class DynamicParameterAdjuster:
    """
    动态参数调整器，根据市场环境和策略表现反馈，动态调整策略参数。
    """

    def __init__(
        self,
        market_judge: MarketEnvJudge,
        evaluator: SSOTEvaluator,
        strategy_config: Dict[str, Any],
        risk_manager: Any,  # 接受 RiskManager 实例
        adjustment_rules_path: Optional[str] = None,
        gating_rules_path: Optional[str] = None,
    ):
        """
        初始化动态参数调整器。

        :param market_judge: 市场环境判断器。
        :param evaluator: 单一事实来源评估器。
        :param strategy_config: 原始策略配置。
        :param risk_manager: 风险管理器实例。
        :param adjustment_rules_path: 参数调整规则配置文件路径。
        :param gating_rules_path: 门控规则配置文件路径。
        """
        self.market_judge = market_judge
        self.evaluator = evaluator
        self.risk_manager = risk_manager
        self.original_strategy_config = strategy_config
        self.current_strategy_config = strategy_config.copy()
        self.adjustment_rules_path = adjustment_rules_path
        self.gating_rules_path = gating_rules_path
        self.adjustment_rules = self._load_adjustment_rules(adjustment_rules_path)
        self.gating_rules = self._load_gating_rules(gating_rules_path)
        self.adjustment_history = []

        logger.info("DynamicParameterAdjuster initialized.")

    def _load_adjustment_rules(self, file_path: Optional[str]) -> Dict[str, Any]:
        """
        加载参数调整规则。
        规则定义了在不同市场环境下，应如何调整哪些参数。
        """
        if file_path:
            try:
                with open(file_path) as f:
                    rules = json.load(f)
                    logger.info(f"Loaded parameter adjustment rules from {file_path}")
                    return rules
            except Exception as e:
                logger.error(f"Failed to load adjustment rules from {file_path}: {e}")
                return {}
        else:
            logger.warning("No adjustment rules path provided, using empty rules.")
            return {}

    def _load_gating_rules(self, file_path: Optional[str]) -> list:
        """
        加载门控规则。
        """
        if file_path:
            try:
                with open(file_path) as f:
                    rules = json.load(f)
                    logger.info(f"Loaded gating rules from {file_path}")
                    return rules
            except Exception as e:
                logger.error(f"Failed to load gating rules from {file_path}: {e}")
                return []
        else:
            logger.warning("No gating rules path provided, using empty rules.")
            return []

    def _save_gating_rules(self):
        """
        将当前门控规则保存回文件。
        """
        if not self.gating_rules_path:
            logger.warning("No gating rules path provided. Cannot save gating rules.")
            return

        try:
            with open(self.gating_rules_path, "w") as f:
                json.dump(self.gating_rules, f, indent=4)
            logger.info(f"Successfully saved updated gating rules to {self.gating_rules_path}")
        except Exception as e:
            logger.error(f"Failed to save gating rules to {self.gating_rules_path}: {e}")

    def _save_adjustment_rules(self):
        """
        将当前调整规则保存回文件。
        """
        if not self.adjustment_rules_path:
            logger.warning("No adjustment rules path provided. Cannot save adjustment rules.")
            return

        try:
            with open(self.adjustment_rules_path, "w") as f:
                json.dump(self.adjustment_rules, f, indent=4)
            logger.info(f"Successfully saved updated adjustment rules to {self.adjustment_rules_path}")
        except Exception as e:
            logger.error(f"Failed to save adjustment rules to {self.adjustment_rules_path}: {e}")

    def suggest_parameters(self, current_data: Any) -> Dict[str, Any]:
        """
        根据当前市场环境，建议新的策略参数。

        :param current_data: 当前的市场数据，用于判断市场环境。
        :return: 建议的策略参数字典。
        """
        market_state, confidence, _ = self.market_judge.judge_market_state(current_data)

        # 根据市场状态调整风险参数
        if self.risk_manager:
            self.risk_manager.adjust_risk_parameters_based_on_market_regime(market_state)
            logger.info(f"Risk parameters adjusted based on market state: {market_state}")

        if not self.adjustment_rules:
            logger.debug("No adjustment rules defined. Returning current parameters.")
            return self.current_strategy_config

        suggested_params = self.current_strategy_config.copy()
        applied_rule = "none"

        for rule_name, rule in self.adjustment_rules.items():
            if rule.get("market_state") == market_state:
                if confidence >= rule.get("confidence_threshold", 0.7):
                    adjustments = rule.get("parameter_adjustments", {})
                    suggested_params.update(adjustments)
                    applied_rule = rule_name
                    logger.info(
                        f"Applied rule '{rule_name}' for market state '{market_state}' "
                        f"with confidence {confidence:.2f}. Adjustments: {adjustments}"
                    )
                    break

        if applied_rule != "none":
            self.record_adjustment(market_state, confidence, applied_rule, suggested_params)
            self.current_strategy_config = suggested_params

        return suggested_params

    def incorporate_feedback(self, insights: Dict[str, Any]):
        """
        吸收来自反馈分析的见解，并调整内部规则。
        """
        logger.info(f"Incorporating feedback insights: {insights}")

        adjustment_rules_updated = False
        gating_rules_updated = False

        # 1. 处理再平衡反馈
        rebalance_feedback = insights.get("rebalance_feedback", {})
        if rebalance_feedback:
            adjustment_rules_updated = self._adjust_rebalance_rules(rebalance_feedback) or adjustment_rules_updated

        # 2. 处理门控决策反馈
        gating_feedback = insights.get("gating_feedback", {})
        if gating_feedback:
            gating_rules_updated = self._adjust_gating_rules(gating_feedback) or gating_rules_updated

        if adjustment_rules_updated:
            logger.info("Adjustment rules have been updated in memory.")
            self._save_adjustment_rules()

        if gating_rules_updated:
            logger.info("Gating rules have been updated in memory.")
            self._save_gating_rules()

        if not adjustment_rules_updated and not gating_rules_updated:
            logger.info("No rule adjustments were made based on the provided feedback.")

        logger.info("Feedback insights processed.")

    def _adjust_rebalance_rules(self, rebalance_feedback: Dict[str, Any]) -> bool:
        """
        根据再平衡反馈调整相关规则。
        """
        trend = rebalance_feedback.get("trend")
        if not trend:
            logger.info("No significant rebalance trend detected. No rule adjustments made.")
            return False

        rules_updated = False
        for rule_name, rule in self.adjustment_rules.items():
            if "parameter_adjustments" in rule:
                adjustments = rule["parameter_adjustments"]
                for key, value in adjustments.items():
                    if not isinstance(value, (int, float)):
                        continue

                    original_value = value
                    new_value = value

                    if "window" in key:
                        if trend == "over_reacting":
                            new_value = int(value * 1.1)
                        elif trend == "under_reacting":
                            new_value = int(value * 0.9)
                        new_value = max(1, new_value)
                    elif "factor" in key or "multiplier" in key:
                        if trend == "over_reacting":
                            new_value = value * 0.95
                        elif trend == "under_reacting":
                            new_value = value * 1.05

                    if new_value != original_value:
                        adjustments[key] = new_value
                        rules_updated = True
                        logger.info(
                            f"Adjusted rebalance rule '{rule_name}', parameter '{key}': {original_value} -> {new_value}"
                        )
        return rules_updated

    def _adjust_gating_rules(self, gating_feedback: Dict[str, Any]) -> bool:
        """
        根据门控决策反馈调整相关规则。
        """
        warn_frequency = gating_feedback.get("warn_frequency", 0.0)
        if warn_frequency <= 0.3:  # 阈值，与测试中的阈值一致
            logger.info("No significant gating warnings detected. No rule adjustments made.")
            return False

        rules_updated = False
        # 直接修改加载到内存的门控规则
        for rule in self.gating_rules:
            if rule.get("id") == "GATE_GROSS_EXPOSURE_LIMIT" and rule.get("adjustable"):
                original_value = rule["value"]
                # 如果警告太多，说明敞口限制可能太宽松，收紧一些
                new_value = original_value * 0.98  # 每次收紧2%
                rule["value"] = new_value
                rules_updated = True
                logger.info(
                    f"Adjusted gating rule '{rule['id']}': {original_value} -> {new_value} due to high WARN frequency ({warn_frequency:.2f})."
                )

        return rules_updated

    def record_adjustment(self, market_state: str, confidence: float, rule_name: str, adjusted_params: Dict[str, Any]):
        """
        记录一次参数调整事件。
        """
        adjustment_event = {
            "timestamp": "placeholder_timestamp",  # In a real scenario, use actual timestamp
            "market_state": market_state,
            "confidence": confidence,
            "applied_rule": rule_name,
            "adjusted_parameters": adjusted_params,
            "performance_before": self.evaluator.get_latest_performance_summary(),
        }
        self.adjustment_history.append(adjustment_event)
        logger.debug(f"Recorded parameter adjustment: {adjustment_event}")

    def get_adjustment_history(self) -> list:
        """
        获取参数调整历史。
        """
        return self.adjustment_history
