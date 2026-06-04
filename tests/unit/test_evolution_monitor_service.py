"""
文件路径：tests/unit/test_evolution_monitor_service.py
文件名：test_evolution_monitor_service.py
文件职责：覆盖 EvolutionMonitorService 的真实数据读取路径，防止策略监控页再次因数值清洗函数缺失而报错。
"""

from __future__ import annotations

from zservices.governance.evolution_monitor_service import EvolutionMonitorService


def test_evolution_monitor_service_get_fitness_history_coerces_metrics_safely() -> None:
    svc = EvolutionMonitorService()
    svc.performance_archive = {
        "stable": {
            3: [
                {
                    "strategy_name": "stable_demo",
                    "fitness": "0.75",
                    "total_return": None,
                    "sharpe_ratio": "bad",
                    "win_rate": "0.61",
                    "max_drawdown": float("nan"),
                    "profit_factor": float("inf"),
                    "alpha": "-0.02",
                    "beta": "1.10",
                    "volatility": "",
                    "novelty_score": "0.18",
                    "timestamp": "2026-06-03T12:00:00",
                }
            ]
        }
    }

    out = svc.get_fitness_history()

    assert len(out) == 1
    row = out.iloc[0]
    assert row["generation"] == 3
    assert row["trader_type"] == "stable"
    assert row["fitness"] == 0.75
    assert row["total_return"] == 0.0
    assert row["sharpe_ratio"] == 0.0
    assert row["win_rate"] == 0.61
    assert row["max_drawdown"] == 0.0
    assert row["profit_factor"] == 0.0
    assert row["alpha"] == -0.02
    assert row["beta"] == 1.10
    assert row["volatility"] == 0.0
    assert row["novelty_score"] == 0.18
