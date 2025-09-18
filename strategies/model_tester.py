import logging
import time
import traceback
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


class ModelTester:
    """
    模型测试类，用于快速测试交易员模型性能
    支持指定测试时长，并返回关键性能指标
    """

    def __init__(self, trader):
        """
        初始化模型测试器
        Args:
            trader: 交易员实例
        """
        self.trader = trader
        self.test_results = {}

    def run_quick_test(self, duration_hours: int = 5) -> dict[str, Any]:
        """
        运行快速测试
        Args:
            duration_hours: 测试持续时间(小时)
        Returns:
            包含测试结果的字典
        """
        start_time = time.time()
        end_time = start_time + duration_hours * 3600

        # 初始化测试结果
        self.test_results = {
            "start_time": start_time,
            "duration_hours": duration_hours,
            "total_trades": 0,
            "win_rate": 0,
            "average_return": 0,
            "max_drawdown": 0,
            "sharpe_ratio": 0,
            "return_rate": 0,
            "end_time": 0,
        }

        test_data = {}
        # 准备测试数据 (使用最近的历史数据)
        # 这里使用简化的测试数据准备过程
        # 假设交易员有准备数据的方法
        if hasattr(self.trader, "prepare_data"):
            try:
                # 使用最近6个月的数据
                test_data = self.trader.prepare_data(months=6)
                for code in test_data:
                    logger.info(f"已准备股票 {code} 的测试数据，数据形状: {test_data[code].shape}")
                    # 检查数据中是否包含'date'索引
                    if (
                        not hasattr(test_data[code].index, "name")
                        or test_data[code].index.name != "date"
                    ):
                        logger.warning(
                            f"股票 {code} 数据的索引名称不是'date'，而是: "
                            f"{test_data[code].index.name}"
                        )
                        # 检查数据的前几行
                        logger.info(
                            f"股票 {code} 数据的前5行索引: {test_data[code].index[:5].tolist()}"
                        )
            except Exception as e:
                logger.error(f"准备数据时出错: {e!s}")
                logger.error(f"异常堆栈: {traceback.format_exc()}")
                return self.test_results  # No data, no test

        initial_capital = 100000
        current_capital = initial_capital
        portfolio_values = [initial_capital]
        returns = []
        buy_price = {}
        shares = {}

        # 模拟测试过程
        # 简单模拟交易决策过程
        # 注意：这是简化版，实际测试应使用更复杂的模拟
        for code, data in test_data.items():
            if len(data) < 30:  # 确保有足够的数据
                continue
            # 假设交易员有决策方法
            if hasattr(self.trader, "make_decision"):
                for i in range(30, len(data)):
                    # 检查测试时间是否结束
                    if time.time() > end_time:
                        break

                    current_state = data.iloc[i - 30 : i]
                    decision = self.trader.make_decision(current_state)

                    if decision == "buy" and code not in buy_price:
                        buy_price[code] = data["close"][i]
                        shares[code] = current_capital / buy_price[code]
                        current_capital = 0
                    elif decision == "sell" and code in buy_price:
                        sell_price = data["close"][i]
                        profit = (sell_price - buy_price[code]) * shares[code]
                        current_capital += profit
                        returns.append(profit / (buy_price[code] * shares[code]))

                        portfolio_values.append(current_capital)
                        self.test_results["total_trades"] += 1
                        if profit > 0:
                            self.test_results["win_rate"] += 1
                        del buy_price[code], shares[code]

            # 检查测试时间是否结束
            if time.time() > end_time:
                break

        # 计算性能指标
        if len(portfolio_values) > 1:
            self.test_results["return_rate"] = (portfolio_values[-1] / initial_capital) - 1

            # 计算最大回撤
            peak = portfolio_values[0]
            max_drawdown = 0
            for value in portfolio_values:
                if value > peak:
                    peak = value
                drawdown = (peak - value) / peak
                if drawdown > max_drawdown:
                    max_drawdown = drawdown
            self.test_results["max_drawdown"] = max_drawdown

            # 计算夏普比率 (简化版)
            if returns:
                self.test_results["average_return"] = np.mean(returns)
                std_dev = np.std(returns)
                if std_dev > 1e-8:
                    self.test_results["sharpe_ratio"] = np.mean(returns) / std_dev * np.sqrt(252)
                else:
                    self.test_results["sharpe_ratio"] = 0

            # 计算胜率
            if self.test_results["total_trades"] > 0:
                self.test_results["win_rate"] = (
                    self.test_results["win_rate"] / self.test_results["total_trades"]
                )

        self.test_results["end_time"] = time.time()
        duration = self.test_results["end_time"] - self.test_results["start_time"]
        logger.info(f"快速测试完成，耗时: {duration:.2f}秒")
        logger.info(
            f"测试结果: 收益率={self.test_results['return_rate']:.2%}, "
            f"夏普比率={self.test_results['sharpe_ratio']:.2f}, "
            f"最大回撤={self.test_results['max_drawdown']:.2%}"
        )

        return self.test_results
