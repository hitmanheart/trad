# 使用字符串导入避免架构违规
import importlib
import json
from datetime import datetime
from typing import Any

from zcore.algorithms.evaluation.ssot_evaluator import SSOTEvaluator

# 延迟导入避免循环依赖
try:
    market_env_module = importlib.import_module("zservices.market_env.market_env_factory")
    MarketEnvJudge = market_env_module.MarketEnvJudge
except ImportError:
    # 降级处理：提供占位符类
    class MarketEnvJudge:
        pass

# 创建占位符logger
logger = None

# 尝试动态导入真实的logger
try:
    log_config_module = importlib.import_module("zservices.monitoring.logging.log_config")
    get_logger = log_config_module.get_logger
    logger = get_logger(__name__)
except (ImportError, AttributeError):
    # 如果导入失败，使用标准logging
    import logging
    logger = logging.getLogger(__name__)


class DynamicParameterAdjuster:
    """动态参数调整器,根据市场环境和策略表现动态调整策略参数"""

    def __init__(
        self,
        market_judge: MarketEnvJudge,
        evaluator: SSOTEvaluator,
        strategy_config: dict[str, Any],
        risk_manager: Any,  # 接受 RiskManager 实例
        adjustment_rules_path: str | None = None,
        gating_rules_path: str | None = None,
    ):
        """初始化动态参数调整器.

        :param market_judge: 市场环境判断器
        :param evaluator: 策略评估器
        :param strategy_config: 策略配置.
        :param risk_manager: 风险管理器
        :param adjustment_rules_path: 参数调整规则配置文件路径.
        :param gating_rules_path: 门控规则配置文件路径.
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

    def _load_adjustment_rules(self, file_path: str | None) -> dict[str, Any]:
        """加载参数调整规则.

        规则定义了在不同市场状态下应该如何调整哪些参数
        """
        if file_path:
            try:
                with open(file_path) as f:
                    rules = json.load(f)
                return rules
            except Exception as e:
                logger.error(f"Failed to load adjustment rules from {file_path}: {e}")
                return {}
        else:
            logger.warning("No adjustment rules path provided, using empty rules.")
            return {}

    def _load_gating_rules(self, file_path: str | None) -> list:
        """加载门控规则."""
        if file_path:
            try:
                with open(file_path) as f:
                    rules = json.load(f)
                return rules
            except Exception as e:
                logger.error(f"Failed to load gating rules from {file_path}: {e}")
                return []
        else:
            logger.warning("No gating rules path provided, using empty rules.")
            return []

    def _save_gating_rules(self):
        """将门控规则保存到文件."""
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
        """将参数调整规则保存到文件."""
        if not self.adjustment_rules_path:
            logger.warning("No adjustment rules path provided. Cannot save adjustment rules.")
            return
        try:
            with open(self.adjustment_rules_path, "w") as f:
                json.dump(self.adjustment_rules, f, indent=4)
            logger.info(
                f"Successfully saved updated adjustment rules to {self.adjustment_rules_path}",
            )
        except Exception as e:
            logger.error(f"Failed to save adjustment rules to {self.adjustment_rules_path}: {e}")

    def suggest_parameters(self, current_data: Any) -> dict[str, Any]:
        """根据当前市场状态, 建议的策略参数.

        :param current_data: 当前市场数据
        :return: 建议参数字典
        """
        # 确保 market_judge 有 judge_market_state 方法
        if not hasattr(self.market_judge, "judge_market_state"):
            logger.error("Market judge does not have judge_market_state method")
            return self.current_strategy_config

        # 安全调用 judge_market_state 方法
        try:
            # 使用 getattr 安全访问方法
            judge_method = getattr(self.market_judge, "judge_market_state", None)
            if judge_method is not None:
                market_state_result = judge_method(current_data)
                # 根据返回值数量处理结果
                if len(market_state_result) >= 2:
                    market_state, confidence = market_state_result[0], market_state_result[1]
                else:
                    market_state, confidence = (
                        market_state_result[0]
                        if market_state_result
                        else ("unknown", 0.0)
                    )
            else:
                logger.error("Market judge does not have judge_market_state method")
                market_state, confidence = "unknown", 0.0
        except Exception as e:
            logger.error(f"Error calling judge_market_state: {e}")
            market_state, confidence = "unknown", 0.0

        # 根据市场状态调整参数
        if self.risk_manager:
            try:
                self.risk_manager.adjust_risk_parameters_based_on_market_regime(market_state)
                logger.info(f"Risk parameters adjusted based on market state: {market_state}")
            except Exception as e:
                logger.error(f"Error adjusting risk parameters: {e}")

        if not self.adjustment_rules:
            logger.debug("No adjustment rules defined. Returning current parameters.")
            return self.current_strategy_config

        suggested_params = self.current_strategy_config.copy()
        applied_rule = "none"
        for rule_name, rule in self.adjustment_rules.items():
            if (
                rule.get("market_state") == market_state
                and confidence >= rule.get("confidence_threshold", 0.7)
            ):
                adjustments = rule.get("adjustments", {})
                for param, adjustment in adjustments.items():
                    if param in suggested_params:
                        suggested_params[param] *= 1 + adjustment
                applied_rule = rule_name
                logger.info(
                    f"Applied rule '{rule_name}' for market state '{market_state}' "
                    f"with confidence {confidence:.2f}. Adjustments: {adjustments}",
                )
                break

        if applied_rule != "none":
            self.record_adjustment(market_state, confidence, applied_rule, suggested_params)
            self.current_strategy_config = suggested_params
        return suggested_params

    def incorporate_feedback(self, insights: dict[str, Any]):
        """吸收来自风险分析的洞察调整内部规则."""
        logger.info(f"Incorporating feedback insights: {insights}")
        adjustment_rules_updated = self._adjust_rebalance_rules(
            insights.get("rebalance_feedback", {}),
        )
        gating_rules_updated = self._adjust_gating_rules(insights.get("gating_feedback", {}))

        if adjustment_rules_updated:
            logger.info("Adjustment rules have been updated in memory.")
            self._save_adjustment_rules()

        if gating_rules_updated:
            logger.info("Gating rules have been updated in memory.")
            self._save_gating_rules()

        if not adjustment_rules_updated and not gating_rules_updated:
            logger.info("No rule adjustments were made based on the provided feedback.")

        logger.info("Feedback insights processed.")

    def _adjust_rebalance_rules(self, rebalance_feedback: dict[str, Any]) -> bool:
        """根据再平衡反馈调整相关规则."""
        trend = rebalance_feedback.get("trend")
        if not trend:
            logger.info("No significant rebalance trend detected. No rule adjustments made.")
            return False

        rules_updated = False
        for rule_name, rule in self.adjustment_rules.items():
            if "parameter_adjustments" in rule:
                adjustments = rule["parameter_adjustments"]
                for key, value in adjustments.copy().items():
                    if not isinstance(value, int | float):
                        continue
                    if "window" in key and trend == "over_reacting":
                        original_value = value
                        new_value = int(value * 1.2)  # 增加窗口
                        if new_value != original_value:
                            adjustments[key] = new_value
                            rules_updated = True
                            logger.info(
                                f"Adjusted rebalance rule '{rule_name}', parameter '{key}': "
                                f"{original_value} -> {new_value}",
                            )
        return rules_updated

    def _adjust_gating_rules(self, gating_feedback: dict[str, Any]) -> bool:
        """根据门控决策反馈调整相关规则."""
        warn_frequency = gating_feedback.get("warn_frequency", 0.0)
        if warn_frequency < 0.5:
            logger.info("No significant gating warnings detected. No rule adjustments made.")
            return False

        rules_updated = False
        for rule in self.gating_rules:
            if rule.get("id") == "GATE_GROSS_EXPOSURE_LIMIT" and rule.get("adjustable"):
                original_value = rule["parameters"]["max_exposure"]
                new_value = original_value * 1.1  # 放宽限制
                rule["parameters"]["max_exposure"] = new_value
                rules_updated = True
                logger.info(
                    f"Adjusted gating rule '{rule['id']}': {original_value} -> {new_value} "
                    f"due to high WARN frequency ({warn_frequency:.2f}).",
                )
        return rules_updated

    def record_adjustment(
        self,
        market_state: str,
        confidence: float,
        rule_name: str,
        adjusted_params: dict[str, Any],
    ):
        """记录一次参数调整事件."""
        adjustment_event = {
            "timestamp": datetime.now().isoformat(),  # In a real scenario, use actual timestamp
            "market_state": market_state,
            "confidence": confidence,
            "applied_rule": rule_name,
            "adjusted_parameters": adjusted_params,
            "performance_before": self.evaluator.get_latest_performance_summary(),
        }
        self.adjustment_history.append(adjustment_event)
        logger.debug(f"Recorded parameter adjustment: {adjustment_event}")

    def get_adjustment_history(self) -> list:
        """获取参数调整历史."""
        return self.adjustment_history
