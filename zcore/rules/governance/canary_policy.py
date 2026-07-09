"""金丝雀发布策略模块

定义了金丝雀发布的评估和决策策略接口及实现
"""

from collections.abc import Mapping, Sequence

import pandas as pd

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _float_or_default(value: object, default: float) -> float:
    try:
        parsed = float(value) if isinstance(value, str | bytes | bytearray | int | float) else default
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed


def _float_or_none(value: object) -> float | None:
    try:
        return float(value) if isinstance(value, str | bytes | bytearray | int | float) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _json_rows(value: object) -> JsonRows:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes | bytearray):
        return []
    return [_json_dict(item) for item in value if isinstance(item, Mapping)]


class BaseCanaryPolicy:
    """金丝雀发布策略的基类。定义了评估挑战者策略和决策的接口。"""

    def __init__(self, config: Mapping[str, object]) -> None:
        self.config = dict(config)

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> JsonDict:
        """评估挑战者策略相对于冠军策略的表现。

        Args:
            champion_performance (pd.DataFrame): 冠军策略的历史表现数据，应包含'returns'列。
            challenger_performance (pd.DataFrame): 挑战者的歷史表现数据，应包含'returns'列。

        Returns:
            JsonDict: 包含评估结果的字典。

        """
        raise NotImplementedError

    def decide(self, evaluation_result: Mapping[str, object]) -> str:
        """根据评估结果,决定下一步的操作:PROMOTE, ROLLBACK, MAINTAIN。

        Args:
            evaluation_result (Mapping[str, object]): `evaluate` 方法返回的评估结果。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。

        """
        raise NotImplementedError


class SharpeRatioPolicy(BaseCanaryPolicy):
    """基于夏普比率差异的简单金丝雀发布策略。"""

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> JsonDict:
        champion_sharpe = self._calculate_sharpe(champion_performance)
        challenger_sharpe = self._calculate_sharpe(challenger_performance)
        return {
            "champion_sharpe": champion_sharpe,
            "challenger_sharpe": challenger_sharpe,
            "sharpe_diff": challenger_sharpe - champion_sharpe,
        }

    def decide(self, evaluation_result: Mapping[str, object]) -> str:
        sharpe_diff = _float_or_default(evaluation_result.get("sharpe_diff"), 0.0)
        promotion_threshold = _float_or_default(self.config.get("promotion_threshold"), 0.1)
        rollback_threshold = _float_or_default(self.config.get("rollback_threshold"), -0.05)

        if sharpe_diff > promotion_threshold:
            return "PROMOTE"
        if sharpe_diff < rollback_threshold:
            return "ROLLBACK"
        return "MAINTAIN"

    def _calculate_sharpe(self, performance: pd.DataFrame) -> float:
        """计算年化夏普比率"""
        if "returns" not in performance.columns:
            return 0.0

        # Assuming daily returns, 252 trading days
        daily_returns = performance["returns"]
        if daily_returns.std() == 0:
            return 0.0
        return (daily_returns.mean() / daily_returns.std()) * (252**0.5)


class MultiCriteriaPolicy(BaseCanaryPolicy):
    """基于多标准决策分析(MCDA)的金丝雀发布策略。

    评估多个KPI,根据权重和阈值进行决策。
    """

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> JsonDict:
        champion_kpis = self._calculate_all_kpis(champion_performance)
        challenger_kpis = self._calculate_all_kpis(challenger_performance)

        comparison: JsonDict = {}
        for kpi in champion_kpis:
            comparison[f"champion_{kpi}"] = champion_kpis[kpi]
            comparison[f"challenger_{kpi}"] = challenger_kpis[kpi]
            comparison[f"diff_{kpi}"] = challenger_kpis[kpi] - champion_kpis[kpi]

        return comparison

    def decide(self, evaluation_result: Mapping[str, object]) -> str:
        rules = _json_rows(self.config.get("rules", []))
        promotion_threshold = _float_or_default(self.config.get("promotion_score_threshold"), 1.0)
        rollback_threshold = _float_or_default(self.config.get("rollback_score_threshold"), 1.0)

        promotion_score = 0.0
        rollback_score = 0.0

        for rule in rules:
            kpi = rule.get("kpi")
            if not isinstance(kpi, str) or not kpi:
                continue
            diff_value = _float_or_none(evaluation_result.get(f"diff_{kpi}"))
            if diff_value is None:
                continue

            # 晋升规则检查
            promote_threshold = _float_or_none(rule.get("promote_if_greater_than"))
            if promote_threshold is not None and diff_value > promote_threshold:
                promotion_score += _float_or_default(rule.get("weight"), 1.0)

            # 降级规则检查
            rollback_limit = _float_or_none(rule.get("rollback_if_less_than"))
            if rollback_limit is not None and diff_value < rollback_limit:
                rollback_score += _float_or_default(rule.get("weight"), 1.0)

        if promotion_score >= promotion_threshold:
            return "PROMOTE"
        if rollback_score >= rollback_threshold:
            return "ROLLBACK"
        return "MAINTAIN"

    def _calculate_all_kpis(self, performance: pd.DataFrame) -> dict[str, float]:
        if performance.empty or "returns" not in performance.columns:
            return {"sharpe": 0.0, "sortino": 0.0, "max_drawdown": 0.0}

        returns = performance["returns"]

        # Sharpe Ratio
        sharpe = (returns.mean() / returns.std()) * (252**0.5) if returns.std() != 0 else 0.0

        # Sortino Ratio
        negative_returns = returns[returns < 0]
        downside_std = negative_returns.std()
        sortino = (returns.mean() / downside_std) * (252**0.5) if downside_std != 0 else 0.0

        # Max Drawdown
        cumulative = (1 + returns).cumprod()
        peak = cumulative.expanding(min_periods=1).max()
        drawdown = (cumulative - peak) / peak
        max_drawdown = drawdown.min()

        return {
            "sharpe": sharpe if pd.notna(sharpe) else 0.0,
            "sortino": sortino if pd.notna(sortino) else 0.0,
            "max_drawdown": max_drawdown if pd.notna(max_drawdown) else 0.0,
        }


class ContextualCanaryPolicy(BaseCanaryPolicy):
    """基于市场环境的金丝雀发布策略。

    该策略在评估时会考虑当前市场环境,根据不同环境下的表现来加权决策。
    """

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
        market_env: pd.DataFrame | None = None,
    ) -> JsonDict:
        """在不同市场环境下评估挑战者与冠军策略表现。

        Args:
            champion_performance (pd.DataFrame): 冠军策略表现,包含'returns'列。
            challenger_performance (pd.DataFrame): 挑战者表现,包含'returns'列。
            market_env (pd.DataFrame): 市场数据,包含'environment'列。

        Returns:
            JsonDict: 包含环境和具体表现的评估结果。

        """
        if market_env is None or market_env.empty:
            return {"error": "Market environment data not provided for ContextualCanaryPolicy"}

        # 合并表现数据与环境数据
        champ_perf_env = pd.merge(
            champion_performance,
            market_env,
            left_index=True,
            right_index=True,
            how="inner",
        )
        chall_perf_env = pd.merge(
            challenger_performance,
            market_env,
            left_index=True,
            right_index=True,
            how="inner",
        )

        results_by_env: JsonDict = {}
        for env in chall_perf_env["environment"].unique():
            champ_env_perf = champ_perf_env[champ_perf_env["environment"] == env]
            chall_env_perf = chall_perf_env[chall_perf_env["environment"] == env]

            results_by_env[str(env)] = {
                "challenger_sharpe": self._calculate_sharpe(chall_env_perf),
                "champion_sharpe": self._calculate_sharpe(champ_env_perf),
            }

        # 计算总体表现作为基准
        results_by_env["overall"] = {
            "overall_champion_sharpe": self._calculate_sharpe(champion_performance),
            "overall_challenger_sharpe": self._calculate_sharpe(challenger_performance),
        }

        return results_by_env

    def decide(self, evaluation_result: Mapping[str, object], current_context: str | None = None) -> str:
        """根据当前市场环境评估结果进行决策。

        Args:
            evaluation_result (Mapping[str, object]): `evaluate` 方法返回的评估结果。
            current_context (str): 当前市场环境。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。

        """
        if "error" in evaluation_result:
            return "MAINTAIN"  # or log an error

        promotion_threshold = _float_or_default(self.config.get("promotion_threshold"), 0.1)
        rollback_threshold = _float_or_default(self.config.get("rollback_threshold"), -0.05)

        # 优先使用当前特定环境
        if current_context and current_context in evaluation_result:
            context_res = _json_dict(evaluation_result[current_context])
            sharpe_diff = _float_or_default(
                context_res.get("challenger_sharpe"),
                0.0,
            ) - _float_or_default(context_res.get("champion_sharpe"), 0.0)
        else:
            # 如果没有当前参数,则退至总体表现
            overall_res = _json_dict(evaluation_result.get("overall", {}))
            sharpe_diff = _float_or_default(
                overall_res.get("overall_challenger_sharpe"),
                0.0,
            ) - _float_or_default(
                overall_res.get(
                "overall_champion_sharpe",
                ),
                0.0,
            )

        if sharpe_diff > promotion_threshold:
            return "PROMOTE"
        if sharpe_diff < rollback_threshold:
            return "ROLLBACK"
        return "MAINTAIN"

    def _calculate_sharpe(self, performance: pd.DataFrame) -> float:
        if (
            performance.empty
            or "returns" not in performance.columns
            or performance["returns"].std() == 0
        ):
            return 0.0
        return (performance["returns"].mean() / performance["returns"].std()) * (252**0.5)


class BayesianABPolicy(BaseCanaryPolicy):
    """使用贝叶斯A/B测试方法的金丝雀发布策略。

    该策略评估挑战者优于冠军的概率。
    """

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> JsonDict:
        """使用贝叶斯方法计算挑战者优于冠军的概率。

        Args:
            champion_performance (pd.DataFrame): 冠军策略表现,包含'returns'列。
            challenger_performance (pd.DataFrame): 挑战者表现,包含'returns'列。

        Returns:
            JsonDict: 包含贝叶斯评估结果的字典。

        """
        try:
            from scipy.stats import t
        except ImportError:
            # 如果scipy不可用，使用简化的方法
            champ_returns = (
                pd.to_numeric(champion_performance["returns"], errors="coerce")
                .dropna()
                .astype("float64")
            )
            chall_returns = (
                pd.to_numeric(challenger_performance["returns"], errors="coerce")
                .dropna()
                .astype("float64")
            )

            if champ_returns.empty or chall_returns.empty:
                return {"prob_challenger_is_better": 0.5, "expected_lift": 0.0}

            mean_c_fallback: float = float(champ_returns.mean())
            var_c_fallback: float = float(champ_returns.var())
            n_c_fallback: int = int(len(champ_returns))

            mean_ch_fallback: float = float(chall_returns.mean())
            var_ch_fallback: float = float(chall_returns.var())
            n_ch_fallback: int = int(len(chall_returns))

            # 简化版贝叶斯估计
            df = n_c_fallback + n_ch_fallback - 2
            pooled_var = (
                (n_c_fallback - 1) * var_c_fallback
                + (n_ch_fallback - 1) * var_ch_fallback
            ) / df
            se_diff = (pooled_var * (1 / n_c_fallback + 1 / n_ch_fallback)) ** 0.5

            if se_diff == 0:
                prob_better = 0.5 if mean_ch_fallback > mean_c_fallback else 0.0
            else:
                # 使用正态分布近似
                from math import erf, sqrt

                z_score = (mean_ch_fallback - mean_c_fallback) / se_diff
                prob_better = 0.5 * (1 + erf(z_score / sqrt(2)))

            expected_lift = (
                (mean_ch_fallback - mean_c_fallback) / abs(mean_c_fallback)
                if mean_c_fallback != 0
                else 0.0
            )

            return {"prob_challenger_is_better": prob_better, "expected_lift": expected_lift}

        champ_returns = (
            pd.to_numeric(champion_performance["returns"], errors="coerce")
            .dropna()
            .astype("float64")
        )
        chall_returns = (
            pd.to_numeric(challenger_performance["returns"], errors="coerce")
            .dropna()
            .astype("float64")
        )

        if champ_returns.empty or chall_returns.empty:
            return {"prob_challenger_is_better": 0.5, "expected_lift": 0.0}

        # 使用t分布作为先验,因为它对小样本更稳定
        mean_c: float = float(champ_returns.mean())
        var_c: float = float(champ_returns.var())
        n_c: int = int(len(champ_returns))

        mean_ch: float = float(chall_returns.mean())
        var_ch: float = float(chall_returns.var())
        n_ch: int = int(len(chall_returns))

        # 计算挑战者优于冠军的概率
        # 这是一个简单的估计,实际应用中可能需要更复杂的MCMC模拟
        df = n_c + n_ch - 2
        pooled_var = ((n_c - 1) * var_c + (n_ch - 1) * var_ch) / df
        se_diff = (pooled_var * (1 / n_c + 1 / n_ch)) ** 0.5

        if se_diff == 0:
            prob_better = 0.5 if mean_ch > mean_c else 0.0
        else:
            t_stat = (mean_ch - mean_c) / se_diff
            prob_better = 1 - t.cdf(0, df, loc=t_stat, scale=1)

        expected_lift = (mean_ch - mean_c) / abs(mean_c) if mean_c != 0 else 0.0

        return {"prob_challenger_is_better": prob_better, "expected_lift": expected_lift}

    def decide(self, evaluation_result: Mapping[str, object]) -> str:
        """根据贝叶斯做出决策。

        Args:
            evaluation_result (Mapping[str, object]): `evaluate` 方法返回的评估结果。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。

        """
        prob_better = _float_or_default(evaluation_result.get("prob_challenger_is_better"), 0.5)
        promotion_threshold = _float_or_default(
            self.config.get("promotion_threshold"),
            0.95,
        )  # 95% 概率优于冠军
        rollback_threshold = _float_or_default(self.config.get("rollback_threshold"), 0.5)

        if prob_better > promotion_threshold:
            return "PROMOTE"
        if prob_better < rollback_threshold:
            return "ROLLBACK"
        return "MAINTAIN"
