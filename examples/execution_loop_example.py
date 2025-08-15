import os
import sys

from datetime import datetime
from typing import Dict, List

# 添加项目根目录到Python路径
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# 导入RiskManager类
from core.execution.i_order import IOrder
from core.execution.i_trade import ITrade
from core.execution.simple_reconciler import SimpleReconciler
from core.execution.simulation_engine import SimulationEngine, SimulationOrder, SimulationPortfolio
from strategies.risk.manager import RiskManager


def run_execution_loop_example():
    """交易执行闭环示例"""
    print("=== 交易执行闭环示例开始 ===")

    # 1. 初始化组件
    print("初始化组件...")
    execution_venue = SimulationEngine("simulation_venue_001")
    portfolio = SimulationPortfolio(initial_cash=1000000.0)
    reconciler = SimpleReconciler()
    risk_manager = RiskManager()

    # 添加投资组合总价值和流动性数据（实际应用中可能来自其他系统）
    portfolio.total_value = 1000000.0
    portfolio.liquidity = {"AAPL": 5000000, "MSFT": 4000000, "GOOG": 3000000}
    portfolio.daily_loss = -0.02  # 2%的日亏损

    # 2. 创建订单
    print("创建订单...")
    orders: List[IOrder] = [
        SimulationOrder(
            symbol="AAPL", quantity=100, price=150.0, order_type="market", side="buy", timestamp=datetime.now()
        ),
        SimulationOrder(
            symbol="MSFT", quantity=50, price=300.0, order_type="market", side="buy", timestamp=datetime.now()
        ),
        SimulationOrder(
            symbol="GOOG", quantity=20, price=2800.0, order_type="market", side="sell", timestamp=datetime.now()
        ),  # 这个卖单会被拒绝，因为没有持仓
    ]

    # 3. 准备市场数据
    market_data: Dict[str, Dict[str, float]] = {
        "AAPL": {"price": 152.3},
        "MSFT": {"price": 305.7},
        "GOOG": {"price": 2780.5},
    }

    # 4. 执行订单撮合
    print("执行订单撮合...")
    trades: List[ITrade] = execution_venue.match(orders, portfolio, market_data)

    # 5. 更新持仓
    print("更新持仓...")
    portfolio.update_with_trades(trades)

    # 6. 执行交易后二次硬线检查
    print("执行交易后二次硬线检查...")
    for trade in trades:
        # 将ITrade对象转换为字典以便传递给RiskManager
        trade_dict = {
            "symbol": trade.order.symbol,
            "quantity": trade.executed_quantity,
            "price": trade.executed_price,
            "side": trade.order.side,
            "timestamp": trade.execution_time.isoformat(),
        }

        # 执行二次硬线检查
        portfolio_dict = {
            "total_value": portfolio.total_value,
            "positions": portfolio.get_all_positions(),
            "liquidity": portfolio.liquidity,
            "daily_loss": portfolio.daily_loss,
        }

        check_result, message = risk_manager.perform_post_trade_risk_check(trade_dict, portfolio_dict)
        print(f"交易 {trade.order.symbol} 二次硬线检查: {'通过' if check_result else '失败'} - {message}")

    # 7. 生成执行报告
    print("生成执行报告...")
    exec_report = execution_venue.get_execution_report()
    print(f"执行报告: {exec_report}")

    # 7. 执行对账
    print("执行对账...")
    # 构建期望持仓（这里简化处理，实际应用中可能来自其他系统）
    expected_positions = {"AAPL": 100, "MSFT": 50}
    reconciliation_result = reconciler.reconcile(portfolio, expected_positions, trades)
    print(f"对账结果: {reconciliation_result}")

    # 8. 生成对账报告
    print("生成对账报告...")
    reconciliation_report = reconciler.generate_reconciliation_report()
    print(f"对账报告: {reconciliation_report}")

    # 9. 展示最终持仓
    print("最终持仓:")
    print(f"现金: {portfolio.get_cash()}")
    print(f"持仓: {portfolio.get_all_positions()}")

    print("=== 交易执行闭环示例结束 ===")


if __name__ == "__main__":
    run_execution_loop_example()
