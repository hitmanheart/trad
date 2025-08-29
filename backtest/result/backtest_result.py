from typing import Any, Dict

import pandas as pd


class BacktestResult:
    """
    存储和管理单个回测运行的结果。
    """

    def __init__(self, strategy_name: str, initial_capital: float):
        self.strategy_name = strategy_name
        self.initial_capital = initial_capital
        self.final_portfolio_value: float = 0.0
        self.transactions = pd.DataFrame()
        self.portfolio_history = pd.DataFrame()
        self.metrics: Dict[str, Any] = {}

    def set_final_portfolio_value(self, value: float):
        self.final_portfolio_value = value

    def set_transactions(self, transactions: pd.DataFrame):
        self.transactions = transactions

    def set_portfolio_history(self, history: pd.DataFrame):
        self.portfolio_history = history

    def calculate_metrics(self):
        """计算关键性能指标"""
        if not self.portfolio_history.empty:
            returns = self.portfolio_history["total_value"].pct_change().dropna()
            self.metrics["total_return"] = (self.final_portfolio_value / self.initial_capital) - 1
            self.metrics["sharpe_ratio"] = returns.mean() / returns.std() * (252**0.5) if returns.std() > 0 else 0
        # 可以在这里添加更多指标

    def to_dict(self) -> Dict[str, Any]:
        """将结果转换为字典格式"""
        return {
            "strategy_name": self.strategy_name,
            "initial_capital": self.initial_capital,
            "final_portfolio_value": self.final_portfolio_value,
            "metrics": self.metrics,
            "transactions_count": len(self.transactions),
        }
