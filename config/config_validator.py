import json
import os
import re
from pathlib import Path
from typing import Any

from zinfra.exception_handlers import ExceptionHandlingStrategy, exception_handler
from zinfra.logging.log_config import get_logger


class ConfigValidator:
    """配置验证器与版本管理器"""

    def __init__(self):
        self.logger = get_logger("ConfigValidator")
        self.valid_log_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        self.mongo_uri_pattern = re.compile(
            r"^mongodb://(?:[a-zA-Z0-9]+:[a-zA-Z0-9]+@)?[a-zA-Z0-9.-]+:[0-9]+/[a-zA-Z0-9_]+$",
        )

        # 配置版本信息
        self.current_version = "1.0.0"
        project_root = Path(__file__).resolve().parent.parent
        self.version_history_file = str(project_root / "data_cache" / "config_version_history.json")

        # 确保版本历史文件存在
        if not os.path.exists(self.version_history_file):
            os.makedirs(os.path.dirname(self.version_history_file), exist_ok=True)
            with open(self.version_history_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    @exception_handler(
        operation="validate_backtest_config",
        module="config",
        handler_type="service",
        strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE,
        fallback_value=False,
    )
    def validate_backtest_config(self, config: dict[str, Any]) -> bool:
        """专用于回测配置的轻量校验，匹配 backtest_config_template.json 结构。
        仅返回布尔值以兼容调用方。

        使用回测配置验证器处理复杂的验证逻辑，降低认知复杂度。
        """
        from .config_validation import BacktestConfigValidator

        backtest = config.get("backtest")
        if not isinstance(backtest, dict):
            self.logger.error("缺少或无效的 backtest 配置")
            return False

        validator = BacktestConfigValidator()
        all_errors = []

        try:
            # 执行各项验证
            all_errors.extend(validator.validate_basic_fields(backtest))
            all_errors.extend(validator.validate_field_types(backtest))
            all_errors.extend(validator.validate_numeric_ranges(backtest))
            all_errors.extend(validator.validate_enum_values(backtest))
            all_errors.extend(validator.validate_dates(backtest))
            all_errors.extend(validator.validate_risk_management(backtest))
            all_errors.extend(validator.validate_strategy_params(backtest))
            all_errors.extend(validator.validate_reporting_config(backtest))

        except Exception as e:
            self.logger.error(f"回测配置验证异常: {e}")
            return False

        # 记录所有错误并返回结果
        if all_errors:
            for error in all_errors:
                self.logger.error(error)
            return False

        return True

    def validate_all_configs(self, config: dict[str, Any]) -> tuple[bool, list[str]]:
        # ... (other validation logic)
        return True, []

    def save_config_version(self, config: dict[str, Any], author: str, message: str) -> None:
        # ... (version saving logic)
        pass
