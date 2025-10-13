#!/usr/bin/env python3
"""调试模型版本化测试"""

import sys

sys.path.append(".")

from test_stage4_model_training import test_model_versioning


def main():
    try:
        print("开始模型版本化测试...")
        test_model_versioning()
        print("✅ 模型版本化测试通过")
    except Exception as e:
        print(f"❌ 模型版本化测试失败: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
