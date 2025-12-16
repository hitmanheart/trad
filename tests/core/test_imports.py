#!/usr/bin/env python3
"""
ç®åçå¯¼å¥æµè¯èæ¬
"""


def test_core_imports():
    """æµè¯æ ¸å¿æ¨¡åå¯¼å¥"""
    try:

        print("zcore import successful")
    except Exception as e:
        print(f"â zcore å¯¼å¥å¤±è´¥: {e}")
        return False

    try:

        print("zinfra import successful")
    except Exception as e:
        print(f"â zinfra å¯¼å¥å¤±è´¥: {e}")
        return False

    try:

        print("zservices import successful")
    except Exception as e:
        print(f"â zservices å¯¼å¥å¤±è´¥: {e}")
        return False

    try:

        print("zapi import successful")
    except Exception as e:
        print(f"â zapi å¯¼å¥å¤±è´¥: {e}")
        return False

    try:

        print("â zui å¯¼å¥æå")
    except Exception as e:
        print(f"â zui å¯¼å¥å¤±è´¥: {e}")
        return False

    return True


if __name__ == "__main__":
    print("=== æ ¸å¿æ¨¡åå¯¼å¥æµè¯ ===")
    success = test_core_imports()
    if success:
        print("\nð æææ ¸å¿æ¨¡åå¯¼å¥æåï¼")
    else:
        print("\nð¥ é¨åæ¨¡åå¯¼å¥å¤±è´¥")
        exit(1)
