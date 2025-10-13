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
    """测试关键模块的导入路径是否正�?""
    try:
        # 测试zinfra模块
        # 测试zcore模块
        from zcore.enums import HealthStatus
        from zcore.kernel.exceptions import BaseError
        from zinfra.base.audit import audit_logger

        assert audit_logger is not None
        assert HealthStatus is not None
        assert BaseError is not None

        print("�?所有导入测试通过")
        assert True
    except ImportError as e:
        print(f"�?导入测试失败: {e}")
        pytest.fail(f"Import failed: {e}")
