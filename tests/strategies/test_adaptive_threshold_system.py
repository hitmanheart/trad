from unittest.mock import MagicMock

import numpy as np
import pandas as pd

from strategies.adaptive_threshold_system import AdaptiveThresholdSystem
from strategies.market_env_judge import MarketEnvJudge


def test_adaptive_threshold_system_example_run():
    """
    Test the example run from the original if __name__ == '__main__' block.
    """
    n_days = 100
    dates = pd.to_datetime(pd.date_range(start="2023-01-01", periods=n_days))
    market_data = pd.DataFrame(
        {
            "high": np.random.rand(n_days) * 100 + 1050,
            "low": np.random.rand(n_days) * 100 + 950,
            "close": np.random.rand(n_days) * 100 + 1000,
            "volume": np.random.rand(n_days) * 1000000 + 500000,
        },
        index=dates,
    )
    risk_metrics = pd.DataFrame(
        {
            "trade_date": dates,
            "volatility": np.random.rand(n_days) * 0.05 + 0.01,
            "skewness": np.random.rand(n_days) * 2 - 1,
            "kurtosis": np.random.rand(n_days) * 3 + 2,
            "var_95": np.random.rand(n_days) * 0.03 + 0.01,
        }
    ).set_index("trade_date")
    threshold_data = pd.DataFrame(
        {"trade_date": dates, "optimal_threshold": np.random.rand(n_days) * 0.1 + 0.01}
    ).set_index("trade_date")

    # 创建模拟对象
    mock_market_judge = MagicMock(spec=MarketEnvJudge)
    mock_market_judge.judge_market_state.return_value = (
        "trend_up",
        0.9,
        {"trend_up": 0.9, "trend_down": 0.1},
    )

    # 初始化系统
    system = AdaptiveThresholdSystem(
        market_judge=mock_market_judge, config={"update_frequency": 10, "model_type": "ridge"}
    )

    # 设置优化器 (在实际应用中，需要提供回测引擎和评估器)
    # param_space = {
    #     "alpha": {"type": "float", "low": 0.1, "high": 10.0},
    #     "fit_intercept": {"type": "categorical", "choices": [True, False]},
    # }
    # system.setup_optimizer(param_space=param_space) # 依赖 backtest_engine, evaluator

    # 运行示例优化与训练
    # system.optimize_hyperparameters(20) # 依赖 optimizer

    train_success = system.train_model(market_data, risk_metrics, threshold_data)
    assert train_success

    # 获取当前阈值
    current_market_data = market_data.iloc[-20:]
    current_risk_metrics = risk_metrics.iloc[-20:]
    threshold, info = system.get_adaptive_threshold(current_market_data, current_risk_metrics)

    assert isinstance(threshold, float)
    assert isinstance(info, dict)
    assert "market_state" in info
    assert "source" in info

    print(f"Current threshold: {threshold:.4f}")
    print(f"Threshold info: {info}")
