"""
文件路径：tests/unit/strategies/test_risk_manager_logging.py
文件名：test_risk_manager_logging.py
文件职责：覆盖 strategies.risk.risk_manager 中本轮 G004 日志位点，确保参数化日志替换后原有可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from strategies.risk.risk_manager import RiskManager


class _RaisingAuditLogger:
    def info(self, message: str) -> None:
        _ = message
        raise RuntimeError("audit boom")


def test_risk_manager_parameter_and_budget_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    caplog.set_level(logging.INFO)

    rm.update_risk_parameters({"max_position_size": 0.3, "mystery": 1})
    rm.update_trader_performance("alpha", {"sharpe_ratio": 2.0, "max_drawdown": 0.25})
    rm.update_trader_performance("beta", {"sharpe_ratio": 0.2, "max_drawdown": 0.1})
    rm._adjust_risk_params_based_on_performance("missing")
    rm._adjust_risk_params_based_on_volatility("AAA", 0.2)
    rm._adjust_risk_params_based_on_volatility("BBB", 0.04)
    rm.set_asset_specific_risk("CCC", {"max_position_size": 0.1})
    rm.set_expected_return("CCC", 0.1234)

    assert "更新风险参数: max_position_size = 0.3" in caplog.text
    assert "未知风险参数: mystery" in caplog.text
    assert "更新交易员 alpha 表现数据" in caplog.text
    assert "交易员 alpha Sharpe比率优秀 (2.0), 增加风险预算" in caplog.text
    assert "交易员 alpha 最大回撤过大 (0.25), 减少风险预算" in caplog.text
    assert "交易员 beta Sharpe比率不佳 (0.2), 减少风险预算" in caplog.text
    assert "交易员 missing 不存在" in caplog.text
    assert "资产 AAA 波动率过高 (0.2), 降低风险敞口" in caplog.text
    assert "资产 BBB 波动率过低 (0.04), 增加风险敞口" in caplog.text
    assert "设置资产 CCC 特定风险参数" in caplog.text
    assert "设置资产 CCC 预期收益: 0.1234" in caplog.text


def test_risk_manager_audit_portfolio_and_stop_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rm = RiskManager(config={"stop_loss_threshold": 0.05, "take_profit_threshold": 0.1})

    caplog.set_level(logging.INFO)

    rm._log_governance_audit("risk_check", "pass", "all good")
    assert "审计记录: risk_check - pass - all good" in caplog.text

    caplog.clear()
    rm.audit_logger = _RaisingAuditLogger()
    rm._log_governance_audit("risk_check", "error", "boom")
    assert "写入审计日志失败: audit boom" in caplog.text

    caplog.clear()
    assert abs(rm._update_portfolio_risk_score({"AAA": {"value": 100.0, "volatility": 0.2}}) - 0.2) < 1e-12
    assert "更新组合风险评分: 0.2000" in caplog.text

    caplog.clear()
    stop_signal, _ = rm.check_stop_loss_take_profit("AAA", entry_price=10.0, current_price=9.0)
    assert stop_signal == "stop_loss"
    assert "资产 AAA 触发止损: 入场价 10.0, 当前价 9.0, 变动 -0.1000" in caplog.text

    caplog.clear()
    take_signal, _ = rm.check_stop_loss_take_profit("AAA", entry_price=10.0, current_price=11.5)
    assert take_signal == "take_profit"
    assert "资产 AAA 触发止盈: 入场价 10.0, 当前价 11.5, 变动 0.1500" in caplog.text


def test_risk_manager_hard_limit_eval_and_cash_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    caplog.set_level(logging.INFO)

    monkeypatch.setattr(rm, "_calc_drawdown_bundle", lambda market_data: (_ for _ in ()).throw(RuntimeError("hard boom")))
    out = rm.get_hard_risk_limits({})
    assert out["status"] == "error"
    assert "计算风控限制失败: hard boom" in caplog.text

    caplog.clear()
    rm.update_with_evaluation_metrics("bad")  # type: ignore[arg-type]
    assert "接收到的评估指标不是字典格式，已跳过。类型: <class 'str'>" in caplog.text

    caplog.clear()
    rm.update_with_evaluation_metrics(
        {"mean_sharpe_ratio": 1.1, "mean_max_drawdown": 0.2, "mean_cvar": 0.3}
    )
    assert "RiskManager 已通过评估指标更新: 夏普率 1.1, 最大回撤 0.2, CVaR=0.3" in caplog.text

    caplog.clear()
    monkeypatch.setattr(rm, "_calculate_adjusted_position", lambda *args, **kwargs: 0.05)
    out = rm.size_positions({"AAA": 0.1}, available_cash=1000.0)
    assert out == {"AAA": 0.05}
    assert "已根据可用现金 1000.0 调整仓位" in caplog.text

    caplog.clear()
    monkeypatch.setattr(rm, "_calculate_adjusted_position", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("cash boom")))
    out = rm.size_positions({"AAA": 0.1}, available_cash=1000.0)
    assert out == {"AAA": 0.1}
    assert "现金约束仓位调整失败，回退为原目标仓位: cash boom" in caplog.text


def test_risk_manager_institutional_flow_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    caplog.set_level(logging.INFO)

    assessment = rm.assess_institutional_flow_risk(
        {
            "net_flow": -0.2,
            "concentration": 0.9,
            "volatility": 0.35,
            "heavy_positions": ["AAA"],
            "weights": {"AAA": 0.6},
        },
        {"AAA": 0.5},
    )
    assert assessment["risk_level"] == "high"
    assert "开始评估机构资金流风险" in caplog.text
    assert "机构资金流风险评估完成，风险等级: high" in caplog.text

    caplog.clear()
    assessment = rm.assess_institutional_flow_risk(None, {"AAA": 0.5})  # type: ignore[arg-type]
    assert assessment["risk_level"] == "unknown"
    assert "机构资金流风险评估失败:" in caplog.text

    caplog.clear()
    exposure = rm._calculate_institutional_exposure({"heavy_positions": ["AAA"], "weights": object()}, {"AAA": 0.5})
    assert exposure == 0.0
    assert "计算机构暴露度失败:" in caplog.text
