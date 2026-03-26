import json
import logging
from datetime import datetime, timezone
from typing import Any

from share.interfaces import IMarketEnvJudge
from zcore.evaluation.ssot_evaluator import SSOTEvaluator

logger = logging.getLogger(__name__)


class DynamicParameterAdjuster:
    """动态参数调整器, 根据市场环境和策略表现反馈, 动态调整策略参数."""

    def __init__(
        self,
        market_judge: IMarketEnvJudge,
        evaluator: SSOTEvaluator,
        strategy_config: dict[str, Any],
        risk_manager: Any,  # 接受 RiskManager 实例
        adjustment_rules_path: str | None = None,
        gating_rules_path: str | None = None,
    ):
        """初始化动态参数调整器.

        :param market_judge: 市场环境判断器.
        :param evaluator: 单一事实来评估器.
        :param strategy_config: 原始策略配置.
        :param risk_manager: 风险管理器实例.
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
        self.adjustment_history: list[dict[str, Any]] = []

    def _load_adjustment_rules(self, file_path: str | None) -> dict[str, Any]:
        """加载参数调整规则.
        规则定义了在不同市场环境下, 应如何调整哪些参数.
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

    def _load_gating_rules(self, file_path: str | None) -> list[Any]:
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
        """将当前门控规则保存回文件."""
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
        """将当前调整规则保存回文件."""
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
        """根据当前市场环境, 建议新的策略参数.

        :param current_data: 当前的市场数据, 用于判断市场环境.
        :return: 建议的策略参数字典.
        """
        # 兼容多版本 MarketEnvJudge 接口：
        # - 新接口（SSOT）：返回 MarketEnvironmentScore(environment/confidence/probability_distribution/...)
        # - 旧接口：返回 (market_state, confidence, probability_distribution/extra)
        raw = self.market_judge.judge_market_state(current_data)

        market_state: str = "unknown"
        confidence: float = 0.0
        prob_dist: dict[str, float] = {}

        # 1) tuple/list legacy shape
        if isinstance(raw, (tuple, list)):
            if len(raw) >= 1:
                market_state = str(raw[0])
            if len(raw) >= 2:
                try:
                    confidence = float(raw[1])
                except Exception:
                    confidence = 0.0
            if len(raw) >= 3 and isinstance(raw[2], dict):
                try:
                    prob_dist = {str(k): float(v) for k, v in raw[2].items()}
                except Exception:
                    prob_dist = {}
        # 2) dict-like
        elif isinstance(raw, dict):
            market_state = str(raw.get("environment") or raw.get("market_state") or market_state)
            try:
                confidence = float(raw.get("confidence") or confidence)
            except Exception:
                confidence = confidence
            if isinstance(raw.get("probability_distribution"), dict):
                try:
                    prob_dist = {str(k): float(v) for k, v in raw["probability_distribution"].items()}
                except Exception:
                    prob_dist = {}
        # 3) MarketEnvironmentScore-like object
        else:
            env = getattr(raw, "environment", None)
            market_state = str(getattr(env, "value", env) or market_state)
            try:
                confidence = float(getattr(raw, "confidence", confidence))
            except Exception:
                confidence = confidence
            dist = getattr(raw, "probability_distribution", None)
            if isinstance(dist, dict):
                try:
                    prob_dist = {str(getattr(k, "value", k)): float(v) for k, v in dist.items()}
                except Exception:
                    prob_dist = {}

        # M2: 当有概率分布时，以“最大概率状态”作为主状态（避免丢弃不确定性来源）。
        if prob_dist:
            try:
                top_state = max(prob_dist.items(), key=lambda kv: float(kv[1]))[0]
                if top_state:
                    market_state = str(top_state)
                # 如果 confidence 非法/缺失，则用 top_prob 兜底（facts-only）
                if not (confidence == confidence) or confidence < 0.0:
                    confidence = float(prob_dist.get(top_state) or 0.0)
            except Exception:
                pass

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
            if rule.get("market_state") == market_state and confidence >= rule.get(
                "confidence_threshold",
                0.7,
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
        """吸收来自反馈分析的见解, 并调整内部规则."""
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
            # Facts-only: use a real timestamp for replay/audit.
            "timestamp": datetime.now(timezone.utc).isoformat(),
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
