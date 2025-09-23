"""
测试导入路径
"""

import os
import sys

import pytest

# æ·»å é¹ç®æ ¹ç®å½å°Pythonè·¯å¾
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)


def test_imports():
    "测试åºæ¬å¯¼å¥"
    try:
        from indicators.atr import ATR
        from ui.utils.router import Router

        from core.audit import audit_logger

        assert audit_logger is not None
        assert ATR is not None
        assert Router is not None

        print("â?ææå¯¼å¥测试éè")
        assert True
    except ImportError as e:
        print(f"â?å¯¼å¥测试å¤±è´¥: {e}")
        pytest.fail(f"Import failed: {e}")
