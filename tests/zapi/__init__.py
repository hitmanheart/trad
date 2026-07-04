"""
文件路径：tests/zapi/__init__.py
文件名：__init__.py
文件职责：ZAPI 测试包；兼容大范围 pytest 收集时 tests/zapi 遮蔽生产 zapi 包的问题。
"""

from pathlib import Path

_PROD_ZAPI_PATH = Path(__file__).resolve().parents[2] / "zapi"
if _PROD_ZAPI_PATH.exists():
    __path__.append(str(_PROD_ZAPI_PATH))

__all__ = []
