# scripts/debug_import_chain.py
import os
import sys
import traceback

# å°é¹ç®æ ¹ç®å½æ·»å å?Python æ¨åæç´¢è·¯å¾
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, project_root)

print("--- sys.path ---")
for p in sys.path:
    print(p)
print("----------------")

print("\n--- æ­£å¨æéºåºå¯¼å¥æ¨å?---")
try:
    print("1. å¯¼å¥ strategies.market_env_judge...")

    print("   ...æå")

    print("2. å¯¼å¥ core.evaluation.dynamic_parameter_adjuster...")

    print("   ...æå")

    # ä¸ä¸æ­¥å°å¨èéæ·»å ä¸ä¸ä¸ªå¯¼å?
except Exception as e:
    print(f"å¯¼å¥å¤±è´¥: {e}")
    print("--- Traceback ---")
    traceback.print_exc()
print("----------------------------------------")
