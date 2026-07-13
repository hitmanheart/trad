import json
import os
import re
from collections.abc import Mapping
from pathlib import Path

from zinfra.exception_handlers import ExceptionHandlingStrategy, exception_handler
from zinfra.logging.log_config import get_logger

VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def validate_config_document(config: Mapping[str, object]) -> tuple[bool, list[str]]:
    """校验正式 JSON 配置的最小结构与关键标量边界。"""
    errors: list[str] = []
    if not isinstance(config, Mapping):
        return False, ["配置根节点必须是对象"]

    mapping_sections = {
        "data_sources",
        "news_sources",
        "strategies",
        "redis",
        "mongodb",
        "training",
        "backtest",
        "trading_plan_generation",
        "stock_pool",
        "stock_selector",
        "risk_management",
        "system",
        "data_download",
        "data_quality",
        "market_env",
    }
    for section in sorted(mapping_sections):
        if section in config and not isinstance(config.get(section), Mapping):
            errors.append(f"配置段 {section} 必须是对象")

    for key in ("model_save_path", "data_cache_path", "stock_pool_config_path", "mongodb_uri"):
        if key in config and not isinstance(config.get(key), str):
            errors.append(f"配置项 {key} 必须是字符串")

    log_level = config.get("log_level")
    if log_level is not None and (
        not isinstance(log_level, str) or log_level.upper() not in VALID_LOG_LEVELS
    ):
        errors.append("配置项 log_level 必须是有效日志级别")

    for section in ("redis", "mongodb"):
        value = config.get(section)
        if not isinstance(value, Mapping):
            continue
        port = value.get("port")
        if port is not None and (
            isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535
        ):
            errors.append(f"配置项 {section}.port 必须是 1 到 65535 的整数")

    return len(errors) == 0, errors


class ConfigValidator:
    """配置验证器与版本管理器"""

    def __init__(self) -> None:
        self.logger = get_logger("ConfigValidator")
        self.valid_log_levels = set(VALID_LOG_LEVELS)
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
    def validate_backtest_config(self, config: Mapping[str, object]) -> bool:
        """专用于回测配置的轻量校验，匹配 backtest_config_template.json 结构。
        仅返回布尔值以兼容调用方。

        使用回测配置验证器处理复杂的验证逻辑，降低认知复杂度。
        """
        from .config_validation import BacktestConfigValidator

        backtest = config.get("backtest")
        if not isinstance(backtest, dict):
            self.logger.error("缺少或无效的 backtest 配置")
            return False

        validator: BacktestConfigValidator = BacktestConfigValidator()
        all_errors = []

        # 执行各项验证；异常仍由外层统一异常处理器按原策略返回 False。
        all_errors.extend(validator.validate_basic_fields(backtest))
        all_errors.extend(validator.validate_field_types(backtest))
        all_errors.extend(validator.validate_numeric_ranges(backtest))
        all_errors.extend(validator.validate_enum_values(backtest))
        all_errors.extend(validator.validate_dates(backtest))
        all_errors.extend(validator.validate_risk_management(backtest))
        all_errors.extend(validator.validate_strategy_params(backtest))
        all_errors.extend(validator.validate_reporting_config(backtest))

        # 记录所有错误并返回结果
        if all_errors:
            for error in all_errors:
                self.logger.error(error)
            return False

        return True

    def validate_all_configs(self, config: Mapping[str, object]) -> tuple[bool, list[str]]:
        """校验正式 JSON 配置的最小结构与关键标量边界。"""
        return validate_config_document(config)

    def save_config_version(self, config: Mapping[str, object], author: str, message: str) -> None:
        # ... (version saving logic)
        pass
