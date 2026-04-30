"""
文件路径: zservices/data/core/unified_storage_layout.py
文件名: unified_storage_layout.py
文件职责:
- 兼容旧导入路径，薄委托到 share.contracts.unified_storage_layout。

设计约束:
- 不在本文件新增路径映射或业务规则；
- 新正式入口为 share/contracts/unified_storage_layout.py。
"""

from __future__ import annotations

from share.contracts.unified_storage_layout import (
    FILE_SUFFIX_BY_TYPE,
    RAW_SUBDIR_BY_TYPE,
    get_file_suffix,
    get_raw_subdir,
)

__all__ = [
    "FILE_SUFFIX_BY_TYPE",
    "RAW_SUBDIR_BY_TYPE",
    "get_file_suffix",
    "get_raw_subdir",
]
