import numpy as np
import pandas as pd


class StrategyEvaluator:
    """
    评估一个给定策略配置在历史数据上的表现。
    """

    def __init__(self, backtesting_engine):
        """
        初始化评估器。
        :param backtesting_engine: 用于执行回测的引擎。
        """
        self.backtesting_engine = backtesting_engine

    def evaluate(self, strategy_config: dict, start_date: str, end_date: str, all_data: dict) -> dict:
        """
        执行回测并计算性能指标。

        :param strategy_config: 要评估的策略配置。
        :param start_date: 回测开始日期。
        :param end_date: 回测结束日期。
        :param all_data: 预加载的所有股票数据。
        :return: 一个包含各种性能指标的字典。
        """
        # 1. 使用回测引擎运行策略
        if isinstance(strategy_config, dict):
            symbols = strategy_config.get("symbols")
        else:
            symbols = getattr(strategy_config, 'symbols', None)

        if not symbols:
            return self._get_default_metrics()

        # 从预加载的数据中筛选出当前策略所需的数据
        strategy_data = {symbol: data for symbol, data in all_data.items() if symbol in symbols}

        if not strategy_data:
            return self._get_default_metrics()

        # 创建正确的MultiIndex列结构：(symbol, field) 格式
        backtest_data = pd.concat(all_data.values(), keys=all_data.keys(), axis=1)
        # 确保索引是唯一的，并且按时间排序
        backtest_data = backtest_data[~backtest_data.index.duplicated(keep='first')].sort_index()

        from core.data.structures import MarketData

        market_data = MarketData(data=backtest_data)

        results = self.backtesting_engine.run_single_strategy_backtest(
            strategy_config=strategy_config,
            market_data=market_data,
            start_date=start_date,
            end_date=end_date
        )

        portfolio_history_df = results.get('portfolio_history')
        trade_history = results.get('trade_history', [])

        if portfolio_history_df is None or portfolio_history_df.empty:
            return self._get_default_metrics()

        portfolio_values = portfolio_history_df['total_value'].values.tolist()

        if not portfolio_values or len(portfolio_values) < 2:
            return self._get_default_metrics()

        # 2. 计算性能指标
        returns = self._calculate_returns(portfolio_values)
        sharpe_ratio = self._calculate_sharpe_ratio(returns)
        sortino_ratio = self._calculate_sortino_ratio(returns)
        max_drawdown = self._calculate_max_drawdown(portfolio_values)
        total_return = (portfolio_values[-1] / portfolio_values[0]) - 1
        calmar_ratio = self._calculate_calmar_ratio(total_return, max_drawdown)

        trade_stats = self._calculate_trade_stats(trade_history)

        return {
            'total_return': total_return,
            'sharpe_ratio': sharpe_ratio,
            'sortino_ratio': sortino_ratio,
            'max_drawdown': max_drawdown,
            'calmar_ratio': calmar_ratio,
            **trade_stats,
            'portfolio_values': portfolio_values
        }

    def _calculate_returns(self, portfolio_values: list) -> np.ndarray:
        """计算每日收益率。"""
        values_array = np.array(portfolio_values)
        return (values_array[1:] / values_array[:-1]) - 1

    def _calculate_sharpe_ratio(self, returns: np.ndarray, risk_free_rate: float = 0.0) -> float:
        """计算夏普比率。"""
        if len(returns) == 0 or returns.std() == 0:
            return 0.0

        excess_returns = returns - risk_free_rate / 252
        sharpe = excess_returns.mean() / excess_returns.std()
        return sharpe * np.sqrt(252)

    def _calculate_sortino_ratio(self, returns: np.ndarray, risk_free_rate: float = 0.0) -> float:
        """计算索提诺比率。"""
        if len(returns) == 0:
            return 0.0

        target_return = risk_free_rate / 252
        downside_returns = returns[returns < target_return]

        if len(downside_returns) == 0:
            return np.inf

        downside_std = downside_returns.std()
        if downside_std == 0:
            return np.inf

        excess_returns = returns.mean() - target_return
        return (excess_returns / downside_std) * np.sqrt(252)

    def _calculate_max_drawdown(self, portfolio_values: list) -> float:
        """计算最大回撤。"""
        values_array = np.array(portfolio_values)
        peak = np.maximum.accumulate(values_array)
        drawdown = (values_array - peak) / peak
        return np.min(drawdown) if len(drawdown) > 0 else 0.0

    def _calculate_calmar_ratio(self, total_return: float, max_drawdown: float) -> float:
        """计算卡玛比率。"""
        if max_drawdown == 0:
            return np.inf
        return total_return / abs(max_drawdown)

    def _calculate_trade_stats(self, trades: list) -> dict:
        """计算交易统计数据。"""
        if not trades:
            return {
                'win_rate': 0.0,
                'profit_factor': 0.0,
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
            }

        pnl_list = [trade.pnl for trade in trades if trade.pnl is not None]

        winning_trades = [pnl for pnl in pnl_list if pnl > 0]
        losing_trades = [pnl for pnl in pnl_list if pnl < 0]

        total_trades = len(pnl_list)
        num_winning = len(winning_trades)
        num_losing = len(losing_trades)

        win_rate = num_winning / total_trades if total_trades > 0 else 0.0

        gross_profit = sum(winning_trades)
        gross_loss = abs(sum(losing_trades))

        profit_factor = gross_profit / gross_loss if gross_loss > 0 else np.inf

        return {
            'win_rate': win_rate,
            'profit_factor': profit_factor,
            'total_trades': total_trades,
            'winning_trades': num_winning,
            'losing_trades': num_losing,
        }

    def _get_default_metrics(self) -> dict:
        """返回一组默认的、代表表现不佳的指标。"""
        return {
            'total_return': -1.0,
            'sharpe_ratio': -np.inf,
            'sortino_ratio': -np.inf,
            'max_drawdown': -1.0,
            'calmar_ratio': -np.inf,
            'win_rate': 0.0,
            'profit_factor': 0.0,
            'total_trades': 0,
            'winning_trades': 0,
            'losing_trades': 0,
            'portfolio_values': []
        }

# 示例用法 (需要一个模拟的回测引擎)
if __name__ == '__main__':
    class MockBacktestingEngine:
        def run(self, strategy_config, start_date, end_date):
            # 模拟一个随机的投资组合价值曲线
            print(f"正在使用配置回测策略: {strategy_config['id']}")
            days = (np.datetime64(end_date) - np.datetime64(start_date)).astype('timedelta64[D]').astype(int)
            random_returns = np.random.normal(loc=0.0005, scale=0.01, size=days)
            initial_value = 100000
            portfolio_values = [initial_value] * (days + 1)
            for i in range(days):
                portfolio_values[i+1] = portfolio_values[i] * (1 + random_returns[i])
            return portfolio_values

    # 创建评估器实例
    evaluator = StrategyEvaluator(backtesting_engine=MockBacktestingEngine())

    # 模拟一个策略配置
    mock_strategy_config = {
        'id': 'GeneratedStrategy_123',
        'class': 'autogen.generated_strategy.GeneratedStrategy',
        'params': { ... } # 此处应有详细参数
    }

    # 评估策略
    performance_metrics = evaluator.evaluate(mock_strategy_config, '2023-01-01', '2023-12-31')

    print("\n策略评估结果:")
    print(f"  总回报: {performance_metrics['total_return']:.2%}")
    print(f"  夏普比率: {performance_metrics['sharpe_ratio']:.2f}")
    print(f"  最大回撤: {performance_metrics['max_drawdown']:.2%}")
