"""
测试导入路径
"""

import os
import sys

import pytest

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)


def test_imports():
    """测试基本导入"""
    try:
        from core.audit import audit_logger
        from indicators.atr import ATR
        from trad_data.loader.email_loader import EmailLoader
        from ui.utils.router import Router

        assert audit_logger is not None
        assert ATR is not None
        assert EmailLoader is not None
        assert Router is not None

        print("✅ 所有导入测试通过")
        assert True
    except ImportError as e:
        print(f"❌ 导入测试失败: {e}")
        pytest.fail(f"Import failed: {e}")
