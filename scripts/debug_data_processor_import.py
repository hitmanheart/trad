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

print("--- æ­£å¨å¯¼å¥æ¨å ---")
try:
    print("1. æ­£å¨å¯¼å¥ data.data_processor...")
    from data.data_processor import DataProcessor

    print("   ...å¯¼å¥æå")
    print(f"   DataProcessor object: {DataProcessor}")
except Exception as e:
    print(f"   ...å¯¼å¥å¤±è´¥: {e}")
    print("--- Traceback ---")
    traceback.print_exc()
    print("----------------------------------------")
