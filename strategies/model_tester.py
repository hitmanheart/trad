import time

from typing import Any, Dict

import numpy as np
import pandas as pd

from core.logging.log_config import get_logger

# 统一日志
logger = get_logger(__name__)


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

    def run_quick_test(self, duration_hours: int = 5) -> Dict[str, Any]:
        """
        运行快速测试
        Args:
            duration_hours: 测试持续时间(小时)
        Returns:
            包含测试结果的字典
        """
        start_time = time.time()
        end_time = start_time + duration_hours * 3600
        logger.info(f"开始{duration_hours}小时快速测试...")

        # 准备测试数据 (使用最近的历史数据)
        # 这里使用简化的测试数据准备过程
        stock_codes = ["600000.SH", "600036.SH", "601318.SH", "601857.SH", "601939.SH"]  # 示例股票池
        test_data = {}
        for code in stock_codes[: self.trader.stock_limit]:  # 限制股票数量
            # 假设交易员有准备数据的方法
            if hasattr(self.trader, "prepare_data"):
                # 使用最近6个月的数据
                end_date = pd.Timestamp.now().strftime("%Y-%m-%d")
                start_date = (pd.Timestamp.now() - pd.DateOffset(months=6)).strftime("%Y-%m-%d")
                try:
                    logger.info(f"开始准备股票 {code} 数据，start_date: {start_date}, end_date: {end_date}")
                    test_data[code] = self.trader.prepare_data(code, start_date, end_date)
                    logger.info(f"已准备股票 {code} 的测试数据，数据形状: {test_data[code].shape}")
                    # 检查数据中是否包含'date'索引
                    if not hasattr(test_data[code].index, "name") or test_data[code].index.name != "date":
                        logger.warning(f"股票 {code} 数据的索引名称不是'date'，而是: {test_data[code].index.name}")
                    # 检查数据的前几行
                    logger.info(f"股票 {code} 数据的前5行索引: {test_data[code].index[:5].tolist()}")
                except Exception as e:
                    logger.error(f"准备股票 {code} 数据时出错: {e!s}")
                    # 打印完整的异常堆栈
                    import traceback

                    logger.error(f"异常堆栈: {traceback.format_exc()}")

        # 初始化测试结果
        self.test_results = {
            "start_time": start_time,
            "end_time": end_time,
            "duration_hours": duration_hours,
            "total_trades": 0,
            "win_rate": 0,
            "average_return": 0,
            "max_drawdown": 0,
            "sharpe_ratio": 0,
            "return_rate": 0,
        }

        # 模拟测试过程
        portfolio_values = []
        initial_capital = 100000
        current_capital = initial_capital
        portfolio_values.append(current_capital)

        # 简单模拟交易决策过程
        # 注意：这是简化版，实际测试应使用更复杂的模拟
        for _code, data in test_data.items():
            if len(data) < 30:  # 确保有足够的数据
                continue
            # 假设交易员有决策方法
            if hasattr(self.trader, "make_decision"):
                for i in range(30, len(data)):
                    # 检查测试时间是否结束
                    if time.time() > end_time:
                        break
                    # 获取当前状态
                    state = data.iloc[i - 30 : i].values
                    # 做出决策
                    action = self.trader.make_decision(state)
                    # 简单模拟交易结果
                    if action == 1:  # 买入
                        current_price = data.iloc[i]["close"]
                        shares = (current_capital * 0.1) / current_price  # 用10%资金买入
                        buy_price = current_price
                    elif action == 2 and "buy_price" in locals():
                        # 卖出
                        sell_price = data.iloc[i]["close"]
                        profit = shares * (sell_price - buy_price)
                        current_capital += profit
                        portfolio_values.append(current_capital)
                        self.test_results["total_trades"] += 1
                        if profit > 0:
                            self.test_results["win_rate"] += 1
                        del buy_price, shares

            # 检查测试时间是否结束
            if time.time() > end_time:
                break

        # 计算性能指标
        if portfolio_values:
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
            returns = np.diff(portfolio_values) / portfolio_values[:-1]
            if len(returns) > 0:
                self.test_results["average_return"] = np.mean(returns)
                self.test_results["sharpe_ratio"] = np.mean(returns) / (np.std(returns) + 1e-8) * np.sqrt(252)
        # 计算胜率
        if self.test_results["total_trades"] > 0:
            self.test_results["win_rate"] = self.test_results["win_rate"] / self.test_results["total_trades"]

        self.test_results["end_time"] = time.time()
        logger.info(f"{duration_hours}小时快速测试完成")
        logger.info(
            f"测试结果: 收益率={self.test_results['return_rate']:.2%}, 夏普比率={self.test_results['sharpe_ratio']:.2f}, 最大回撤={self.test_results['max_drawdown']:.2%}"
        )

        return self.test_results
