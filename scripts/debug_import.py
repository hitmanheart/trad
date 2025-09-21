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

print("\n--- æ­£å¨å°è¯å¯¼å¥ DataProcessor ---")
try:
    # å°è¯å¯¼å¥ç®æ æ¨å
    from data.data_processor import DataProcessor

    print("æåä»?data.data_processor å¯¼å¥ DataProcessor")
    print(f"DataProcessor ç±»å: {type(DataProcessor)}")
except ImportError as e:
    print(f"æè·å?ImportError: {e}")
    print("å¯¼å¥ DataProcessor å¤±è´¥ãæå°è¯¦ç»è½æº¯äæ?")
    traceback.print_exc()
except Exception as e:
    print(f"æè·å°å¶ä»异常¸? {e}")
    print("æå°è¯¦ç»è½æº¯äæ¯:")
    traceback.print_exc()
print("----------------------------------------")
