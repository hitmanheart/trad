# scripts/debug_market_env_import.py
import os
import sys
import traceback

# Add project root to Python path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, project_root)  # Prepend to avoid conflicts

print("--- sys.path ---")
for p in sys.path:
    print(p)
print("----------------")

print("\n--- 正在尝试导入 strategies.market_env_judge ---")
try:
    # This is the module that fails to import DataProcessor
    from strategies.market_env_judge import MarketEnvJudge

    _ = MarketEnvJudge  # 防止未使用导入警告

    print("成功导入 strategies.market_env_judge")
except ImportError as e:
    print(f"导入失败: {e}")
    print("--- Traceback ---")
    traceback.print_exc()
except Exception as e:
    print(f"发生未知错误: {e}")
    print("--- Traceback ---")
    traceback.print_exc()
print("----------------------------------------")
