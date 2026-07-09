"""阈值映射器

统一处理策略阈值相关的映射逻辑
替代原有的env_threshold_mapper等实现
"""

import logging
from collections.abc import Mapping
from typing import Protocol, TypedDict

import numpy as np

from .config_manager import JsonDict, MappingConfigManager
from .exceptions import MappingError, MappingNotFoundError

logger = logging.getLogger(__name__)


class Scaler(Protocol):
    def fit(self, x: object) -> object: ...

    def transform(self, x: object) -> object: ...


class ScalerFactory(Protocol):
    def __call__(self) -> Scaler: ...


class MinMaxScalerFactory(Protocol):
    def __call__(self, feature_range: tuple[float, float] = (0.0, 1.0)) -> Scaler: ...


class ThresholdValidationResult(TypedDict):
    valid: bool
    violations: list[str]
    warnings: list[str]


def _json_dict(value: object, *, config_name: str) -> JsonDict:
    if not isinstance(value, Mapping):
        raise MappingError(f"阈值配置 '{config_name}' 必须是字典")
    return {str(key): item for key, item in value.items()}


def _float_or_default(value: object, default: float = 0.0) -> float:
    if isinstance(value, int | float | str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _int_or_default(value: object, default: int = 0) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, float | str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _rule_rows(value: object, *, config_name: str) -> list[JsonDict]:
    if not isinstance(value, list):
        raise MappingError(f"阈值配置 '{config_name}' 必须是列表")
    return [_json_dict(item, config_name=f"{config_name}[]") for item in value]


def _target_range(value: object) -> tuple[float, float]:
    if isinstance(value, list | tuple) and len(value) >= 2:
        return (_float_or_default(value[0], 0.0), _float_or_default(value[1], 1.0))
    return (0.0, 1.0)


def _load_sklearn_preprocessors() -> tuple[ScalerFactory, MinMaxScalerFactory, ScalerFactory]:
    """按需导入 sklearn 预处理器。

    轻量字段映射、统一映射导入不应被阈值缩放依赖阻断；
    真正执行 scaled 规则时，再显式要求 sklearn 可用。
    """

    try:
        from sklearn.preprocessing import MinMaxScaler, RobustScaler, StandardScaler
    except ModuleNotFoundError as e:
        raise MappingError(
            "ThresholdMapper 的 scaled 规则依赖 sklearn.preprocessing，请安装 sklearn 后重试。",
        ) from e
    return StandardScaler, MinMaxScaler, RobustScaler


class ThresholdMapper:
    """阈值映射器"""

    def __init__(self, config_manager: MappingConfigManager | None = None) -> None:
        """初始化阈值映射器

        Args:
            config_manager: 配置管理器实例, 如果为None则创建新实例

        """
        self.config_manager = config_manager or MappingConfigManager()
        self._threshold_config = self.config_manager.get_config("thresholds")
        self._scalers: dict[str, Scaler] = {}  # 缓存已训练的缩放器
        logger.info("阈值映射器初始化完成")

    def map_environment_to_threshold(
        self,
        env_indicators: dict[str, float],
        strategy: str = "default",
    ) -> dict[str, float]:
        """将环境指标映射到策略阈值

        Args:
            env_indicators: 环境指标字典
            strategy: 策略名称

        Returns:
            映射后的阈值字典

        Raises:
            MappingNotFoundError: 找不到对应的映射配置
            MappingError: 映射过程中的错误

        """
        try:
            # 获取策略配置
            if strategy not in self._threshold_config:
                raise MappingNotFoundError(f"不支持的策略: {strategy}")

            strategy_config = _json_dict(
                self._threshold_config[strategy],
                config_name=f"thresholds.{strategy}",
            )
            mapping_rules = _json_dict(
                strategy_config["mapping_rules"],
                config_name=f"thresholds.{strategy}.mapping_rules",
            )

            # 执行映射
            thresholds: dict[str, float] = {}

            for threshold_name, rule in mapping_rules.items():
                threshold_value = self._apply_mapping_rule(
                    env_indicators,
                    _json_dict(
                        rule,
                        config_name=f"thresholds.{strategy}.mapping_rules.{threshold_name}",
                    ),
                    threshold_name,
                )
                thresholds[str(threshold_name)] = threshold_value

            # 应用约束
            thresholds = self._apply_constraints(thresholds, strategy_config)

            logger.info(
                "成功映射环境指标到阈值, 策略: %s, 输入指标数: %s, 输出阈值数: %s",
                strategy,
                len(env_indicators),
                len(thresholds),
            )

            return thresholds

        except (MappingNotFoundError, MappingError, KeyError, TypeError, ValueError) as e:
            logger.error("映射环境指标到阈值失败: %s", e)
            raise MappingError(f"映射环境指标到阈值失败: {e}", source=strategy) from e

    def _apply_mapping_rule(
        self,
        env_indicators: dict[str, float],
        rule: Mapping[str, object],
        threshold_name: str,
    ) -> float:
        """应用映射规则

        Args:
            env_indicators: 环境指标
            rule: 映射规则
            threshold_name: 阈值名称

        Returns:
            计算得到的阈值

        """
        rule_type = str(rule.get("type", "linear"))

        if rule_type == "linear":
            return self._apply_linear_rule(env_indicators, rule)
        if rule_type == "polynomial":
            return self._apply_polynomial_rule(env_indicators, rule)
        if rule_type == "piecewise":
            return self._apply_piecewise_rule(env_indicators, rule)
        if rule_type == "scaled":
            return self._apply_scaled_rule(env_indicators, rule, threshold_name)
        if rule_type == "conditional":
            return self._apply_conditional_rule(env_indicators, rule)
        raise MappingError(f"不支持的映射规则类型: {rule_type}")

    def _apply_linear_rule(self, env_indicators: dict[str, float], rule: Mapping[str, object]) -> float:
        """应用线性映射规则

        Args:
            env_indicators: 环境指标
            rule: 线性规则配置

        Returns:
            线性映射结果

        """
        base_value = _float_or_default(rule.get("base", 0.0))
        coefficients = _json_dict(rule.get("coefficients", {}), config_name="linear.coefficients")

        result = base_value

        for indicator, coeff in coefficients.items():
            if indicator in env_indicators:
                result += _float_or_default(coeff) * env_indicators[indicator]
            else:
                logger.warning("环境指标 %s 不存在, 跳过", indicator)

        return result

    def _apply_polynomial_rule(
        self,
        env_indicators: dict[str, float],
        rule: Mapping[str, object],
    ) -> float:
        """应用多项式映射规则

        Args:
            env_indicators: 环境指标
            rule: 多项式规则配置

        Returns:
            多项式映射结果

        """
        base_value = _float_or_default(rule.get("base", 0.0))
        terms = _rule_rows(rule.get("terms", []), config_name="polynomial.terms")

        result = base_value

        for term in terms:
            indicator = str(term["indicator"])
            power = _float_or_default(term.get("power", 1.0), 1.0)
            coefficient = _float_or_default(term.get("coefficient", 1.0), 1.0)

            if indicator in env_indicators:
                result += coefficient * (env_indicators[indicator] ** power)
            else:
                logger.warning("环境指标 %s 不存在, 跳过项", indicator)

        return result

    def _apply_piecewise_rule(
        self,
        env_indicators: dict[str, float],
        rule: Mapping[str, object],
    ) -> float:
        """应用分段映射规则

        Args:
            env_indicators: 环境指标
            rule: 分段规则配置

        Returns:
            分段映射结果

        """
        indicator = str(rule["indicator"])
        segments = _rule_rows(rule["segments"], config_name="piecewise.segments")
        default_value = _float_or_default(rule.get("default", 0.0))

        if indicator not in env_indicators:
            logger.warning("环境指标 %s 不存在, 使用默认值", indicator)
            return default_value

        value = env_indicators[indicator]

        for segment in segments:
            min_val = _float_or_default(segment.get("min", float("-inf")), float("-inf"))
            max_val = _float_or_default(segment.get("max", float("inf")), float("inf"))

            if min_val <= value < max_val:
                # 可以是固定值或线性插值
                if "value" in segment:
                    return _float_or_default(segment["value"])
                if "linear" in segment:
                    linear_config = _json_dict(segment["linear"], config_name="piecewise.segment.linear")
                    slope = _float_or_default(linear_config["slope"])
                    intercept = _float_or_default(linear_config["intercept"])
                    return slope * value + intercept

        return default_value

    def _apply_scaled_rule(
        self,
        env_indicators: dict[str, float],
        rule: Mapping[str, object],
        threshold_name: str,
    ) -> float:
        """应用缩放映射规则

        Args:
            env_indicators: 环境指标
            rule: 缩放规则配置
            threshold_name: 阈值名称（用于缓存缩放器）

        Returns:
            缩放映射结果

        """
        indicator = str(rule["indicator"])
        scaler_type = str(rule.get("scaler", "standard"))
        target_range = _target_range(rule.get("target_range", [0.0, 1.0]))

        if indicator not in env_indicators:
            logger.warning("环境指标 %s 不存在, 使用默认值", indicator)
            return _float_or_default(rule.get("default", 0.0))

        # 获取或创建缩放器
        scaler_key = f"{threshold_name}_{indicator}_{scaler_type}"

        if scaler_key not in self._scalers:
            StandardScaler, MinMaxScaler, RobustScaler = _load_sklearn_preprocessors()
            if scaler_type == "standard":
                self._scalers[scaler_key] = StandardScaler()
            elif scaler_type == "minmax":
                self._scalers[scaler_key] = MinMaxScaler(feature_range=target_range)
            elif scaler_type == "robust":
                self._scalers[scaler_key] = RobustScaler()
            else:
                raise MappingError(f"不支持的缩放器类型: {scaler_type}")

        scaler = self._scalers[scaler_key]
        value = env_indicators[indicator]

        # 如果缩放器未拟合, 需要先拟合
        if not hasattr(scaler, "scale_") or scaler.scale_ is None:
            logger.warning("缩放器 %s 未拟合, 使用单个值进行拟合", scaler_key)
            # 使用当前值和一些假设的范围进行拟合
            sample_data = np.array([[value * 0.5], [value], [value * 1.5]])
            scaler.fit(sample_data)

        # 应用缩放
        scaled_value = float(np.asarray(scaler.transform([[value]]), dtype=float)[0][0])

        # 如果是标准缩放器, 需要映射到目标范围
        if scaler_type == "standard":
            # 将标准化结果映射到目标范围
            # 假设标准化后的值在[-3, 3]范围内
            normalized = (scaled_value + 3) / 6  # 映射到[0, 1]
            scaled_value = target_range[0] + normalized * (target_range[1] - target_range[0])

        return float(scaled_value)

    def _apply_conditional_rule(
        self,
        env_indicators: dict[str, float],
        rule: Mapping[str, object],
    ) -> float:
        """应用条件映射规则

        Args:
            env_indicators: 环境指标
            rule: 条件规则配置

        Returns:
            条件映射结果

        """
        conditions = _rule_rows(rule["conditions"], config_name="conditional.conditions")
        default_value = _float_or_default(rule.get("default", 0.0))

        for condition in conditions:
            if self._evaluate_condition(
                env_indicators,
                _json_dict(condition["if"], config_name="conditional.condition.if"),
            ):
                return _float_or_default(condition["then"])

        return default_value

    def _evaluate_condition(
        self,
        env_indicators: dict[str, float],
        condition: Mapping[str, object],
    ) -> bool:
        """评估条件

        Args:
            env_indicators: 环境指标
            condition: 条件配置

        Returns:
            条件是否满足

        """
        indicator = str(condition["indicator"])
        operator = str(condition["operator"])
        value = _float_or_default(condition["value"])

        if indicator not in env_indicators:
            return False

        indicator_value = env_indicators[indicator]

        if operator == ">":
            return indicator_value > value
        if operator == ">=":
            return indicator_value >= value
        if operator == "<":
            return indicator_value < value
        if operator == "<=":
            return indicator_value <= value
        if operator == "==":
            return abs(indicator_value - value) < 1e-9
        if operator == "!=":
            return abs(indicator_value - value) >= 1e-9
        raise MappingError(f"不支持的条件操作符: {operator}")

    def _apply_constraints(
        self,
        thresholds: dict[str, float],
        strategy_config: Mapping[str, object],
    ) -> dict[str, float]:
        """应用阈值约束

        Args:
            thresholds: 原始阈值
            strategy_config: 策略配置

        Returns:
            应用约束后的阈值

        """
        constraints = _json_dict(strategy_config.get("constraints", {}), config_name="constraints")

        for threshold_name, value in thresholds.items():
            if threshold_name in constraints:
                constraint = _json_dict(
                    constraints[threshold_name],
                    config_name=f"constraints.{threshold_name}",
                )

                # 应用最小值约束
                if "min" in constraint:
                    value = max(value, _float_or_default(constraint["min"]))

                # 应用最大值约束
                if "max" in constraint:
                    value = min(value, _float_or_default(constraint["max"]))

                # 应用精度约束
                if "precision" in constraint:
                    precision = _int_or_default(constraint["precision"])
                    value = round(value, precision)

                thresholds[threshold_name] = value

        return thresholds

    def fit_scaler(
        self,
        data: dict[str, list[float]],
        threshold_name: str,
        indicator: str,
        scaler_type: str = "standard",
    ) -> None:
        """拟合缩放器

        Args:
            data: 历史数据
            threshold_name: 阈值名称
            indicator: 指标名称
            scaler_type: 缩放器类型

        """
        if indicator not in data:
            raise MappingError(f"数据中不存在指标: {indicator}")

        scaler_key = f"{threshold_name}_{indicator}_{scaler_type}"
        StandardScaler, MinMaxScaler, RobustScaler = _load_sklearn_preprocessors()

        if scaler_type == "standard":
            scaler = StandardScaler()
        elif scaler_type == "minmax":
            scaler = MinMaxScaler()
        elif scaler_type == "robust":
            scaler = RobustScaler()
        else:
            raise MappingError(f"不支持的缩放器类型: {scaler_type}")

        # 拟合缩放器
        values = np.array(data[indicator]).reshape(-1, 1)
        scaler.fit(values)

        self._scalers[scaler_key] = scaler
        logger.info("成功拟合缩放器: %s", scaler_key)

    def get_supported_strategies(self) -> list[str]:
        """获取支持的策略列表

        Returns:
            支持的策略列表

        """
        return list(self._threshold_config.keys())

    def get_strategy_config(self, strategy: str) -> JsonDict:
        """获取策略配置

        Args:
            strategy: 策略名称

        Returns:
            策略配置字典

        """
        if strategy not in self._threshold_config:
            raise MappingNotFoundError(f"不支持的策略: {strategy}")

        return _json_dict(
            self._threshold_config[strategy],
            config_name=f"thresholds.{strategy}",
        ).copy()

    def validate_thresholds(
        self,
        thresholds: dict[str, float],
        strategy: str,
    ) -> ThresholdValidationResult:
        """验证阈值

        Args:
            thresholds: 阈值字典
            strategy: 策略名称

        Returns:
            验证结果

        """
        if strategy not in self._threshold_config:
            raise MappingNotFoundError(f"不支持的策略: {strategy}")

        strategy_config = _json_dict(
            self._threshold_config[strategy],
            config_name=f"thresholds.{strategy}",
        )
        constraints = _json_dict(strategy_config.get("constraints", {}), config_name="constraints")

        valid = True
        violations: list[str] = []
        warnings: list[str] = []

        for threshold_name, value in thresholds.items():
            if threshold_name in constraints:
                constraint = _json_dict(
                    constraints[threshold_name],
                    config_name=f"constraints.{threshold_name}",
                )

                # 检查最小值约束
                if "min" in constraint and value < _float_or_default(constraint["min"]):
                    valid = False
                    violations.append(
                        f"{threshold_name} 值 {value} 小于最小值 {constraint['min']}",
                    )

                # 检查最大值约束
                if "max" in constraint and value > _float_or_default(constraint["max"]):
                    valid = False
                    violations.append(
                        f"{threshold_name} 值 {value} 大于最大值 {constraint['max']}",
                    )

        return {"valid": valid, "violations": violations, "warnings": warnings}
