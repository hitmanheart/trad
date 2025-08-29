#!/usr/bin/env python3
"""
调试脚本：分析test_audit_cap_info_fallback失败的原因
"""

from unittest.mock import patch

import pandas as pd

from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy


class MockStrategySelector:
    def __init__(self):
        self.selected_strategy = "momentum"
        self.selected_params = {"risk_level": 0.5, "position_size": 0.1}

    def select_best_strategy(self, market_data):
        return self.selected_strategy, self.selected_params, {}


class MockRiskManager:
    def __init__(self):
        self.risk_report = {"overall_risk": 0.4, "max_drawdown": 0.15}
        self.is_compliant = True
        self.breaches = []
        self.audits = []
        self.config = {}

    def get_risk_report(self, portfolio_assets=None):
        return self.risk_report

    def _check_portfolio_risk_limits(self, portfolio_assets):
        if self.is_compliant:
            return {"is_compliant": True, "message": "Compliant", "details": {"breaches": []}}
        else:
            return {
                "is_compliant": False,
                "message": "Not compliant",
                "details": {"breaches": self.breaches},
            }

    def update_with_evaluation_metrics(self, evaluation_results):
        pass

    def _log_governance_audit(self, audit_type, status, message, details=None):
        self.audits.append(
            {
                "audit_type": audit_type,
                "status": status,
                "message": message,
                "details": details or {},
            }
        )


class FixedSignalArb(DoubleLayerArbitrator):
    def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
        return {
            "AAA": {
                "signal_type": "买入",
                "confidence": 0.9,
                "target_position": 0.5,  # 远超 0.1，便于观察回退生效
                "generated_time": "t",
            }
        }


def debug_fallback_logic():
    """调试fallback逻辑"""

    # 创建模拟依赖
    strategy_selector = MockStrategySelector()
    risk_manager = MockRiskManager()
    rebalance_policy = RebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
    planner = Planner(rebalance_policy=rebalance_policy, risk_manager=risk_manager, transaction_cost_rate=0.001)

    # 设置非法的max_position_size（>1.0，应触发fallback）
    risk_manager.config = {"max_position_size": 2.0}  # 非法：>1.0，应回退 0.1

    # 创建仲裁器
    arb = FixedSignalArb(strategy_selector, risk_manager, rebalance_policy, planner)

    # 创建测试用的市场数据和投资组合
    market_data = pd.DataFrame(
        {
            "symbol": ["000001.SH", "600036.SH"],
            "price": [35.2, 28.5],
            "volume": [1000000, 800000],
            "change": [0.02, 0.015],
        }
    )

    portfolio = {
        "cash": 50000,
        "assets": {
            "000001.SH": {"quantity": 100, "price": 35.2},
        },
        "total_value": 50000 + 3520,
    }

    arb._get_market_data = lambda: market_data
    arb._get_current_portfolio = lambda: portfolio

    # 使用patch监控audit_logger.log调用
    with patch("core.audit.audit_logger.log") as mock_audit_log:
        print("=== 执行generate_trading_signals ===")
        result = arb.generate_trading_signals()
        print(f"Result type: {type(result)}, content: {result}")

        print("\n=== 所有审计日志调用 ===")
        for i, call in enumerate(mock_audit_log.call_args_list):
            print(f"Call {i}:")
            print(f"  args: {call.args}")
            print(f"  kwargs: {call.kwargs}")

            # 检查是否是rebalance_signals的before_rebalance事件
            kwargs = call.kwargs
            if kwargs.get("stage") == "rebalance_signals" and kwargs.get("event") == "before_rebalance":
                print("  *** 找到before_rebalance事件 ***")
                data = kwargs.get("data", {})
                cap_info = data.get("cap_info", {})
                print(f"  cap_info: {cap_info}")
                print(f"  fallback_used: {cap_info.get('fallback_used')}")
                print(f"  max_cap: {cap_info.get('max_cap')}")
        print("\n=== 测试修复后的逻辑 ===")
        before_rebalance_call = None
        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get("stage") == "rebalance_signals" and kwargs.get("event") == "before_rebalance":
                # 查找包含cap_info的before_rebalance事件（来自DoubleLayerArbitrator）
                data = kwargs.get("data", {})
                if "cap_info" in data:
                    before_rebalance_call = kwargs
                    break

        if before_rebalance_call:
            cap_info = before_rebalance_call["data"].get("cap_info", {})
            print("  找到包含cap_info的before_rebalance事件")
            print(f"  fallback_used: {cap_info.get('fallback_used')} (type: {type(cap_info.get('fallback_used'))})")
            print(f"  max_cap: {cap_info.get('max_cap')}")
            print(f"  测试断言: cap_info.get('fallback_used') == True -> {cap_info.get('fallback_used') == True}")
        else:
            print("  未找到包含cap_info的before_rebalance事件")

    print("=== 调试完成 ===")


if __name__ == "__main__":
    debug_fallback_logic()
