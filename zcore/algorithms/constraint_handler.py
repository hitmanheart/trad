"""进化约束处理器模块

确保进化过程中生成的策略满足业务约束,包括风险约束、仓位约束和交易频率约束。
"""

from collections.abc import Mapping
from typing import TypedDict

import numpy as np

JsonDict = dict[str, object]
NumericMetrics = Mapping[str, float]


class ViolationRecord(TypedDict):
    violations: list[str]
    details: JsonDict
    metrics: JsonDict
    params: JsonDict | None


def _float_or_default(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    return default


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


class ConstraintHandler:
    """进化约束处理器.

    确保进化过程中生成的策略满足业务约束:
    1. 风险约束 (max_drawdown, var_95, sharpe_ratio)
    2. 仓位约束 (max_position_size, max_concentration)
    3. 交易频率约束 (min_holding_period, max_turnover)
    4. 收益约束 (min_annualized_return)

    设计理念:
    - 硬约束: 违反则直接淘汰策略
    - 软约束: 违反则降低适应度评分
    - 修复机制: 尝试修复可修复的违规参数
    """

    def __init__(
        self,
        constraints: Mapping[str, float] | None = None,
        use_repair: bool = True,
        violation_penalty: float = 0.5,
    ) -> None:
        """初始化约束处理器.

        Args:
            constraints: 约束配置字典, 包括:
                - max_drawdown: 最大回撤 (default: 0.25)
                - max_position_size: 单个仓位上限 (default: 0.30)
                - max_concentration: 集中度上限 (default: 0.50)
                - min_sharpe_ratio: 最小夏普比率 (default: 0.5)
                - max_turnover: 最大换手率 (default: 5.0)
                - min_holding_period: 最小持仓周期(天) (default: 1)
                - min_annualized_return: 最小年化收益率 (default: -0.10)
                - var_95_threshold: VaR 95%阈值 (default: -0.10)
            use_repair: 是否启用参数修复
            violation_penalty: 违规惩罚系数 (0.0-1.0)

        """
        self.use_repair = use_repair
        self.violation_penalty = violation_penalty

        # 默认约束
        default_constraints: dict[str, float] = {
            "max_drawdown": 0.25,  # 最大回撤25%
            "max_position_size": 0.30,  # 单仓位30%
            "max_concentration": 0.50,  # 前5大持仓50%
            "min_sharpe_ratio": 0.5,  # 最小夏普比率0.5
            "max_turnover": 5.0,  # 年化换手率5倍
            "min_holding_period": 1,  # 最小持仓1天
            "min_annualized_return": -0.10,  # 最小年化收益-10%
            "var_95_threshold": -0.10,  # VaR 95% > -10%
        }

        self.constraints: dict[str, float] = {**default_constraints, **(constraints or {})}

        # 违规记录
        self.violation_history: list[ViolationRecord] = []

    def is_valid(
        self,
        strategy_metrics: NumericMetrics,
        strategy_params: NumericMetrics | None = None,
    ) -> tuple[bool, list[str], JsonDict]:
        """检查策略是否满足约束.

        Args:
            strategy_metrics: 策略性能指标, 包括:
                - max_drawdown: 最大回撤
                - sharpe_ratio: 夏普比率
                - annualized_return: 年化收益率
                - turnover_rate: 换手率
                - avg_holding_period: 平均持仓周期
                - var_95: VaR 95%
            strategy_params: 策略参数 (可选), 包括:
                - position_size: 仓位大小
                - concentration: 集中度

        Returns:
            (is_valid, violations, details)
                - is_valid: 是否满足所有约束
                - violations: 违规项列表
                - details: 详细违规信息

        """
        violations: list[str] = []
        details: JsonDict = {}

        # 1. 风险约束检查
        max_drawdown = strategy_metrics.get("max_drawdown", 0.0)
        if max_drawdown > self.constraints["max_drawdown"]:
            violations.append("max_drawdown_exceeded")
            details["max_drawdown"] = {
                "actual": max_drawdown,
                "limit": self.constraints["max_drawdown"],
                "excess": max_drawdown - self.constraints["max_drawdown"],
            }

        sharpe_ratio = strategy_metrics.get("sharpe_ratio", 0.0)
        if sharpe_ratio < self.constraints["min_sharpe_ratio"]:
            violations.append("sharpe_ratio_too_low")
            details["sharpe_ratio"] = {
                "actual": sharpe_ratio,
                "min_required": self.constraints["min_sharpe_ratio"],
                "deficit": self.constraints["min_sharpe_ratio"] - sharpe_ratio,
            }

        var_95 = strategy_metrics.get("var_95", 0.0)
        if var_95 < self.constraints["var_95_threshold"]:
            violations.append("var_95_exceeded")
            details["var_95"] = {
                "actual": var_95,
                "threshold": self.constraints["var_95_threshold"],
                "excess": self.constraints["var_95_threshold"] - var_95,
            }

        # 2. 收益约束检查
        annualized_return = strategy_metrics.get("annualized_return", 0.0)
        if annualized_return < self.constraints["min_annualized_return"]:
            violations.append("return_too_low")
            details["annualized_return"] = {
                "actual": annualized_return,
                "min_required": self.constraints["min_annualized_return"],
                "deficit": self.constraints["min_annualized_return"] - annualized_return,
            }

        # 3. 仓位约束检查 (如果提供了策略参数)
        if strategy_params:
            position_size = strategy_params.get("position_size", 0.0)
            if position_size > self.constraints["max_position_size"]:
                violations.append("position_size_exceeded")
                details["position_size"] = {
                    "actual": position_size,
                    "limit": self.constraints["max_position_size"],
                    "excess": position_size - self.constraints["max_position_size"],
                }

            concentration = strategy_params.get("concentration", 0.0)
            if concentration > self.constraints["max_concentration"]:
                violations.append("concentration_exceeded")
                details["concentration"] = {
                    "actual": concentration,
                    "limit": self.constraints["max_concentration"],
                    "excess": concentration - self.constraints["max_concentration"],
                }

        # 4. 交易频率约束检查
        turnover_rate = strategy_metrics.get("turnover_rate", 0.0)
        if turnover_rate > self.constraints["max_turnover"]:
            violations.append("turnover_exceeded")
            details["turnover_rate"] = {
                "actual": turnover_rate,
                "limit": self.constraints["max_turnover"],
                "excess": turnover_rate - self.constraints["max_turnover"],
            }

        avg_holding_period = strategy_metrics.get("avg_holding_period", float("inf"))
        if avg_holding_period < self.constraints["min_holding_period"]:
            violations.append("holding_period_too_short")
            details["avg_holding_period"] = {
                "actual": avg_holding_period,
                "min_required": self.constraints["min_holding_period"],
                "deficit": self.constraints["min_holding_period"] - avg_holding_period,
            }

        # 记录违规历史
        if violations:
            self.violation_history.append(
                {
                    "violations": violations,
                    "details": details,
                    "metrics": dict(strategy_metrics),
                    "params": dict(strategy_params) if strategy_params else None,
                }
            )

        is_valid = len(violations) == 0

        return is_valid, violations, details

    def repair_strategy(
        self,
        strategy_params: JsonDict,
        violations: list[str],
        details: Mapping[str, object],
    ) -> tuple[JsonDict, bool]:
        """修复违反约束的策略参数.

        注意: 只能修复参数相关的违规 (仓位、集中度等)
        无法修复性能相关的违规 (夏普、回撤等)

        Args:
            strategy_params: 策略参数
            violations: 违规项列表
            details: 违规详情

        Returns:
            (repaired_params, success)
                - repaired_params: 修复后的参数
                - success: 是否成功修复所有可修复的违规

        """
        if not self.use_repair:
            return strategy_params.copy(), False

        repaired_params = strategy_params.copy()
        repairable_violations = []
        unrepairable_violations = []

        for violation in violations:
            if violation in ["position_size_exceeded", "concentration_exceeded"]:
                repairable_violations.append(violation)
            else:
                unrepairable_violations.append(violation)

        # 修复仓位超限
        if "position_size_exceeded" in repairable_violations:
            # 将仓位调整到限制的90% (留出安全边际)
            repaired_params["position_size"] = self.constraints["max_position_size"] * 0.9

        # 修复集中度超限
        if "concentration_exceeded" in repairable_violations:
            # 将集中度调整到限制的90%
            repaired_params["concentration"] = self.constraints["max_concentration"] * 0.9

        success = len(repairable_violations) > 0 and len(unrepairable_violations) == 0

        return repaired_params, success

    def calculate_penalty_fitness(
        self,
        original_fitness: float,
        violations: list[str],
        details: Mapping[str, object],
    ) -> float:
        """计算惩罚后的适应度.

        根据违规程度对适应度进行惩罚:
        - 轻微违规: 降低10-30%
        - 中等违规: 降低30-60%
        - 严重违规: 降低60-90%

        Args:
            original_fitness: 原始适应度
            violations: 违规项列表
            details: 违规详情

        Returns:
            惩罚后的适应度

        """
        if not violations:
            return original_fitness

        # 计算违规严重程度
        severity_scores = []

        for violation in violations:
            if violation not in details:
                continue

            violation_detail = _mapping_or_empty(details[violation])

            if "excess" in violation_detail:
                # 超限类违规: excess / limit
                limit = _float_or_default(violation_detail.get("limit"))
                if limit > 0:
                    severity = _float_or_default(violation_detail.get("excess")) / limit
                else:
                    severity = 1.0
            elif "deficit" in violation_detail:
                # 不足类违规: deficit / min_required
                min_required = _float_or_default(violation_detail.get("min_required"))
                if min_required > 0:
                    severity = _float_or_default(violation_detail.get("deficit")) / abs(
                        min_required
                    )
                else:
                    severity = 1.0
            else:
                severity = 1.0

            severity_scores.append(severity)

        if not severity_scores:
            return original_fitness

        # 计算平均严重程度
        avg_severity = float(np.mean(severity_scores))

        # 根据严重程度计算惩罚系数
        # severity = 0: penalty_factor = 1.0 (无惩罚)
        # severity = 1: penalty_factor = 1 - violation_penalty
        # severity > 1: penalty_factor = max(0.1, 1 - violation_penalty * severity)
        penalty_factor = max(0.1, 1.0 - self.violation_penalty * avg_severity)

        penalized_fitness = original_fitness * penalty_factor

        return float(penalized_fitness)

    def get_violation_summary(self) -> JsonDict:
        """获取违规统计摘要.

        Returns:
            统计摘要字典, 包括:
                - total_violations: 总违规次数
                - violation_types: 各类型违规次数
                - most_common_violation: 最常见的违规类型
                - avg_violations_per_strategy: 平均每个策略的违规数

        """
        if not self.violation_history:
            return {
                "total_violations": 0,
                "violation_types": {},
                "most_common_violation": None,
                "avg_violations_per_strategy": 0.0,
            }

        # 统计违规类型
        violation_counts: dict[str, int] = {}
        total_violations = 0

        for record in self.violation_history:
            for violation in record["violations"]:
                violation_counts[violation] = violation_counts.get(violation, 0) + 1
                total_violations += 1

        # 找出最常见的违规
        most_common_violation = (
            max(violation_counts, key=lambda violation: violation_counts[violation])
            if violation_counts
            else None
        )

        return {
            "total_violations": total_violations,
            "total_strategies_checked": len(self.violation_history),
            "violation_types": violation_counts,
            "most_common_violation": most_common_violation,
            "avg_violations_per_strategy": total_violations / len(self.violation_history)
            if self.violation_history
            else 0.0,
        }

    def reset(self) -> None:
        """重置违规历史记录."""
        self.violation_history = []

    def get_violation_history(self) -> list[ViolationRecord]:
        """获取完整的违规历史记录.

        Returns:
            历史记录列表

        """
        return list(self.violation_history)

    def update_constraints(self, new_constraints: Mapping[str, float]) -> None:
        """更新约束配置.

        Args:
            new_constraints: 新的约束配置

        """
        self.constraints.update(new_constraints)
