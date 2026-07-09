"""回测配置验证器主控制器

协调各种回测配置验证逻辑，提供统一的验证入口。
"""

from collections.abc import Mapping

from .date_validators import DateValidator
from .field_validators import ConfigFieldValidator


class BacktestConfigValidator:
    """回测配置验证器主控制器，协调各种验证逻辑"""

    def __init__(self) -> None:
        """初始化回测配置验证器"""
        self.field_validator = ConfigFieldValidator()
        self.date_validator = DateValidator()

    def validate_basic_fields(self, config: Mapping[str, object]) -> list[str]:
        """验证基础必填字段

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        required_fields = [
            "start_date",
            "end_date",
            "initial_capital",
            "strategy_name",
            "data_source",
        ]
        return self.field_validator.validate_required_fields(config, required_fields)

    def validate_field_types(self, config: Mapping[str, object]) -> list[str]:
        """验证字段类型

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        type_rules: dict[str, tuple[type, ...]] = {
            "initial_capital": (int, float),
            "commission": (int, float),
            "slippage": (int, float),
            "max_positions": (int,),
            "rebalance_frequency": (str,),
            "strategy_name": (str,),
            "data_source": (str,),
        }

        errors = []
        for field, expected_types in type_rules.items():
            if field in config and config[field] is not None:
                if not isinstance(config[field], expected_types):
                    type_names = [
                        t.__name__
                        for t in (
                            expected_types
                            if isinstance(expected_types, tuple)
                            else (expected_types,)
                        )
                    ]
                    errors.append(
                        f"字段 {field} 类型错误，期望 {'/'.join(type_names)}，"
                        f"实际 {type(config[field]).__name__}",
                    )

        return errors

    def validate_numeric_ranges(self, config: Mapping[str, object]) -> list[str]:
        """验证数值范围

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        range_rules: dict[str, dict[str, float | int]] = {
            "initial_capital": {"min": 0},
            "commission": {"min": 0, "max": 1},
            "slippage": {"min": 0},
            "max_positions": {"min": 1},
            "risk_limit": {"min": 0, "max": 1},
        }

        return self.field_validator.validate_numeric_ranges(config, range_rules)

    def validate_enum_values(self, config: Mapping[str, object]) -> list[str]:
        """验证枚举值

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        enum_rules = {
            "rebalance_frequency": ["daily", "weekly", "monthly", "quarterly"],
            "data_source": ["yahoo", "tushare", "akshare", "local"],
            "benchmark": ["000300.SH", "000905.SH", "000852.SH", "custom"],
        }

        return self.field_validator.validate_enum_values(config, enum_rules)

    def validate_dates(self, config: Mapping[str, object]) -> list[str]:
        """验证日期相关字段

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        errors = []

        # 验证日期格式
        date_fields = ["start_date", "end_date"]
        errors.extend(self.date_validator.validate_date_format(config, date_fields))

        # 验证日期先后顺序
        date_pairs = [("start_date", "end_date")]
        errors.extend(self.date_validator.validate_date_order(config, date_pairs))

        return errors

    def validate_risk_management(self, config: Mapping[str, object]) -> list[str]:
        """验证风险管理配置

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        errors = []

        risk_config = config.get("risk_management", {})
        if not isinstance(risk_config, dict):
            return ["risk_management 必须是字典类型"]

        # 验证风险管理字段
        risk_range_rules: dict[str, dict[str, float | int]] = {
            "max_drawdown": {"min": 0, "max": 1},
            "var_limit": {"min": 0, "max": 1},
            "position_limit": {"min": 0, "max": 1},
        }

        errors.extend(self.field_validator.validate_numeric_ranges(risk_config, risk_range_rules))

        return errors

    def validate_strategy_params(self, config: Mapping[str, object]) -> list[str]:
        """验证策略参数

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        errors = []

        strategy_params = config.get("strategy_params", {})
        if not isinstance(strategy_params, dict):
            return ["strategy_params 必须是字典类型"]

        # 根据策略类型验证不同参数
        strategy_name = str(config.get("strategy_name", "") or "")

        if "momentum" in strategy_name.lower():
            errors.extend(self._validate_momentum_params(strategy_params))
        elif "mean_reversion" in strategy_name.lower():
            errors.extend(self._validate_mean_reversion_params(strategy_params))

        return errors

    def validate_reporting_config(self, config: Mapping[str, object]) -> list[str]:
        """验证报告配置

        Args:
            config: 回测配置数据

        Returns:
            错误信息列表

        """
        errors = []

        reporting_config = config.get("reporting", {})
        if not isinstance(reporting_config, dict):
            return ["reporting 必须是字典类型"]

        # 验证报告格式
        report_formats = reporting_config.get("formats", [])
        if report_formats:
            allowed_formats = ["html", "pdf", "excel", "json"]
            for fmt in report_formats:
                if fmt not in allowed_formats:
                    errors.append(f"不支持的报告格式: {fmt}，支持的格式: {allowed_formats}")

        return errors

    def _validate_momentum_params(self, params: Mapping[str, object]) -> list[str]:
        """验证动量策略参数"""
        errors = []

        momentum_range_rules: dict[str, dict[str, float | int]] = {
            "lookback_period": {"min": 1, "max": 252},
            "holding_period": {"min": 1, "max": 63},
            "top_n": {"min": 1},
        }

        errors.extend(self.field_validator.validate_numeric_ranges(params, momentum_range_rules))

        return errors

    def _validate_mean_reversion_params(self, params: Mapping[str, object]) -> list[str]:
        """验证均值回归策略参数"""
        errors = []

        mean_reversion_range_rules: dict[str, dict[str, float | int]] = {
            "window_size": {"min": 2, "max": 252},
            "threshold": {"min": 0},
            "exit_threshold": {"min": 0},
        }

        errors.extend(
            self.field_validator.validate_numeric_ranges(params, mean_reversion_range_rules)
        )

        return errors
