#!/usr/bin/env python3
"""检查TechnicalIndicators类的方法签名"""

import inspect

from indicators import TechnicalIndicators

print("TechnicalIndicators方法签名:")
print("=" * 50)

methods = [
    "calculate_volatility",
    "calculate_moving_averages",
    "calculate_rsi",
    "calculate_macd",
    "calculate_bollinger_bands",
]

for method_name in methods:
    if hasattr(TechnicalIndicators, method_name):
        method = getattr(TechnicalIndicators, method_name)
        sig = inspect.signature(method)
        print(f"{method_name}: {sig}")
    else:
        print(f"{method_name}: 方法不存在")
