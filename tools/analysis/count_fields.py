#!/usr/bin/env python3
"""计算PerformanceMetrics字段数量的脚本"""

import inspect

from share.contracts.unified_evaluator_schema import PerformanceMetrics


def count_performance_metrics_fields():
    """计算PerformanceMetrics的字段数量"""
    # 获取所有非私有、非方法的属性
    fields = [
        name
        for name, value in inspect.getmembers(PerformanceMetrics)
        if not name.startswith("_") and not callable(value)
    ]

    print(f"PerformanceMetrics字段数量: {len(fields)}")
    print("字段列表:")
    for i, field in enumerate(fields, 1):
        print(f"{i:2d}. {field}")

    return len(fields), fields


if __name__ == "__main__":
    count_performance_metrics_fields()
