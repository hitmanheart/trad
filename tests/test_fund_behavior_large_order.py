import numpy as np
import pandas as pd

from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer


def test_large_order_uses_amount_over_volume_close():
    analyzer = FundBehaviorAnalyzer()

    # 构造三条样本：
    # r1: 有 amount=20 亿元，mcap=100 亿元 => 比例0.2，应该标记为大单
    # r2: 有 amount=0.4 亿元，mcap=100 亿元 => 比例0.004，小于默认0.005，不是大单
    # r3: 无 amount，但有 volume*close=1e6 元=0.01 亿元，mcap=100 亿元 => 比例1e-4，不是大单
    data = {
        "capital_type": [1, 2, 0],
        "market_cap": [100.0, 100.0, 100.0],  # 亿元
        "in_flow": [5.0, 1.0, 0.5],  # 亿元
        "out_flow": [2.0, 1.2, 0.4],  # 亿元
        "amount": [2e9, 4e7, np.nan],  # 元（第一条20亿，第二条0.4亿）
        "volume": [np.nan, np.nan, 100_000],  # 股
        "close": [np.nan, np.nan, 10.0],  # 元
    }
    df = pd.DataFrame(data)

    result = analyzer.identify_capital_flow(df)

    assert "large_order_flow" in result
    lof = result["large_order_flow"]

    # 只应有一条大单记录（capital_type=1），净流入=3（5-2）
    assert isinstance(lof, list)
    assert len(lof) == 1
    rec = lof[0]
    assert rec["capital_type"] == 1
    # 容差比较
    assert abs(rec["net_flow"] - 3.0) < 1e-8

    # 验证总汇总不受影响
    total = result["total_flow"]
    # 三条 net_flow 分别为 3.0, -0.2, 0.1，总和 2.9
    assert abs(total["net_flow"] - 2.9) < 1e-8
    # flow_ratio 为均值，这里不做数值严格断言，只检查存在
    assert "flow_ratio" in total
