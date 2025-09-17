from typing import Any

import pandas as pd


class BaseCanaryPolicy:
    """
    灰度发布策略的基类，定义了评估挑战者策略表现和决策的接口。
    """

    def __init__(self, config: dict[str, Any]):
        self.config = config

    def evaluate(
        self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame
    ) -> dict[str, Any]:
        """
        评估挑战者策略相对于冠军策略的表现。

        Args:
            champion_performance (pd.DataFrame): 冠军策略的历史表现数据。
            challenger_performance (pd.DataFrame): 挑战者策略的历史表现数据。
            需要包含 'returns' 列。

        Returns:
            Dict[str, Any]: 包含评估结果的字典。
        """
        raise NotImplementedError

    def decide(self, evaluation_result: dict[str, Any]) -> str:
        """
        根据评估结果，决定下一步的操作（PROMOTE, ROLLBACK, MAINTAIN）。

        Args:
            evaluation_result (Dict[str, Any]): `evaluate` 方法返回的评估结果。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。
        """
        raise NotImplementedError


class SharpeRatioPolicy(BaseCanaryPolicy):
    """
    基于夏普比率差异的简单灰度发布策略。
    """

    def evaluate(
        self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame
    ) -> dict[str, Any]:
        champion_sharpe = self._calculate_sharpe(champion_performance)
        challenger_sharpe = self._calculate_sharpe(challenger_performance)
        return {
            "champion_sharpe": champion_sharpe,
            "challenger_sharpe": challenger_sharpe,
            "sharpe_diff": challenger_sharpe - champion_sharpe,
        }

    def decide(self, evaluation_result: dict[str, Any]) -> str:
        sharpe_diff = evaluation_result.get("sharpe_diff", 0)
        promotion_threshold = self.config.get("promotion_threshold", 0.1)
        rollback_threshold = self.config.get("rollback_threshold", -0.05)
        if sharpe_diff > promotion_threshold:
            return "PROMOTE"
        elif sharpe_diff < rollback_threshold:
            return "ROLLBACK"
        else:
            return "MAINTAIN"

    def _calculate_sharpe(self, performance: pd.DataFrame) -> float:
        """计算年化夏普比率"""
        if performance.empty or "returns" not in performance.columns:
            return 0.0
        # Assuming daily returns, 252 trading days
        daily_returns = performance["returns"]
        if daily_returns.std() == 0:
            return 0.0
        return (daily_returns.mean() / daily_returns.std()) * (252**0.5)


class MultiCriteriaPolicy(BaseCanaryPolicy):
    """
    基于多标准决策分析 (MCDA) 的灰度发布策略。
    评估多个KPI，并根据权重和阈值进行决策。
    """

    def evaluate(
        self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame
    ) -> dict[str, Any]:
        champion_kpis = self._calculate_all_kpis(champion_performance)
        challenger_kpis = self._calculate_all_kpis(challenger_performance)

        comparison = {}
        for kpi in champion_kpis:
            comparison[f"champion_{kpi}"] = champion_kpis[kpi]
            comparison[f"challenger_{kpi}"] = challenger_kpis[kpi]
            comparison[f"diff_{kpi}"] = challenger_kpis[kpi] - champion_kpis[kpi]

        return comparison

    def decide(self, evaluation_result: dict[str, Any]) -> str:
        rules = self.config.get("rules", [])
        promotion_threshold = self.config.get("promotion_score_threshold", 1)
        rollback_threshold = self.config.get("rollback_score_threshold", 1)

        promotion_score = 0
        rollback_score = 0

        for rule in rules:
            kpi = rule.get("kpi")
            diff_value = evaluation_result.get(f"diff_{kpi}")
            if diff_value is None:
                continue

            # 晋升规则检查
            if "promote_if_greater_than" in rule and diff_value > rule["promote_if_greater_than"]:
                promotion_score += rule.get("weight", 1)

            # 回滚规则检查
            if "rollback_if_less_than" in rule and diff_value < rule["rollback_if_less_than"]:
                rollback_score += rule.get("weight", 1)

        if promotion_score >= promotion_threshold:
            return "PROMOTE"
        elif rollback_score >= rollback_threshold:
            return "ROLLBACK"
        else:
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
    """
    基于市场环境的灰度发布策略。
    该策略在评估时会考虑当前的市场环境，并根据不同环境下的表现来加权决策。
    """

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
        market_env: pd.DataFrame = None,
    ) -> dict[str, Any]:
        """
        在不同市场环境下评估挑战者与冠军策略的表现。

        Args:
            champion_performance (pd.DataFrame): 冠军策略表现，需要 'returns' 列。
            challenger_performance (pd.DataFrame): 挑战者策略表现，需要 'returns' 列。
            market_env (pd.DataFrame): 市场环境数据，需要 'environment' 列。

        Returns:
            Dict[str, Any]: 包含分环境和总体表现的评估结果。
        """
        if market_env is None or market_env.empty:
            return {"error": "Market environment data not provided for ContextualCanaryPolicy"}

        # 合并表现数据和环境数据
        champ_perf_env = pd.merge(
            champion_performance, market_env, left_index=True, right_index=True, how="inner"
        )
        chall_perf_env = pd.merge(
            challenger_performance, market_env, left_index=True, right_index=True, how="inner"
        )

        results_by_env = {}
        for env in chall_perf_env["environment"].unique():
            champ_env_perf = champ_perf_env[champ_perf_env["environment"] == env]
            chall_env_perf = chall_perf_env[chall_perf_env["environment"] == env]
            results_by_env[env] = {
                "challenger_sharpe": self._calculate_sharpe(chall_env_perf),
                "champion_sharpe": self._calculate_sharpe(champ_env_perf),
            }

        # 计算总体表现作为参考
        results_by_env["overall"] = {
            "overall_champion_sharpe": self._calculate_sharpe(champion_performance),
            "overall_challenger_sharpe": self._calculate_sharpe(challenger_performance),
        }
        return results_by_env

    def decide(self, evaluation_result: dict[str, Any], current_context: str | None = None) -> str:
        """
        根据当前市场环境和评估结果进行决策。

        Args:
            evaluation_result (Dict[str, Any]): `evaluate` 方法的返回结果。
            current_context (str): 当前的市场环境。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。
        """
        if "error" in evaluation_result:
            return "MAINTAIN"  # or log an error

        promotion_threshold = self.config.get("promotion_threshold", 0.1)
        rollback_threshold = self.config.get("rollback_threshold", -0.05)

        # 优先使用当前环境的特定规则
        if current_context and current_context in evaluation_result:
            context_res = evaluation_result[current_context]
            sharpe_diff = context_res["challenger_sharpe"] - context_res["champion_sharpe"]
        else:
            # 如果没有当前环境的数据，则退回至总体表现
            overall_res = evaluation_result.get("overall", {})
            sharpe_diff = overall_res.get("overall_challenger_sharpe", 0) - overall_res.get(
                "overall_champion_sharpe", 0
            )

        if sharpe_diff > promotion_threshold:
            return "PROMOTE"
        elif sharpe_diff < rollback_threshold:
            return "ROLLBACK"
        else:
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
    """
    使用贝叶斯A/B测试方法的灰度发布策略。
    该策略评估挑战者策略优于冠军策略的概率。
    """

    def evaluate(
        self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame
    ) -> dict[str, Any]:
        """
        使用贝叶斯方法计算挑战者优于冠军的概率。

        Args:
            champion_performance (pd.DataFrame): 冠军策略表现，需要 'returns' 列。
            challenger_performance (pd.DataFrame): 挑战者策略表现，需要 'returns' 列。

        Returns:
            Dict[str, Any]: 包含贝叶斯分析结果的字典。
        """
        from scipy.stats import t

        champ_returns = champion_performance["returns"]
        chall_returns = challenger_performance["returns"]

        if champ_returns.empty or chall_returns.empty:
            return {"prob_challenger_is_better": 0.5, "expected_lift": 0.0}

        # 使用 t 分布作为先验，因为它对小样本更鲁棒
        mean_c, var_c, n_c = champ_returns.mean(), champ_returns.var(), len(champ_returns)
        mean_ch, var_ch, n_ch = chall_returns.mean(), chall_returns.var(), len(chall_returns)

        # 估算挑战者优于冠军的概率
        # 这是一个简化的估计，实际应用中可能需要更复杂的MCMC模拟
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

    def decide(self, evaluation_result: dict[str, Any]) -> str:
        """
        根据贝叶斯概率做出决策。

        Args:
            evaluation_result (Dict[str, Any]): `evaluate` 方法的返回结果。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。
        """
        prob_better = evaluation_result.get("prob_challenger_is_better", 0.5)
        promotion_threshold = self.config.get("promotion_threshold", 0.95)  # 95%的概率优于冠军
        rollback_threshold = self.config.get(
            "rollback_threshold", 0.5
        )  # 低于50%的概率，说明可能更差

        if prob_better > promotion_threshold:
            return "PROMOTE"
        elif prob_better < rollback_threshold:
            return "ROLLBACK"
        else:
            return "MAINTAIN"
