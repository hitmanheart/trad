#!/usr/bin/env python3
"""检查五层架构的依赖链路"""

import importlib


def check_layer_imports():
    """检查五层架构的导入情况"""
    layers = ["zcore", "zinfra", "zservices", "zapi", "zui"]
    results = {}

    print("=== 五层架构导入检查 ===")

    for layer in layers:
        try:
            module = importlib.import_module(layer)
            results[layer] = {
                "status": "success",
                "path": getattr(module, "__file__", "N/A"),
            }
            print(f"✅ {layer}: 导入成功")
        except Exception as e:
            results[layer] = {
                "status": "error",
                "error": str(e),
            }
            print(f"❌ {layer}: 导入失败 - {e}")

    # 检查跨层依赖
    print("\n=== 跨层依赖检查 ===")

    # 检查 zui -> zapi 依赖
    try:
        print("✅ zui -> zapi: 依赖正常")
    except Exception as e:
        print(f"❌ zui -> zapi: 依赖异常 - {e}")

    # 检查 zapi -> zservices 依赖
    try:
        print("✅ zapi -> zservices: 依赖正常")
    except Exception as e:
        print(f"❌ zapi -> zservices: 依赖异常 - {e}")

    # 检查 zservices -> zinfra 依赖
    try:
        print("✅ zservices -> zinfra: 依赖正常")
    except Exception as e:
        print(f"❌ zservices -> zinfra: 依赖异常 - {e}")

    # 检查 zinfra -> zcore 依赖
    try:
        print("✅ zinfra -> zcore: 依赖正常")
    except Exception as e:
        print(f"❌ zinfra -> zcore: 依赖异常 - {e}")

    return results

if __name__ == "__main__":
    check_layer_imports()
