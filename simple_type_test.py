#!/usr/bin/env python3
"""直接测试类型检查修复"""

# 模拟问题：all_strategies是列表而不是字典
all_strategies = []  # 这是在测试中返回的

print("测试前:")
print(f"all_strategies的类型: {type(all_strategies)}")
print(f"all_strategies的值: {all_strategies}")

try:
    # 这是原来的问题代码：
    strategy_ids = [strategy_id for strategy_id in all_strategies.keys()]
    print("❌ 原代码应该失败，但没有失败")
except AttributeError as e:
    print(f"✅ 原代码确实会失败: {e}")

print("\n修复后的代码:")
# 这是修复后的代码：
if isinstance(all_strategies, list):
    all_strategies = {}

print(f"修复后all_strategies的类型: {type(all_strategies)}")
print(f"修复后all_strategies的值: {all_strategies}")

try:
    # 现在这应该工作：
    base_strategy_name = "test_strategy"
    base_challengers = [
        strategy_id
        for strategy_id in all_strategies.keys()
        if strategy_id.startswith(f"{base_strategy_name}_challenger_")
    ]
    print(f"✅ 修复后的代码成功执行: base_challengers = {base_challengers}")
except Exception as e:
    print(f"❌ 修复后的代码仍然失败: {e}")
