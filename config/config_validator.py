import json
import os
import re
from datetime import datetime
from typing import Any

from core.exceptions import handle_exception
from core.logging.log_config import get_logger


class ConfigValidator:
    """配置验证器与版本管理器"""

    def __init__(self):
        self.logger = get_logger("ConfigValidator")
        self.valid_log_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        self.mongo_uri_pattern = re.compile(
            r"^mongodb://(?:[a-zA-Z0-9]+:[a-zA-Z0-9]+@)?[a-zA-Z0-9.-]+:[0-9]+/[a-zA-Z0-9_]+$"
        )

        # 配置版本信息
        self.current_version = "1.0.0"
        self.version_history_file = os.path.join(
            os.path.dirname(__file__), "config_version_history.json"
        )

        # 确保版本历史文件存在
        if not os.path.exists(self.version_history_file):
            with open(self.version_history_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    def validate_backtest_config(self, config: dict[str, Any]) -> bool:
        """专用于回测配置的轻量校验，匹配 backtest_config_template.json 结构。
        仅返回布尔值以兼容调用方。
        """
        errors: list[str] = []
        try:
            backtest = config.get("backtest")
            if not isinstance(backtest, dict):
                errors.append("缺少或无效的 backtest 配置")
            else:
                # 必填字段
                for k in ["initial_capital", "start_date", "end_date"]:
                    if k not in backtest:
                        errors.append(f"backtest 配置缺少必填字段: {k}")

                # 类型与取值范围
                if "initial_capital" in backtest and not isinstance(
                    backtest["initial_capital"], (int, float)
                ):
                    errors.append("initial_capital 必须为数值类型")
                if "commission_rate" in backtest and not (0 <= backtest["commission_rate"] < 1):
                    errors.append("commission_rate 必须在[0,1) 区间")
                if "slippage_rate" in backtest and not (0 <= backtest["slippage_rate"] < 1):
                    errors.append("slippage_rate 必须在[0,1) 区间")
                if "max_workers" in backtest and not (
                    isinstance(backtest["max_workers"], int) and backtest["max_workers"] > 0
                ):
                    errors.append("max_workers 必须是正整数")
                if "cache_data" in backtest and not isinstance(backtest["cache_data"], bool):
                    errors.append("cache_data 必须为布尔类型")

                # 日期格式与先后
                try:
                    start_date = datetime.strptime(backtest.get("start_date", ""), "%Y-%m-%d")
                    end_date = datetime.strptime(backtest.get("end_date", ""), "%Y-%m-%d")
                    if end_date < start_date:
                        errors.append("end_date 不能早于 start_date")
                except (ValueError, TypeError):
                    errors.append("start_date/end_date 日期格式应为 YYYY-MM-DD")

                # 风险管理（可选）
                risk = backtest.get("risk_management")
                if isinstance(risk, dict):
                    if "risk_level" in risk and not (
                        isinstance(risk["risk_level"], int) and 1 <= risk["risk_level"] <= 5
                    ):
                        errors.append("risk_level 必须在 1-5 之间的整数")
                    if "max_position_per_stock" in risk and not (
                        0 < risk["max_position_per_stock"] <= 1
                    ):
                        errors.append("max_position_per_stock 必须在 (0,1] 区间")
                    for k in [
                        "max_drawdown_limit",
                        "value_at_risk",
                        "stop_loss_threshold",
                        "take_profit_threshold",
                    ]:
                        if k in risk and not (0 <= risk[k] < 1):
                            errors.append(f"{k} 必须在 [0,1) 区间")

                # 策略（可选）
                strategy = backtest.get("strategy")
                if strategy is not None and not isinstance(strategy, dict):
                    errors.append("strategy 节点必须为对象")
                elif isinstance(strategy, dict):
                    if "name" in strategy and not isinstance(strategy["name"], str):
                        errors.append("strategy.name 必须为字符串")
                    if "parameters" in strategy and not isinstance(strategy["parameters"], dict):
                        errors.append("strategy.parameters 必须为对象")
                    if "optimization" in strategy and not isinstance(
                        strategy["optimization"], dict
                    ):
                        errors.append("strategy.optimization 必须为对象")

                # 报告（可选）
                reporting = backtest.get("reporting")
                if isinstance(reporting, dict):
                    if "output_dir" in reporting and not isinstance(reporting["output_dir"], str):
                        errors.append("reporting.output_dir 必须为字符串")
                    for k in ["generate_plots", "save_detailed_trades"]:
                        if k in reporting and not isinstance(reporting[k], bool):
                            errors.append(f"reporting.{k} 必须为布尔类型")
                    if "plot_types" in reporting and not (
                        isinstance(reporting["plot_types"], list)
                        and all(isinstance(item, str) for item in reporting["plot_types"])
                    ):
                        errors.append("reporting.plot_types 必须为字符串列表")

            if errors:
                for e in errors:
                    self.logger.error(e)
                return False
            return True

        except Exception as e:
            handle_exception(
                e,
                self.logger,
                additional_context={"action": "validate_backtest_config"},
            )
            return False

    def validate_all_configs(self, config: dict[str, Any]) -> tuple[bool, list[str]]:
        # ... (other validation logic)
        return True, []

    def save_config_version(self, config: dict[str, Any], author: str, message: str) -> None:
        # ... (version saving logic)
        pass
