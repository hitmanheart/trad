from typing import Any, Dict, Optional

import pandas as pd


class BaseCanaryPolicy:
    """
    灰度发布策略的基类，定义了评估挑战者策略表现和决策的接口。
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config

    def evaluate(self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame) -> Dict[str, Any]:
        """
        评估挑战者策略相对于冠军策略的表现。

        Args:
            champion_performance (pd.DataFrame): 冠军策略的历史表现数据。
                                                  需要包含 'returns' 列。
            challenger_performance (pd.DataFrame): 挑战者策略的历史表现数据。
                                                   需要包含 'returns' 列。

        Returns:
            Dict[str, Any]: 包含评估结果的字典。
        """
        raise NotImplementedError

    def decide(self, evaluation_result: Dict[str, Any]) -> str:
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

    def evaluate(self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame) -> Dict[str, Any]:
        champion_sharpe = self._calculate_sharpe(champion_performance)
        challenger_sharpe = self._calculate_sharpe(challenger_performance)

        return {
            "champion_sharpe": champion_sharpe,
            "challenger_sharpe": challenger_sharpe,
            "sharpe_diff": challenger_sharpe - champion_sharpe,
        }

    def decide(self, evaluation_result: Dict[str, Any]) -> str:
        sharpe_diff = evaluation_result.get("sharpe_diff", 0)
        promotion_threshold = self.config.get("promotion_threshold", 0.1)
        rollback_threshold = self.config.get("rollback_threshold", -0.1)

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

        returns = performance["returns"]
        # 假设无风险利率为0，交易日为252天
        sharpe_ratio = returns.mean() / returns.std() * (252**0.5)
        return sharpe_ratio if pd.notna(sharpe_ratio) else 0.0


class MultiCriteriaPolicy(BaseCanaryPolicy):
    """
    基于多标准决策分析 (MCDA) 的灰度发布策略。
    评估多个KPI，并根据权重和阈值进行决策。
    """

    def evaluate(self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame) -> Dict[str, Any]:
        champion_kpis = self._calculate_all_kpis(champion_performance)
        challenger_kpis = self._calculate_all_kpis(challenger_performance)

        comparison = {}
        for kpi in champion_kpis:
            comparison[f"champion_{kpi}"] = champion_kpis[kpi]
            comparison[f"challenger_{kpi}"] = challenger_kpis[kpi]
            comparison[f"diff_{kpi}"] = challenger_kpis[kpi] - champion_kpis[kpi]

        return comparison

    def decide(self, evaluation_result: Dict[str, Any]) -> str:
        promotion_score = 0
        rollback_score = 0

        rules = self.config.get("rules", [])
        for rule in rules:
            kpi = rule["kpi"]
            diff_key = f"diff_{kpi}"
            diff_value = evaluation_result.get(diff_key, 0)

            # 提升规则检查
            if "promote_if_greater_than" in rule and diff_value > rule["promote_if_greater_than"]:
                promotion_score += rule.get("weight", 1)

            # 回滚规则检查
            if "rollback_if_less_than" in rule and diff_value < rule["rollback_if_less_than"]:
                rollback_score += rule.get("weight", 1)

        promotion_threshold = self.config.get("promotion_score_threshold", 1)
        rollback_threshold = self.config.get("rollback_score_threshold", 1)

        if promotion_score >= promotion_threshold:
            return "PROMOTE"
        elif rollback_score >= rollback_threshold:
            return "ROLLBACK"
        else:
            return "MAINTAIN"

    def _calculate_all_kpis(self, performance: pd.DataFrame) -> Dict[str, float]:
        if performance.empty or "returns" not in performance.columns:
            return {"sharpe": 0.0, "sortino": 0.0, "max_drawdown": 0.0}

        returns = performance["returns"]

        # 夏普比率
        sharpe = returns.mean() / returns.std() * (252**0.5)

        # 索提诺比率
        negative_returns = returns[returns < 0]
        downside_std = negative_returns.std()
        sortino = returns.mean() / downside_std * (252**0.5) if downside_std > 0 else 0.0

        # 最大回撤
        cumulative_returns = (1 + returns).cumprod()
        peak = cumulative_returns.expanding(min_periods=1).max()
        drawdown = (cumulative_returns - peak) / peak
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
    ) -> Dict[str, Any]:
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
        champion_perf_env = pd.merge(champion_performance, market_env, left_index=True, right_index=True, how="inner")
        challenger_perf_env = pd.merge(
            challenger_performance, market_env, left_index=True, right_index=True, how="inner"
        )

        contextual_results = {}
        unique_environments = market_env["environment"].unique()

        for env in unique_environments:
            champ_env_perf = champion_perf_env[champion_perf_env["environment"] == env]
            chall_env_perf = challenger_perf_env[challenger_perf_env["environment"] == env]

            if not champ_env_perf.empty and not chall_env_perf.empty:
                contextual_results[env] = {
                    "champion_sharpe": self._calculate_sharpe(champ_env_perf),
                    "challenger_sharpe": self._calculate_sharpe(chall_env_perf),
                }

        # 计算总体表现作为参考
        overall_results = {
            "overall_champion_sharpe": self._calculate_sharpe(champion_performance),
            "overall_challenger_sharpe": self._calculate_sharpe(challenger_performance),
        }

        return {"contextual": contextual_results, "overall": overall_results}

    def decide(self, evaluation_result: Dict[str, Any], current_context: Optional[str] = None) -> str:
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

        contextual_rules = self.config.get("contextual_rules", {})
        default_rules = self.config.get("default_rules", {"promotion_threshold": 0.1, "rollback_threshold": -0.1})

        # 优先使用当前环境的特定规则
        rules = contextual_rules.get(current_context, default_rules)
        promotion_threshold = rules.get("promotion_threshold")
        rollback_threshold = rules.get("rollback_threshold")

        # 从评估结果中获取对应环境的表现
        context_perf = evaluation_result.get("contextual", {}).get(current_context)
        if not context_perf:
            # 如果没有当前环境的数据，则退回至总体表现
            sharpe_diff = (
                evaluation_result["overall"]["overall_challenger_sharpe"]
                - evaluation_result["overall"]["overall_champion_sharpe"]
            )
        else:
            sharpe_diff = context_perf["challenger_sharpe"] - context_perf["champion_sharpe"]

        if sharpe_diff > promotion_threshold:
            return "PROMOTE"
        elif sharpe_diff < rollback_threshold:
            return "ROLLBACK"
        else:
            return "MAINTAIN"

    def _calculate_sharpe(self, performance: pd.DataFrame) -> float:
        if performance.empty or "returns" not in performance.columns or performance["returns"].std() == 0:
            return 0.0
        returns = performance["returns"]
        sharpe_ratio = returns.mean() / returns.std() * (252**0.5)
        return sharpe_ratio if pd.notna(sharpe_ratio) else 0.0


class BayesianABPolicy(BaseCanaryPolicy):
    """
    使用贝叶斯A/B测试方法的灰度发布策略。
    该策略评估挑战者策略优于冠军策略的概率。
    """

    def evaluate(self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame) -> Dict[str, Any]:
        """
        使用贝叶斯方法计算挑战者优于冠军的概率。

        Args:
            champion_performance (pd.DataFrame): 冠军策略表现，需要 'returns' 列。
            challenger_performance (pd.DataFrame): 挑战者策略表现，需要 'returns' 列。

        Returns:
            Dict[str, Any]: 包含贝叶斯分析结果的字典。
        """
        from scipy.stats import t, ttest_ind

        champ_returns = champion_performance["returns"]
        chall_returns = challenger_performance["returns"]

        if champ_returns.empty or chall_returns.empty:
            return {"prob_challenger_is_better": 0.5, "expected_lift": 0}

        # 使用 t 分布作为先验，因为它对小样本更鲁棒
        df = len(champ_returns) + len(chall_returns) - 2
        t_stat, p_value = ttest_ind(chall_returns, champ_returns, equal_var=False)

        # 估算挑战者优于冠军的概率
        # 这是一个简化的估计，实际应用中可能需要更复杂的MCMC模拟
        prob_better = 1 - t.cdf(
            0,
            df,
            loc=chall_returns.mean() - champ_returns.mean(),
            scale=(chall_returns.var() / len(chall_returns) + champ_returns.var() / len(champ_returns)) ** 0.5,
        )

        expected_lift = chall_returns.mean() - champ_returns.mean()

        return {"prob_challenger_is_better": prob_better, "expected_lift": expected_lift}

    def decide(self, evaluation_result: Dict[str, Any]) -> str:
        """
        根据贝叶斯概率做出决策。

        Args:
            evaluation_result (Dict[str, Any]): `evaluate` 方法的返回结果。

        Returns:
            str: 决策结果 ('PROMOTE', 'ROLLBACK', 'MAINTAIN')。
        """
        prob_better = evaluation_result.get("prob_challenger_is_better", 0.5)
        promotion_threshold = self.config.get("promotion_threshold", 0.95)  # 95%的概率挑战者更好
        rollback_threshold = self.config.get("rollback_threshold", 0.05)  # 95%的概率冠军更好

        if prob_better > promotion_threshold:
            return "PROMOTE"
        elif prob_better < rollback_threshold:
            return "ROLLBACK"
        else:
            return "MAINTAIN"
