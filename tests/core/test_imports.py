#!/usr/bin/env python3
"""
ç®åçå¯¼å¥æµè¯èæ¬
"""

import importlib


def test_core_imports() -> bool:
    """æµè¯æ ¸å¿æ¨¡åå¯¼å¥"""
    modules = ["zcore", "zinfra", "zservices", "zapi", "zui"]
    for module_name in modules:
        try:
            importlib.import_module(module_name)
        except ModuleNotFoundError as e:
            print(f"{module_name} import failed: {e}")
            return False
        print(f"{module_name} import successful")

    return True


if __name__ == "__main__":
    print("=== æ ¸å¿æ¨¡åå¯¼å¥æµè¯ ===")
    success = test_core_imports()
    if success:
        print("\nð æææ ¸å¿æ¨¡åå¯¼å¥æåï¼")
    else:
        print("\nð¥ é¨åæ¨¡åå¯¼å¥å¤±è´¥")
        exit(1)
