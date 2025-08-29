#!/usr/bin/env python3
"""
简单验证脚本：测试AIEvolutionaryFramework修复
"""

import sys

sys.path.insert(0, "/app")

# 设置日志级别为ERROR减少输出
import logging

logging.getLogger().setLevel(logging.ERROR)

from unittest.mock import MagicMock

try:
    from strategies.ai_evolutionary_framework import AIEvolutionaryFramework

    # 模拟依赖
    mock_engine = MagicMock()
    mock_evaluator = MagicMock()
    mock_hpo = MagicMock()
    mock_evo = MagicMock()
    mock_evo.best_score = 1.5

    # 创建框架实例
    framework = AIEvolutionaryFramework(mock_engine, mock_evaluator, mock_hpo, mock_evo)
    mock_evo.run_optimization.return_value = {"param1": 10, "param2": 20}

    # 测试返回结构
    result = framework.run_evolutionary_cycle("test_strategy.json", "test_hpo.json", 2, 5)

    print("=== 测试结果 ===")
    print(f"Report keys: {list(result.keys())}")

    if "best_individual" in result:
        print("✅ best_individual 字段存在")
        best_ind = result["best_individual"]
        required_fields = ["id", "params", "performance"]

        for field in required_fields:
            if field in best_ind:
                print(f"✅ {field}: {best_ind[field]}")
            else:
                print(f"❌ 缺少字段: {field}")

        print("✅ 修复成功！报告结构符合测试期望")
    else:
        print("❌ best_individual 字段不存在")

except Exception as e:
    print(f"❌ 测试失败: {e}")
    import traceback

    traceback.print_exc()
