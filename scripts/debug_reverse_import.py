import os
import sys
import traceback

# å°é¹ç®æ ¹ç®å½æ·»å å?sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

print("--- sys.path ---")
for p in sys.path:
    print(p)
print("----------------")
print()

print("\n--- æ­£å¨æéåºå¯¼å¥æ¨å ---")
try:
    print("1. å¯¼å¥ data.data_processor...")

    print("   ...æå")

    print("2. å¯¼å¥ strategies.market_env_judge...")

    print("   ...æå")

    print("3. å¯¼å¥ core.evaluation.dynamic_parameter_adjuster...")

    print("   ...æå")

    print("\n--- æææ¨ååæåå¯¼å¥ ---")

except Exception as e:
    print(f"å¯¼å¥å¤±è´¥: {e}")
    print("--- Traceback ---")
    traceback.print_exc()
    print("----------------------------------------")
