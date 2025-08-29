import pandas as pd
from typing import Dict, Any, List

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
            'champion_sharpe': champion_sharpe,
            'challenger_sharpe': challenger_sharpe,
            'sharpe_diff': challenger_sharpe - champion_sharpe,
        }

    def decide(self, evaluation_result: Dict[str, Any]) -> str:
        sharpe_diff = evaluation_result.get('sharpe_diff', 0)
        promotion_threshold = self.config.get('promotion_threshold', 0.1)
        rollback_threshold = self.config.get('rollback_threshold', -0.1)

        if sharpe_diff > promotion_threshold:
            return 'PROMOTE'
        elif sharpe_diff < rollback_threshold:
            return 'ROLLBACK'
        else:
            return 'MAINTAIN'

    def _calculate_sharpe(self, performance: pd.DataFrame) -> float:
        """计算年化夏普比率"""
        if performance.empty or 'returns' not in performance.columns:
            return 0.0
        
        returns = performance['returns']
        # 假设无风险利率为0，交易日为252天
        sharpe_ratio = returns.mean() / returns.std() * (252 ** 0.5)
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
            comparison[f'champion_{kpi}'] = champion_kpis[kpi]
            comparison[f'challenger_{kpi}'] = challenger_kpis[kpi]
            comparison[f'diff_{kpi}'] = challenger_kpis[kpi] - champion_kpis[kpi]
            
        return comparison

    def decide(self, evaluation_result: Dict[str, Any]) -> str:
        promotion_score = 0
        rollback_score = 0
        
        rules = self.config.get('rules', [])
        for rule in rules:
            kpi = rule['kpi']
            diff_key = f'diff_{kpi}'
            diff_value = evaluation_result.get(diff_key, 0)
            
            # 提升规则检查
            if 'promote_if_greater_than' in rule and diff_value > rule['promote_if_greater_than']:
                promotion_score += rule.get('weight', 1)
            
            # 回滚规则检查
            if 'rollback_if_less_than' in rule and diff_value < rule['rollback_if_less_than']:
                rollback_score += rule.get('weight', 1)

        promotion_threshold = self.config.get('promotion_score_threshold', 1)
        rollback_threshold = self.config.get('rollback_score_threshold', 1)

        if promotion_score >= promotion_threshold:
            return 'PROMOTE'
        elif rollback_score >= rollback_threshold:
            return 'ROLLBACK'
        else:
            return 'MAINTAIN'

    def _calculate_all_kpis(self, performance: pd.DataFrame) -> Dict[str, float]:
        if performance.empty or 'returns' not in performance.columns:
            return {'sharpe': 0.0, 'sortino': 0.0, 'max_drawdown': 0.0}
            
        returns = performance['returns']
        
        # 夏普比率
        sharpe = returns.mean() / returns.std() * (252 ** 0.5)
        
        # 索提诺比率
        negative_returns = returns[returns < 0]
        downside_std = negative_returns.std()
        sortino = returns.mean() / downside_std * (252 ** 0.5) if downside_std > 0 else 0.0
        
        # 最大回撤
        cumulative_returns = (1 + returns).cumprod()
        peak = cumulative_returns.expanding(min_periods=1).max()
        drawdown = (cumulative_returns - peak) / peak
        max_drawdown = drawdown.min()

        return {
            'sharpe': sharpe if pd.notna(sharpe) else 0.0,
            'sortino': sortino if pd.notna(sortino) else 0.0,
            'max_drawdown': max_drawdown if pd.notna(max_drawdown) else 0.0
        }