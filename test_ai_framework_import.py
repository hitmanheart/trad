#!/usr/bin/env python3
"""测试 AIEvolutionaryFramework 组件的导入和实例化
"""

try:
    from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
    print("✅ AIEvolutionaryFramework 导入成功")

    framework = AIEvolutionaryFramework()
    print("✅ AIEvolutionaryFramework 实例化成功")
    print(f"✅ 框架类型: {type(framework)}")

except ImportError as e:
    print(f"❌ 导入失败: {e}")
except Exception as e:
    print(f"❌ 实例化失败: {e}")

# 测试UnifiedTrainingEvaluator导入（可选）
try:
    from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
    print("✅ UnifiedTrainingEvaluator 导入成功")
    # 测试实例化
    evaluator = UnifiedTrainingEvaluator()
    print(f"✅ UnifiedTrainingEvaluator 实例化成功: {type(evaluator)}")
except ImportError as e:
    print(f"❌ UnifiedTrainingEvaluator 导入失败: {e}")
